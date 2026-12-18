"""Indexing manifest: persistent state linking documents, content hashes,
chunk IDs and the effective indexing configuration (RAG-DESIGN.md §5.2).

The manifest is a JSON file at the bundle root. It is the authority for
incremental change detection (RAG-03) and must stay consistent with the
vector database: a successful build/sync/rebuild swaps it in atomically only
after the database writes succeeded.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import chromadb

from . import __version__
from .config import Config
from .errors import ManifestError

MANIFEST_VERSION = 1

_HASH_BLOCK_SIZE = 1024 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def document_hash(path: Path) -> str:
    """SHA-256 of a document file's bytes (content identity, independent of
    timestamps or filenames)."""

    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            while True:
                block = handle.read(_HASH_BLOCK_SIZE)
                if not block:
                    break
                digest.update(block)
    except OSError as exc:
        raise ManifestError(f"cannot hash {path}: {exc}") from exc
    return digest.hexdigest()


def indexing_signature(config: Config) -> dict[str, Any]:
    """The effective ingestion settings that determine embedding/chunk
    compatibility. Stored in the manifest; compared by sync (RAG-03).

    Formats and batch size affect discovery/insert batching only and are
    recorded for information, not compatibility.
    """

    return {
        "chunking": {
            "strategy": config.chunking_strategy,
            "size": config.chunk_size,
            "overlap": config.chunk_overlap,
        },
        "embedding": {"model": config.embedding_model},
        "storage": {"backend": config.storage_backend},
        "formats": list(config.formats),
        "batch_size": config.batch_size,
        "tool": {
            "haai_rag": __version__,
            "chromadb": chromadb.__version__,
        },
    }


def compatibility_relevant(indexing: dict[str, Any]) -> dict[str, Any]:
    """Subset of an indexing signature that must match for existing chunks to
    remain valid (embedding identity and chunking geometry)."""

    return {
        "chunking": indexing.get("chunking"),
        "embedding": indexing.get("embedding"),
    }


def new_manifest(
    config: Config,
    documents: dict[str, Any],
    created_at: str,
    instance_id: str | None = None,
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "manifest_version": MANIFEST_VERSION,
        "name": config.name,
        "created_at": created_at,
        "updated_at": created_at,
        "indexing": indexing_signature(config),
        "documents": documents,
    }
    if instance_id is not None:
        manifest["instance_id"] = instance_id
    return manifest


def document_entry(
    content_hash: str, chunk_ids: list[str], indexed_at: str
) -> dict[str, Any]:
    return {
        "hash": content_hash,
        "chunk_ids": list(chunk_ids),
        "num_chunks": len(chunk_ids),
        "indexed_at": indexed_at,
    }


def load_manifest(path: str | Path) -> dict[str, Any]:
    manifest_path = Path(path)
    if not manifest_path.exists():
        raise ManifestError(
            f"indexing manifest not found at {manifest_path}; run "
            f"'haai-rag build' (or 'sync'/'rebuild') first"
        )
    try:
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ManifestError(f"invalid JSON in manifest {manifest_path}: {exc}") from exc
    except OSError as exc:
        raise ManifestError(f"cannot read manifest {manifest_path}: {exc}") from exc
    _validate_manifest(manifest, manifest_path)
    return manifest


def _validate_manifest(manifest: Any, path: Path) -> None:
    if not isinstance(manifest, dict):
        raise ManifestError(f"manifest {path} must be a JSON object")
    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise ManifestError(
            f"unsupported manifest version {manifest.get('manifest_version')!r} in "
            f"{path} (expected {MANIFEST_VERSION})"
        )
    documents = manifest.get("documents")
    if not isinstance(documents, dict):
        raise ManifestError(f"manifest {path} is missing a 'documents' mapping")
    for doc_id, entry in documents.items():
        if not isinstance(doc_id, str) or not isinstance(entry, dict):
            raise ManifestError(f"manifest {path} has an invalid document entry {doc_id!r}")
        for key in ("hash", "chunk_ids", "num_chunks", "indexed_at"):
            if key not in entry:
                raise ManifestError(
                    f"manifest {path}: document entry {doc_id!r} is missing '{key}'"
                )
        if not isinstance(entry["chunk_ids"], list) or not all(
            isinstance(cid, str) for cid in entry["chunk_ids"]
        ):
            raise ManifestError(
                f"manifest {path}: document entry {doc_id!r} has invalid chunk IDs"
            )
    indexing = manifest.get("indexing")
    if not isinstance(indexing, dict):
        raise ManifestError(f"manifest {path} is missing an 'indexing' section")
    instance_id = manifest.get("instance_id")
    if instance_id is not None and (
        not isinstance(instance_id, str) or not instance_id
    ):
        raise ManifestError(
            f"manifest {path} has an invalid 'instance_id' entry"
        )


def write_manifest_atomic(path: str | Path, manifest: dict[str, Any]) -> None:
    """Write the manifest to a temporary file in the same directory, then
    atomically replace the target (os.rename over POSIX)."""

    manifest_path = Path(path)
    tmp_path = manifest_path.with_name(manifest_path.name + ".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, manifest_path)
    except OSError as exc:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise ManifestError(f"cannot write manifest {manifest_path}: {exc}") from exc
