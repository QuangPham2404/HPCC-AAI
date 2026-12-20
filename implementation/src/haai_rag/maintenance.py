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

All mutating operations hold the per-bundle lock (locks.py) for their whole
duration; the MCP server holds the same lock as the live service, so serving
and maintenance are mutually exclusive in both directions. There is no lock
expiry and no automatic stale-lock recovery (RAG-LOCK-DESIGN.md): a leftover
lock blocks operations until an administrator recovers it explicitly with
'haai-rag release-lock', informed by the read-only diagnosis in lockdiag.py.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config, load_config
from .errors import IngestError, StateError
from .ingest import (
    DiscoverResult,
    discover_documents,
    load_document_chunks,
    prepare_documents,
    remove_generated_path,
    write_state,
)
from .lockdiag import UNLOCKED, diagnose_lock
from .locks import maintenance_lock
from .manifest import (
    MANIFEST_VERSION,
    compatibility_relevant,
    document_entry,
    indexing_signature,
    load_manifest,
    utc_now,
    write_manifest_atomic,
)
from .ownership import (
    describe_ownership,
    inspect_marker,
    new_instance_id,
    require_owned_storage,
    write_marker,
)
from .store import VectorStore, get_embedding_function

_STAGING_SUFFIX = ".rebuild-tmp"
_OLD_SUFFIX = ".rebuild-old"
_FAILED_SUFFIX = ".rebuild-failed"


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
    recovery_notes: list[str] = field(default_factory=list)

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
            "recovery_notes": list(self.recovery_notes),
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
    lock_state: str = "unlocked"
    lock_detail: str | None = None
    lock_action: str | None = None
    ownership: str = "unknown"
    instance_id: str | None = None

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
            "lock": {
                "held": self.lock_held,
                "state": self.lock_state,
                "holder": self.lock_info,
                "detail": self.lock_detail,
                "recommended_action": self.lock_action,
            },
            "ownership": self.ownership,
            "instance_id": self.instance_id,
        }


def compare_compatibility(config: Config, manifest: dict[str, Any]) -> tuple[str, str | None]:
    """Compare the effective configuration against a manifest's persisted
    indexing signature: ``ok``, ``reindex_required`` (chunking changed) or
    ``rebuild_required`` (embedding changed).

    Pure read-only lookup reused by sync/status/serve and, since RAG-06, the
    read-only dashboard (RAG-DASHBOARD-DESIGN.md §5: reuse of existing
    compatibility helpers — no duplicated compatibility rules).
    """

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


# Backwards-compatible private alias (identical function; the public name is
# the RAG-06 dashboard's reuse entry point).
_compare_compatibility = compare_compatibility


def existing_instance_id(config: Config) -> str | None:
    """The bundle's instance id from its manifest (None when absent, unreadable
    or predating ownership tracking)."""

    if not config.manifest_path.exists():
        return None
    try:
        manifest = load_manifest(config.manifest_path)
    except Exception:
        return None
    instance_id = manifest.get("instance_id")
    return instance_id if isinstance(instance_id, str) and instance_id else None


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
        # Ownership is verified before the store is opened: opening a
        # non-database directory would create ChromaDB files inside it.
        manifest = load_manifest(config.manifest_path)
        expected_instance_id = manifest.get("instance_id")
        if not isinstance(expected_instance_id, str) or not expected_instance_id:
            raise StateError(
                f"sync: the manifest of {config.bundle_dir} predates ownership "
                f"tracking (no instance id); run 'haai-rag adopt --bundle "
                f"{config.bundle_dir}' to take ownership of the existing "
                f"database first"
            )
        require_owned_storage(
            config.storage_directory,
            expected_instance_id,
            purpose="sync",
        )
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
                # Record the intended chunk IDs BEFORE inserting: a batched
                # insert can fail after early batches were already written,
                # and the rollback must cover every partially inserted ID
                # (deleting never-inserted IDs is a backend no-op).
                inserted[relpath] = doc_chunks.chunk_ids
                store.add_chunks(
                    doc_chunks.chunk_ids,
                    doc_chunks.texts,
                    doc_chunks.metadatas,
                    config.batch_size,
                    embedding_function=embedding_function,
                )
                current_hashes[relpath] = doc_chunks.content_hash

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
                len(manifest_documents[relpath]["chunk_ids"])
                for relpath in replaced_docs
            )
            report.chunks_after = (
                report.chunks_before - report.chunks_removed + report.chunks_added
            )

            updated_manifest = dict(manifest)
            updated_manifest["updated_at"] = indexed_at
            updated_manifest["indexing"] = indexing_signature(config)
            updated_manifest["documents"] = new_documents
            updated_manifest["manifest_version"] = MANIFEST_VERSION
            # Inside the protected block on purpose: if the manifest write
            # fails after the database mutations succeeded, the rollback
            # below restores the previous valid database, keeping the
            # manifest and index consistent (write_manifest_atomic only
            # raises while the old manifest is still in place).
            write_manifest_atomic(config.manifest_path, updated_manifest)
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


def _clear_client_cache() -> None:
    """Drop chromadb's per-process client cache.

    chromadb caches client systems keyed by path; after rebuild's directory
    swaps, a fresh open must see the storage currently at that path.
    Long-running consumers (RAG-05 server) still follow the design's
    stop -> maintain -> restart lifecycle."""

    from chromadb.api.shared_system_client import SharedSystemClient

    SharedSystemClient.clear_system_cache()


def _verify_swapped_state(
    config: Config, storage: Path, staging_manifest: Path, expected_chunks: int
) -> None:
    """Verify the swapped-in database before committing the new manifest.

    Opens the new storage (fresh, cache-cleared) and checks that the chunk
    count matches what was written and that the staged manifest is readable
    and consistent with it, so the commit step only ever replaces the last
    valid manifest with a verified state."""

    _clear_client_cache()
    store = VectorStore(storage)
    actual = store.count()
    if actual != expected_chunks:
        raise IngestError(
            f"verification of the rebuilt database failed: expected "
            f"{expected_chunks} chunks, found {actual}"
        )
    staged = load_manifest(staging_manifest)
    staged_chunks = sum(
        entry["num_chunks"] for entry in staged["documents"].values()
    )
    if staged_chunks != expected_chunks:
        raise IngestError(
            f"verification of the rebuilt manifest failed: manifest records "
            f"{staged_chunks} chunks, expected {expected_chunks}"
        )


def _consolidate_interrupted_rebuild(
    config: Config,
    storage: Path,
    old: Path,
    failed: Path,
    staging_manifest: Path,
    instance_id: str | None,
) -> list[str]:
    """Reconcile leftovers from a previous rebuild that was interrupted.

    The swap sequence is: storage -> old, staging -> storage, verify, commit
    (os.replace of the staged manifest). The staged-manifest file's presence
    is the commit marker: the commit consumes it atomically, so if it still
    exists the previous rebuild never committed and any database sitting at
    the storage path is an unverified new build — the previous database in
    ``old`` is the last valid state and wins. If it is absent, a leftover
    ``old`` can only be a stale backup from a rebuild whose commit succeeded
    but whose cleanup was interrupted; the live state wins and the stale
    backup is discarded. Returns human-readable notes about what was done.

    Callers must have verified ownership of every involved directory first;
    the destructive steps here re-verify through the ownership-aware
    removal helper.
    """

    notes: list[str] = []
    if staging_manifest.exists():
        if old.exists() and storage.exists():
            remove_generated_path(failed, config, instance_id=instance_id)
            os.rename(storage, failed)
            os.rename(old, storage)
            _clear_client_cache()
            notes.append(
                "restored the previous database from the backup left by an "
                "interrupted rebuild (the unverified partial build was set aside)"
            )
        elif old.exists():
            os.rename(old, storage)
            _clear_client_cache()
            notes.append(
                "restored the previous database from the backup left by an "
                "interrupted rebuild"
            )
    else:
        if old.exists() and not storage.exists():
            os.rename(old, storage)
            _clear_client_cache()
            notes.append(
                "restored the previous database from the backup left by an "
                "interrupted rebuild"
            )
        elif old.exists() and storage.exists():
            remove_generated_path(old, config, instance_id=instance_id)
            notes.append(
                "discarded a stale database backup left by a completed rebuild"
            )
    return notes


def rebuild(bundle_dir: str | Path) -> RebuildReport:
    """Regenerate the whole index from the current documents.

    Builds into a staging storage directory, swaps it in, verifies it and
    only then commits the new manifest (atomic replace). The previous
    database is kept aside as ``<storage>.rebuild-old`` until the commit
    succeeded, so any failure — during staging, the swap, verification or
    the final manifest replacement — restores or preserves the last valid
    database and manifest. Also the recovery path for corrupted or
    embedding-incompatible state.

    Every existing non-empty generated-state directory involved (the live
    storage and any staging/backup/failed leftovers) must carry an ownership
    marker matching the bundle's manifest instance id; anything else is
    refused before a single destructive step, with guidance toward
    ``haai-rag adopt`` (legacy databases) or manual inspection.
    """

    started = time.monotonic()
    config = load_config(bundle_dir)

    with maintenance_lock(config.bundle_dir, command="rebuild"):
        storage = config.storage_directory
        staging = storage.with_name(storage.name + _STAGING_SUFFIX)
        old = storage.with_name(storage.name + _OLD_SUFFIX)
        failed = storage.with_name(storage.name + _FAILED_SUFFIX)
        staging_manifest = config.manifest_path.with_name(
            config.manifest_path.name + _STAGING_SUFFIX
        )

        expected_instance_id = existing_instance_id(config)
        require_owned_storage(storage, expected_instance_id, purpose="rebuild")
        require_owned_storage(staging, expected_instance_id, purpose="rebuild")
        require_owned_storage(old, expected_instance_id, purpose="rebuild")
        require_owned_storage(failed, expected_instance_id, purpose="rebuild")

        # Never pre-clean `old`: it may hold the last valid database of an
        # interrupted rebuild. Unverified leftovers are reconciled first.
        remove_generated_path(
            failed, config, ignore_errors=True, instance_id=expected_instance_id
        )
        recovery_notes = _consolidate_interrupted_rebuild(
            config, storage, old, failed, staging_manifest, expected_instance_id
        )
        remove_generated_path(
            staging, config, ignore_errors=True, instance_id=expected_instance_id
        )
        remove_generated_path(staging_manifest, config, ignore_errors=True)
        if old.is_dir() and old.exists() and not any(old.iterdir()):
            remove_generated_path(old, config, ignore_errors=True)

        instance_id = expected_instance_id or new_instance_id()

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

        try:
            discovery, loaded = prepare_documents(config)
            write_state(
                config, loaded, staging, staging_manifest, instance_id=instance_id
            )
        except Exception:
            remove_generated_path(
                staging, config, ignore_errors=True, instance_id=instance_id
            )
            remove_generated_path(staging_manifest, config, ignore_errors=True)
            remove_generated_path(
                failed, config, ignore_errors=True, instance_id=instance_id
            )
            raise
        expected_chunks = sum(len(doc.chunk_ids) for doc in loaded)

        old_moved_aside = False
        new_storage_placed = False
        try:
            if storage.exists():
                os.rename(storage, old)
                old_moved_aside = True
            os.rename(staging, storage)
            new_storage_placed = True
            _verify_swapped_state(config, storage, staging_manifest, expected_chunks)
            # Commit point: from here on the new state is verified.
            os.replace(staging_manifest, config.manifest_path)
        except Exception as exc:
            recovery_errors: list[str] = []
            if new_storage_placed:
                try:
                    os.rename(storage, failed)
                except OSError as move_exc:
                    recovery_errors.append(
                        f"could not set the unverified new database aside: {move_exc}"
                    )
            if old_moved_aside and not recovery_errors:
                try:
                    os.rename(old, storage)
                except OSError as restore_exc:
                    recovery_errors.append(
                        f"could not restore the previous database: {restore_exc}"
                    )
            if recovery_errors:
                raise IngestError(
                    f"rebuild failed ({exc}) and recovery was incomplete "
                    f"({recovery_errors}); the last valid database backup is "
                    f"preserved at {old} and the manifest was left untouched — "
                    f"inspect the bundle, restore {old} to {storage} if "
                    f"necessary, then run 'haai-rag rebuild' again"
                ) from exc
            _clear_client_cache()
            remove_generated_path(
                failed, config, ignore_errors=True, instance_id=instance_id
            )
            remove_generated_path(
                staging, config, ignore_errors=True, instance_id=instance_id
            )
            remove_generated_path(staging_manifest, config, ignore_errors=True)
            raise IngestError(
                f"rebuild failed and the previous valid database and manifest "
                f"were restored intact ({type(exc).__name__}: {exc})"
            ) from exc

        # Committed: only now is the backup stale. `old` carries the previous
        # storage's ownership marker (== the manifest's instance id, verified
        # before the swap), so discarding it is ownership-checked as well.
        remove_generated_path(
            old, config, ignore_errors=True, instance_id=expected_instance_id
        )
        remove_generated_path(
            failed, config, ignore_errors=True, instance_id=instance_id
        )
        remove_generated_path(
            staging, config, ignore_errors=True, instance_id=instance_id
        )
        _clear_client_cache()

    report = RebuildReport(
        bundle_dir=str(config.bundle_dir),
        storage_directory=str(config.storage_directory),
        manifest_path=str(config.manifest_path),
        documents_indexed=len(loaded),
        chunks_created=expected_chunks,
        previous_documents=previous_documents,
        previous_chunks=previous_chunks,
        duration_seconds=time.monotonic() - started,
    )
    report.recovery_notes = recovery_notes
    return report


@dataclass
class AdoptReport:
    bundle_dir: str
    storage_directory: str
    manifest_path: str
    instance_id: str
    documents: int
    chunks: int
    already_owned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "bundle_dir": self.bundle_dir,
            "storage_directory": self.storage_directory,
            "manifest_path": self.manifest_path,
            "instance_id": self.instance_id,
            "documents": self.documents,
            "chunks": self.chunks,
            "already_owned": self.already_owned,
        }


def adopt(bundle_dir: str | Path) -> AdoptReport:
    """Take explicit, verified ownership of an existing database.

    The adoption procedure for databases created before ownership tracking:
    the storage must be a readable database whose chunk IDs exactly match
    the bundle's manifest, and it must not carry a foreign ownership marker.
    Only then are the ownership marker and the manifest's instance id
    written. Arbitrary directories are never adopted blindly.
    """

    config = load_config(bundle_dir)

    with maintenance_lock(config.bundle_dir, command="adopt"):
        manifest = load_manifest(config.manifest_path)
        if not config.storage_directory.is_dir():
            raise StateError(
                f"adopt: storage directory {config.storage_directory} does not "
                f"exist; nothing to adopt"
            )
        if not any(config.storage_directory.iterdir()):
            raise StateError(
                f"adopt: storage directory {config.storage_directory} is empty; "
                f"nothing to adopt — run 'haai-rag build' instead"
            )

        manifest_instance_id = manifest.get("instance_id")
        if not isinstance(manifest_instance_id, str) or not manifest_instance_id:
            manifest_instance_id = None
        status, marker_id = inspect_marker(config.storage_directory)
        if status == "invalid":
            raise StateError(
                f"adopt: storage directory {config.storage_directory} has an "
                f"unreadable ownership marker; not adopting — inspect it manually"
            )
        if status == "present":
            if manifest_instance_id is not None and marker_id == manifest_instance_id:
                return AdoptReport(
                    bundle_dir=str(config.bundle_dir),
                    storage_directory=str(config.storage_directory),
                    manifest_path=str(config.manifest_path),
                    instance_id=marker_id or "",
                    documents=len(manifest["documents"]),
                    chunks=sum(
                        entry["num_chunks"]
                        for entry in manifest["documents"].values()
                    ),
                    already_owned=True,
                )
            raise StateError(
                f"adopt: storage directory {config.storage_directory} carries an "
                f"ownership marker that does not match this bundle's manifest; "
                f"not adopting — it may belong to another RAG instance"
            )

        store, stored = _open_and_verify_consistency(config, manifest)

        instance_id = manifest_instance_id or new_instance_id()
        write_marker(config.storage_directory, instance_id)
        updated_manifest = dict(manifest)
        updated_manifest["instance_id"] = instance_id
        updated_manifest["updated_at"] = utc_now()
        write_manifest_atomic(config.manifest_path, updated_manifest)

    return AdoptReport(
        bundle_dir=str(config.bundle_dir),
        storage_directory=str(config.storage_directory),
        manifest_path=str(config.manifest_path),
        instance_id=instance_id,
        documents=len(manifest["documents"]),
        chunks=len(stored["ids"]),
    )


def _open_and_verify_consistency(
    config: Config, manifest: dict[str, Any]
) -> tuple[VectorStore, dict[str, Any]]:
    """Open the storage and verify it exactly matches the manifest.

    Refuses before opening when the directory does not look like a ChromaDB
    database, so adoption never creates database files inside an unrelated
    directory.
    """

    if not (config.storage_directory / "chroma.sqlite3").exists():
        raise StateError(
            f"adopt: storage at {config.storage_directory} does not contain a "
            f"readable database (no chroma.sqlite3); not adopting — if this is "
            f"not a RAG database, point storage.directory elsewhere"
        )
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
            f"adopt: storage at {config.storage_directory} does not match the "
            f"manifest ({len(stored_ids)} chunks stored, {len(manifest_ids)} "
            f"recorded); not adopting — verify the bundle with "
            f"'haai-rag status'"
        )
    return store, stored


def status(bundle_dir: str | Path) -> StatusReport:
    """Read-only maintenance report (never mutates, never embeds)."""

    config = load_config(bundle_dir)
    lock_diagnosis = diagnose_lock(config.bundle_dir)
    report = StatusReport(
        bundle_dir=str(config.bundle_dir),
        name=config.name,
        config_path=str(config.config_path) if config.config_path else None,
        documents_directory=str(config.documents_directory),
        storage_directory=str(config.storage_directory),
        initialized=config.manifest_path.exists() and config.storage_directory.is_dir(),
        retrieval=config.retrieval_settings(),
        indexing=indexing_signature(config),
        lock_held=lock_diagnosis.state != UNLOCKED,
        lock_info=(
            lock_diagnosis.holder
            if lock_diagnosis.holder is not None
            else (
                {
                    "kind": lock_diagnosis.kind,
                    "command": lock_diagnosis.command,
                    "host": lock_diagnosis.host,
                    "pid": lock_diagnosis.pid,
                    "started": lock_diagnosis.started,
                }
                if lock_diagnosis.state != UNLOCKED
                else None
            )
        ),
        lock_state=lock_diagnosis.state,
        lock_detail=lock_diagnosis.detail,
        lock_action=lock_diagnosis.recommended_action,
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
    manifest_instance_id = manifest.get("instance_id")
    if isinstance(manifest_instance_id, str) and manifest_instance_id:
        report.instance_id = manifest_instance_id
    if not (config.storage_directory / "chroma.sqlite3").exists():
        # Never open a non-database directory: the ChromaDB client would
        # create files inside it. Report without side effects instead.
        report.ownership = "not_a_database"
        report.consistency_detail = (
            f"storage directory {config.storage_directory} does not contain a "
            f"readable database (no chroma.sqlite3)"
        )
        return report
    report.ownership = describe_ownership(
        config.storage_directory, report.instance_id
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
