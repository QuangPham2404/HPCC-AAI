"""Manual database maintenance: incremental sync, rebuild and status.

RAG-03 operations on top of the RAG-02 state (RAG-DESIGN.md §5.2–5.4, §8):

- ``sync`` compares the current corpus against the manifest by content hash
  and inserts/replaces/removes only affected documents; unchanged documents
  keep their chunk IDs and stored embeddings (no re-embedding).
- ``rebuild`` regenerates the whole index from the current documents into a
  staging directory and swaps it in only on success; existing valid state is
  never touched by a failed rebuild.
- ``status`` is read-only: it never mutates state and never instantiates the
  embedding function (no model downloads).

All mutating operations hold the per-bundle maintenance lock (locks.py),
which is the coordination boundary RAG-05's server will enforce.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config, load_config
from .errors import IngestError, StateError
from .ingest import DiscoverResult, discover_documents, load_document_chunks, prepare_documents, write_state
from .locks import maintenance_lock, read_lock
from .manifest import (
    MANIFEST_VERSION,
    compatibility_relevant,
    document_entry,
    indexing_signature,
    load_manifest,
    utc_now,
    write_manifest_atomic,
)
from .store import VectorStore, get_embedding_function

_STAGING_SUFFIX = ".rebuild-tmp"
_OLD_SUFFIX = ".rebuild-old"


@dataclass
class SyncReport:
    bundle_dir: str
    storage_directory: str
    manifest_path: str
    added: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    chunks_before: int = 0
    chunks_after: int = 0
    chunks_added: int = 0
    chunks_removed: int = 0
    reindexed_all: bool = False
    skipped_unsupported: list[str] = field(default_factory=list)
    ignored_hidden: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_dir": self.bundle_dir,
            "storage_directory": self.storage_directory,
            "manifest_path": self.manifest_path,
            "added": list(self.added),
            "modified": list(self.modified),
            "deleted": list(self.deleted),
            "unchanged": list(self.unchanged),
            "chunks_before": self.chunks_before,
            "chunks_after": self.chunks_after,
            "chunks_added": self.chunks_added,
            "chunks_removed": self.chunks_removed,
            "reindexed_all": self.reindexed_all,
            "skipped_unsupported": list(self.skipped_unsupported),
            "ignored_hidden": list(self.ignored_hidden),
            "duration_seconds": round(self.duration_seconds, 3),
        }


@dataclass
class RebuildReport:
    bundle_dir: str
    storage_directory: str
    manifest_path: str
    documents_indexed: int
    chunks_created: int
    previous_documents: int
    previous_chunks: int
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_dir": self.bundle_dir,
            "storage_directory": self.storage_directory,
            "manifest_path": self.manifest_path,
            "documents_indexed": self.documents_indexed,
            "chunks_created": self.chunks_created,
            "previous_documents": self.previous_documents,
            "previous_chunks": self.previous_chunks,
            "duration_seconds": round(self.duration_seconds, 3),
        }


@dataclass
class StatusReport:
    bundle_dir: str
    name: str
    config_path: str | None
    documents_directory: str
    storage_directory: str
    initialized: bool
    documents: int = 0
    chunks: int = 0
    manifest_chunks: int = 0
    created_at: str | None = None
    updated_at: str | None = None
    consistent: bool | None = None
    consistency_detail: str | None = None
    pending_added: list[str] = field(default_factory=list)
    pending_modified: list[str] = field(default_factory=list)
    pending_deleted: list[str] = field(default_factory=list)
    compatibility: str = "unknown"
    compatibility_detail: str | None = None
    retrieval: dict[str, Any] = field(default_factory=dict)
    indexing: dict[str, Any] = field(default_factory=dict)
    lock_held: bool = False
    lock_info: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_dir": self.bundle_dir,
            "name": self.name,
            "config_path": self.config_path,
            "documents_directory": self.documents_directory,
            "storage_directory": self.storage_directory,
            "initialized": self.initialized,
            "documents": self.documents,
            "chunks": self.chunks,
            "manifest_chunks": self.manifest_chunks,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "consistent": self.consistent,
            "consistency_detail": self.consistency_detail,
            "pending_added": list(self.pending_added),
            "pending_modified": list(self.pending_modified),
            "pending_deleted": list(self.pending_deleted),
            "compatibility": self.compatibility,
            "compatibility_detail": self.compatibility_detail,
            "retrieval": dict(self.retrieval),
            "indexing": dict(self.indexing),
            "lock_held": self.lock_held,
            "lock_info": self.lock_info,
        }


def _require_initialized(config: Config) -> tuple[dict[str, Any], VectorStore, dict[str, Any]]:
    """Load manifest and store for an initialized bundle, verifying that the
    index and manifest agree before any maintenance mutation."""

    manifest = load_manifest(config.manifest_path)
    store = VectorStore(config.storage_directory)
    stored = store.fetch_all()
    stored_ids = set(stored["ids"])
    manifest_ids = {
        chunk_id
        for entry in manifest["documents"].values()
        for chunk_id in entry["chunk_ids"]
    }
    if stored_ids != manifest_ids:
        raise StateError(
            f"index and manifest disagree for {config.bundle_dir} "
            f"({len(stored_ids)} chunks stored, {len(manifest_ids)} recorded); "
            f"run 'haai-rag rebuild' to regenerate a consistent state"
        )
    return manifest, store, stored


def _compare_compatibility(config: Config, manifest: dict[str, Any]) -> tuple[str, str | None]:
    current = compatibility_relevant(indexing_signature(config))
    persisted = compatibility_relevant(manifest.get("indexing", {}))
    if persisted.get("embedding") != current.get("embedding"):
        return (
            "rebuild_required",
            "embedding model changed "
            f"({persisted.get('embedding')} -> {current.get('embedding')}); "
            "embedding spaces must never be mixed — run 'haai-rag rebuild'",
        )
    if persisted.get("chunking") != current.get("chunking"):
        return (
            "reindex_required",
            "chunking settings changed "
            f"({persisted.get('chunking')} -> {current.get('chunking')}); "
            "sync will reindex all documents",
        )
    return ("ok", None)


def sync(bundle_dir: str | Path) -> SyncReport:
    """Incrementally reconcile the database and manifest with the current
    documents (RAG-DESIGN.md §5.2 table).

    Detects added, modified (by content hash, independent of timestamps),
    deleted and unchanged documents. Unchanged documents are skipped
    entirely — their chunk IDs and stored embeddings are preserved. On any
    failure after writes have started, all mutations are rolled back so the
    last valid database and manifest survive unchanged.
    """

    started = time.monotonic()
    config = load_config(bundle_dir)

    with maintenance_lock(config.bundle_dir, command="sync"):
        manifest, store, stored = _require_initialized(config)
        report = SyncReport(
            bundle_dir=str(config.bundle_dir),
            storage_directory=str(config.storage_directory),
            manifest_path=str(config.manifest_path),
            chunks_before=len(stored["ids"]),
        )

        compatibility, detail = _compare_compatibility(config, manifest)
        if compatibility == "rebuild_required":
            raise StateError(detail or "incompatible embedding settings; rebuild required")
        reindex_all = compatibility == "reindex_required"
        report.reindexed_all = reindex_all

        discovery = discover_documents(config)
        report.skipped_unsupported = list(discovery.unsupported)
        report.ignored_hidden = list(discovery.ignored_hidden)

        current_hashes: dict[str, str] = {}
        for path in discovery.supported:
            relpath = str(path.relative_to(config.documents_directory).as_posix())
            current_hashes[relpath] = _file_hash(path)

        manifest_documents: dict[str, Any] = manifest["documents"]
        added = sorted(set(current_hashes) - set(manifest_documents))
        deleted = sorted(set(manifest_documents) - set(current_hashes))
        modified = sorted(
            relpath
            for relpath in set(current_hashes) & set(manifest_documents)
            if current_hashes[relpath] != manifest_documents[relpath]["hash"]
        )
        unchanged = sorted(
            relpath
            for relpath in set(current_hashes) & set(manifest_documents)
            if relpath not in set(modified)
        )
        if reindex_all:
            modified = sorted(set(current_hashes) & set(manifest_documents))
            unchanged = []

        report.added = added
        report.modified = modified
        report.deleted = deleted
        report.unchanged = unchanged

        if not (added or modified or deleted):
            report.chunks_after = report.chunks_before
            report.duration_seconds = time.monotonic() - started
            return report

        stored_by_id = {
            chunk_id: {
                "id": chunk_id,
                "document": stored["documents"][i],
                "metadata": stored["metadatas"][i],
                "embedding": stored["embeddings"][i],
            }
            for i, chunk_id in enumerate(stored["ids"])
        }

        replaced_docs = set(modified) | set(deleted)
        undo: dict[str, list[dict[str, Any]]] = {}
        missing_undo: list[str] = []
        for relpath in sorted(replaced_docs):
            chunk_ids = manifest_documents[relpath]["chunk_ids"]
            if all(cid in stored_by_id for cid in chunk_ids):
                undo[relpath] = [stored_by_id[cid] for cid in chunk_ids]
            else:
                missing_undo.append(relpath)
        if missing_undo:
            raise StateError(
                f"cannot capture rollback data for {missing_undo}; index and "
                f"manifest disagree — run 'haai-rag rebuild'"
            )

        inserted: dict[str, list[str]] = {}
        embedding_function = get_embedding_function() if (added or modified) else None
        try:
            for relpath in sorted(replaced_docs):
                store.delete_chunks(manifest_documents[relpath]["chunk_ids"])
            for relpath in added + modified:
                path = config.documents_directory / relpath
                doc_chunks = load_document_chunks(path, config)
                store.add_chunks(
                    doc_chunks.chunk_ids,
                    doc_chunks.texts,
                    doc_chunks.metadatas,
                    config.batch_size,
                    embedding_function=embedding_function,
                )
                inserted[relpath] = doc_chunks.chunk_ids
                current_hashes[relpath] = doc_chunks.content_hash
        except Exception as exc:
            rollback_errors = _rollback(store, config, inserted, undo)
            if rollback_errors:
                raise IngestError(
                    f"sync failed ({exc}) AND rollback could not fully restore "
                    f"the previous state ({rollback_errors}); run "
                    f"'haai-rag rebuild' to recover"
                ) from exc
            raise IngestError(
                f"sync failed and the previous valid state was restored "
                f"intact ({type(exc).__name__}: {exc})"
            ) from exc

        indexed_at = utc_now()
        new_documents: dict[str, Any] = {}
        for relpath in unchanged:
            new_documents[relpath] = manifest_documents[relpath]
        for relpath in added + modified:
            new_documents[relpath] = document_entry(
                current_hashes[relpath], inserted[relpath], indexed_at
            )

        report.chunks_added = sum(len(ids) for ids in inserted.values())
        report.chunks_removed = sum(
            len(manifest_documents[relpath]["chunk_ids"]) for relpath in replaced_docs
        )
        report.chunks_after = report.chunks_before - report.chunks_removed + report.chunks_added

        updated_manifest = dict(manifest)
        updated_manifest["updated_at"] = indexed_at
        updated_manifest["indexing"] = indexing_signature(config)
        updated_manifest["documents"] = new_documents
        updated_manifest["manifest_version"] = MANIFEST_VERSION
        write_manifest_atomic(config.manifest_path, updated_manifest)

    report.duration_seconds = time.monotonic() - started
    return report


def _file_hash(path: Path) -> str:
    from .manifest import document_hash

    return document_hash(path)


def _rollback(
    store: VectorStore,
    config: Config,
    inserted: dict[str, list[str]],
    undo: dict[str, list[dict[str, Any]]],
) -> list[str]:
    """Undo every mutation of a failed sync; returns a list of errors.

    Restores the previously captured chunks with their original IDs and
    original embeddings, leaving the manifest (still unwritten) consistent
    with the restored index."""

    errors: list[str] = []
    all_inserted = [cid for ids in inserted.values() for cid in ids]
    if all_inserted:
        try:
            store.delete_chunks(all_inserted)
        except Exception as exc:
            errors.append(f"could not remove partially inserted chunks: {exc}")
    for relpath, chunks in undo.items():
        try:
            store.add_chunks(
                [c["id"] for c in chunks],
                [c["document"] for c in chunks],
                [c["metadata"] for c in chunks],
                config.batch_size,
                embeddings=[c["embedding"] for c in chunks],
            )
        except Exception as exc:
            errors.append(f"could not restore chunks of {relpath}: {exc}")
    return errors


def rebuild(bundle_dir: str | Path) -> RebuildReport:
    """Regenerate the whole index from the current documents.

    Builds into a staging storage directory and swaps it with the live one
    only after everything (including the manifest) was written successfully;
    a failed rebuild leaves the existing valid state untouched. Also the
    recovery path for corrupted or embedding-incompatible state.
    """

    started = time.monotonic()
    config = load_config(bundle_dir)

    with maintenance_lock(config.bundle_dir, command="rebuild"):
        storage = config.storage_directory
        staging = storage.with_name(storage.name + _STAGING_SUFFIX)
        old = storage.with_name(storage.name + _OLD_SUFFIX)
        staging_manifest = config.manifest_path.with_name(
            config.manifest_path.name + _STAGING_SUFFIX
        )
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        if staging_manifest.exists():
            staging_manifest.unlink()

        previous_documents = 0
        previous_chunks = 0
        if config.manifest_path.exists():
            try:
                old_manifest = load_manifest(config.manifest_path)
                previous_documents = len(old_manifest["documents"])
                previous_chunks = sum(
                    entry["num_chunks"] for entry in old_manifest["documents"].values()
                )
            except Exception:
                previous_documents = -1
                previous_chunks = -1

        discovery, loaded = prepare_documents(config)
        write_state(config, loaded, staging, staging_manifest)

        try:
            if storage.exists():
                os.rename(storage, old)
            os.rename(staging, storage)
            os.replace(staging_manifest, config.manifest_path)
        except OSError as exc:
            if not storage.exists() and old.exists():
                try:
                    os.rename(old, storage)
                except OSError as restore_exc:
                    raise IngestError(
                        f"rebuild swap failed ({exc}) and restoring the previous "
                        f"storage failed ({restore_exc}); manual recovery "
                        f"needed — run 'haai-rag rebuild' again"
                    ) from exc
            raise IngestError(
                f"rebuild swap failed; previous state preserved ({exc})"
            ) from exc
        finally:
            shutil.rmtree(old, ignore_errors=True)
            shutil.rmtree(staging, ignore_errors=True)

        # chromadb caches client systems per process keyed by path; after the
        # directory swap, a fresh open must see the new storage, so drop the
        # cache. Long-running consumers (RAG-05 server) are still expected to
        # follow the stop -> maintain -> restart lifecycle.
        from chromadb.api.shared_system_client import SharedSystemClient

        SharedSystemClient.clear_system_cache()

    return RebuildReport(
        bundle_dir=str(config.bundle_dir),
        storage_directory=str(config.storage_directory),
        manifest_path=str(config.manifest_path),
        documents_indexed=len(loaded),
        chunks_created=sum(len(doc.chunk_ids) for doc in loaded),
        previous_documents=previous_documents,
        previous_chunks=previous_chunks,
        duration_seconds=time.monotonic() - started,
    )


def status(bundle_dir: str | Path) -> StatusReport:
    """Read-only maintenance report (never mutates, never embeds)."""

    config = load_config(bundle_dir)
    lock_info = read_lock(config.bundle_dir)
    report = StatusReport(
        bundle_dir=str(config.bundle_dir),
        name=config.name,
        config_path=str(config.config_path) if config.config_path else None,
        documents_directory=str(config.documents_directory),
        storage_directory=str(config.storage_directory),
        initialized=config.manifest_path.exists() and config.storage_directory.is_dir(),
        retrieval=config.retrieval_settings(),
        indexing=indexing_signature(config),
        lock_held=lock_info is not None,
        lock_info=lock_info,
    )
    if not report.initialized:
        report.compatibility = "not_initialized"
        report.compatibility_detail = "no manifest/storage; run 'haai-rag build'"
        return report

    try:
        manifest = load_manifest(config.manifest_path)
    except Exception as exc:
        report.consistency_detail = f"manifest unreadable: {exc}"
        return report

    report.documents = len(manifest["documents"])
    report.created_at = manifest.get("created_at")
    report.updated_at = manifest.get("updated_at")
    report.manifest_chunks = sum(
        entry["num_chunks"] for entry in manifest["documents"].values()
    )
    report.compatibility, report.compatibility_detail = _compare_compatibility(
        config, manifest
    )

    try:
        store = VectorStore(config.storage_directory)
        report.chunks = store.count()
        stored_ids = set(store.fetch_all()["ids"])
    except Exception as exc:
        report.consistency_detail = f"storage unreadable: {exc}"
        return report

    manifest_ids = {
        chunk_id
        for entry in manifest["documents"].values()
        for chunk_id in entry["chunk_ids"]
    }
    report.consistent = stored_ids == manifest_ids
    if not report.consistent:
        report.consistency_detail = (
            f"manifest records {len(manifest_ids)} chunk IDs but storage holds "
            f"{len(stored_ids)}; run 'haai-rag rebuild'"
        )

    try:
        discovery = discover_documents(config)
        current: dict[str, str] = {}
        for path in discovery.supported:
            relpath = str(path.relative_to(config.documents_directory).as_posix())
            current[relpath] = _file_hash(path)
        manifest_documents = manifest["documents"]
        report.pending_added = sorted(set(current) - set(manifest_documents))
        report.pending_deleted = sorted(set(manifest_documents) - set(current))
        report.pending_modified = sorted(
            relpath
            for relpath in set(current) & set(manifest_documents)
            if current[relpath] != manifest_documents[relpath]["hash"]
        )
    except Exception as exc:
        report.pending_added = []
        report.pending_modified = []
        report.pending_deleted = []
        report.consistency_detail = (
            report.consistency_detail or ""
        ) + f" documents directory unreadable: {exc}"

    return report
