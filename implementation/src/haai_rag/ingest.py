"""Ingestion orchestration: turn a knowledge bundle's documents into a
persistent vector database plus a consistent indexing manifest.

RAG-02 delivers the initial build. The discovery, loading, chunking and
manifest helpers here are the shared building blocks for the RAG-03
maintenance operations (sync/rebuild/status).
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .chunking import split_documents
from .config import Config, load_config
from .errors import IngestError
from .loaders import load_document
from .locks import maintenance_lock
from .manifest import document_entry, document_hash, new_manifest, write_manifest_atomic, utc_now
from .ownership import inspect_marker, new_instance_id, write_marker
from .store import VectorStore, get_embedding_function


@dataclass
class DiscoverResult:
    supported: list[Path] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    ignored_hidden: list[str] = field(default_factory=list)


@dataclass
class DocumentChunks:
    """Everything the database and manifest need for one document."""

    relpath: str
    content_hash: str
    chunk_ids: list[str]
    texts: list[str]
    metadatas: list[dict[str, Any]]


@dataclass
class BuildReport:
    bundle_dir: str
    storage_directory: str
    manifest_path: str
    documents_indexed: int
    chunks_created: int
    skipped_unsupported: list[str]
    ignored_hidden: list[str]
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_dir": self.bundle_dir,
            "storage_directory": self.storage_directory,
            "manifest_path": self.manifest_path,
            "documents_indexed": self.documents_indexed,
            "chunks_created": self.chunks_created,
            "skipped_unsupported": list(self.skipped_unsupported),
            "ignored_hidden": list(self.ignored_hidden),
            "duration_seconds": round(self.duration_seconds, 3),
        }


def discover_documents(config: Config) -> DiscoverResult:
    """Find indexable documents under the configured documents directory.

    Recursive. Files with a supported extension are candidates; everything
    else is reported as unsupported (never indexed silently). Hidden files
    (dotfiles, office lock files) are ignored. The generated storage
    directory and manifest are excluded even if the documents directory is
    configured to overlap them.
    """

    documents_dir = config.documents_directory
    if not documents_dir.exists():
        raise IngestError(f"documents directory not found: {documents_dir}")
    if not documents_dir.is_dir():
        raise IngestError(f"documents path is not a directory: {documents_dir}")

    storage_dir = config.storage_directory.resolve()
    manifest_path = config.manifest_path.resolve()
    result = DiscoverResult()

    for current_root, dir_names, file_names in os_walk_sorted(documents_dir):
        current = Path(current_root)
        pruned: list[str] = []
        for dir_name in dir_names:
            candidate = (current / dir_name).resolve()
            if candidate == storage_dir:
                pruned.append(dir_name)
        for dir_name in pruned:
            dir_names.remove(dir_name)
        for file_name in sorted(file_names):
            file_path = current / file_name
            if file_path.resolve() == manifest_path:
                continue
            if file_name.startswith(".") or file_name.startswith("~$"):
                result.ignored_hidden.append(_relpath(documents_dir, file_path))
                continue
            suffix = file_path.suffix.lower().lstrip(".")
            if suffix in config.formats:
                result.supported.append(file_path)
            else:
                result.unsupported.append(_relpath(documents_dir, file_path))

    result.supported.sort(
        key=lambda path: _relpath(documents_dir, path)
    )
    return result


def os_walk_sorted(root: Path):
    """os.walk with deterministic directory order."""
    for current_root, dir_names, file_names in os.walk(root):
        dir_names.sort()
        yield current_root, dir_names, file_names


def _relpath(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def format_for(path: Path, config: Config) -> str:
    return path.suffix.lower().lstrip(".")


def load_document_chunks(path: Path, config: Config) -> DocumentChunks:
    """Load, chunk and identify one document.

    Chunk IDs are derived from the document's instance-relative path and the
    chunk index (stable, unique, readable). Metadata preserves the source
    path and the loader-provided location metadata (page numbers for PDF);
    no location values are fabricated.
    """

    relpath = _relpath(config.documents_directory, path)
    fmt = format_for(path, config)
    documents = load_document(path, fmt)
    chunks = split_documents(
        documents, config.chunking_strategy, config.chunk_size, config.chunk_overlap
    )
    chunk_ids: list[str] = []
    texts: list[str] = []
    metadatas: list[dict[str, Any]] = []
    for index, chunk in enumerate(chunks):
        metadata: dict[str, Any] = {"source": relpath, "format": fmt}
        for key in ("page", "total_pages"):
            if key in chunk.metadata and chunk.metadata[key] is not None:
                metadata[key] = chunk.metadata[key]
        chunk_ids.append(f"{relpath}::{index:05d}")
        texts.append(chunk.page_content)
        metadatas.append(metadata)
    return DocumentChunks(
        relpath=relpath,
        content_hash=document_hash(path),
        chunk_ids=chunk_ids,
        texts=texts,
        metadatas=metadatas,
    )


def remove_generated_path(
    path: str | Path,
    config: Config,
    *,
    ignore_errors: bool = False,
    instance_id: str | None = None,
) -> None:
    """Remove a generated-state path (file or directory) after verifying it
    is this instance's own generated state.

    Defense in depth behind configuration validation: refuses to remove
    anything that is not strictly inside the bundle or that overlaps the
    documents directory. When ``instance_id`` is given and the path is a
    non-empty directory, its ownership marker must match — an unrecognized
    directory is never deleted (with ``ignore_errors`` it is left in place
    instead).
    """

    target = Path(path)
    if not target.exists() and not target.is_symlink():
        return
    resolved = target.resolve()
    bundle = config.bundle_dir.resolve()
    documents = config.documents_directory.resolve()
    if (
        resolved == bundle
        or not resolved.is_relative_to(bundle)
        or resolved == documents
        or resolved.is_relative_to(documents)
        or documents.is_relative_to(resolved)
    ):
        raise IngestError(
            f"refusing to remove {target}: it is not verified instance-owned "
            f"generated state (must be inside the bundle and must not overlap "
            f"the documents directory {documents})"
        )
    if target.is_dir() and not target.is_symlink() and any(target.iterdir()):
        if instance_id is not None:
            status, marker_id = inspect_marker(target)
            if status != "present" or marker_id != instance_id:
                if ignore_errors:
                    return
                raise IngestError(
                    f"refusing to remove {target}: it is not verified as this "
                    f"instance's generated state (ownership marker missing or "
                    f"foreign); inspect it and remove it manually"
                )
    try:
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink()
    except OSError:
        if not ignore_errors:
            raise


def prepare_documents(config: Config) -> tuple[DiscoverResult, list[DocumentChunks]]:
    """Discover and fully load/parse/chunk every supported document.

    Raises IngestError listing every unreadable document. Used by build and
    rebuild; performs no writes.
    """

    discovery = discover_documents(config)
    loaded: list[DocumentChunks] = []
    failures: list[str] = []
    for path in discovery.supported:
        try:
            loaded.append(load_document_chunks(path, config))
        except Exception as exc:
            failures.append(str(exc))
    if failures:
        raise IngestError(
            "operation aborted: document(s) could not be loaded:\n  "
            + "\n  ".join(failures)
        )
    return discovery, loaded


def write_state(
    config: Config,
    loaded: list[DocumentChunks],
    storage_directory: Path,
    manifest_path: Path,
    instance_id: str | None = None,
) -> int:
    """Write documents, embeddings and the manifest to explicit target paths.

    Creates the storage directory, stamps the ownership marker (so partial
    state is always attributable for cleanup) and, on any failure, removes
    everything it wrote so no partial state survives. Returns the number of
    chunks stored.
    """

    all_ids: list[str] = []
    all_texts: list[str] = []
    all_metadatas: list[dict[str, Any]] = []
    for doc_chunks in loaded:
        all_ids.extend(doc_chunks.chunk_ids)
        all_texts.extend(doc_chunks.texts)
        all_metadatas.extend(doc_chunks.metadatas)

    storage_directory.mkdir(parents=True, exist_ok=True)
    try:
        if instance_id is not None:
            write_marker(storage_directory, instance_id)
        if all_ids:
            embedding_function = get_embedding_function()
            VectorStore(storage_directory, create=True).add_chunks(
                all_ids,
                all_texts,
                all_metadatas,
                config.batch_size,
                embedding_function=embedding_function,
            )
        else:
            VectorStore(storage_directory, create=True).ensure_collection(
                get_embedding_function()
            )
        indexed_at = utc_now()
        documents = {
            doc.relpath: document_entry(doc.content_hash, doc.chunk_ids, indexed_at)
            for doc in loaded
        }
        manifest = new_manifest(
            config, documents, created_at=indexed_at, instance_id=instance_id
        )
        write_manifest_atomic(manifest_path, manifest)
    except Exception as exc:
        remove_generated_path(
            storage_directory, config, ignore_errors=True, instance_id=instance_id
        )
        remove_generated_path(manifest_path, config, ignore_errors=True)
        if isinstance(exc, IngestError):
            raise
        raise IngestError(f"write failed and partial state was removed: {exc}") from exc
    return len(all_ids)


def build(bundle_dir: str | Path) -> BuildReport:
    """Initialize an instance's persistent knowledge state from its bundle.

    Refuses to touch existing state (use sync/rebuild for maintenance).
    Fails before writing anything if any supported document cannot be
    loaded, and cleans up partial writes on failure so no invalid state is
    left behind or reported as success.
    """

    started = time.monotonic()
    config = load_config(bundle_dir)

    with maintenance_lock(config.bundle_dir, command="build"):
        if config.manifest_path.exists():
            raise IngestError(
                f"knowledge state already exists ({config.manifest_path}); "
                f"this bundle is already initialized — use 'sync' or 'rebuild'"
            )
        if config.storage_directory.exists():
            if any(config.storage_directory.iterdir()):
                raise IngestError(
                    f"storage directory {config.storage_directory} already exists "
                    f"and is not empty; refusing to overwrite existing data"
                )

        discovery, loaded = prepare_documents(config)
        instance_id = new_instance_id()
        chunks_created = write_state(
            config,
            loaded,
            config.storage_directory,
            config.manifest_path,
            instance_id=instance_id,
        )

    return BuildReport(
        bundle_dir=str(config.bundle_dir),
        storage_directory=str(config.storage_directory),
        manifest_path=str(config.manifest_path),
        documents_indexed=len(loaded),
        chunks_created=chunks_created,
        skipped_unsupported=list(discovery.unsupported),
        ignored_hidden=list(discovery.ignored_hidden),
        duration_seconds=time.monotonic() - started,
    )
