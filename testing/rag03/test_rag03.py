"""RAG-03 acceptance tests: manual database maintenance.

Covers R03-AC1..R03-AC4 and the local half of R03-AC5 (the PRACE run uses
prace-job.sh; evidence under evidence/). Run with the implementation
virtualenv from the repository root:

    implementation/.venv/bin/python -m unittest discover -s testing/rag03 -t . -v
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FIXTURES = Path(__file__).resolve().parent.parent / "rag02" / "fixtures"
PYTHON = sys.executable

from haai_rag.config import load_config  # noqa: E402
from haai_rag.errors import (  # noqa: E402
    ConfigError,
    IngestError,
    MaintenanceLockError,
    StateError,
)
from haai_rag.ingest import build  # noqa: E402
from haai_rag.locks import LOCK_FILENAME, lock_path  # noqa: E402
from haai_rag.maintenance import adopt, rebuild, status, sync  # noqa: E402
from haai_rag.manifest import load_manifest  # noqa: E402
from haai_rag.ownership import marker_path, write_marker  # noqa: E402
from haai_rag.store import VectorStore, get_embedding_function  # noqa: E402


def copy_alpha() -> Path:
    target = Path(tempfile.mkdtemp(prefix="rag03-")) / "alpha"
    shutil.copytree(FIXTURES / "bundle_alpha", target)
    return target


def open_store(bundle: Path) -> VectorStore:
    return VectorStore(load_config(bundle).storage_directory)


def snapshot(store: VectorStore) -> dict:
    fetched = store.fetch_all()
    return {
        "ids": sorted(fetched["ids"]),
        "by_id": {
            cid: {
                "document": fetched["documents"][i],
                "metadata": fetched["metadatas"][i],
                "embedding": list(fetched["embeddings"][i]),
            }
            for i, cid in enumerate(fetched["ids"])
        },
    }


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PYTHON, "-m", "haai_rag", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )


class CountingEmbedding:
    """Counts real MiniLM embedding invocations.

    Instruments ONNXMiniLM_L6_V2.__call__ — the single choke point every
    DefaultEmbeddingFunction call flows through (chromadb instantiates a
    fresh ONNXMiniLM_L6_V2 per call). No embedding function is substituted,
    so classes, registry entries, isinstance checks and the persisted
    collection configuration all stay exactly as in production.
    """

    def __init__(self):
        self.calls = 0
        self.texts = 0


def patch_counting_embedding(counter):
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import (
        ONNXMiniLM_L6_V2,
    )

    original = ONNXMiniLM_L6_V2.__call__

    def counting_call(self, input):
        counter.calls += 1
        counter.texts += len(input)
        return original(self, input)

    return mock.patch.object(ONNXMiniLM_L6_V2, "__call__", counting_call)


class IncrementalSyncTests(unittest.TestCase):
    """R03-AC1: all change types detected and applied correctly."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_alpha()
        build(cls.bundle)
        cls.store = open_store(cls.bundle)
        cls.before = snapshot(cls.store)

    def test_add_modify_delete_and_skip(self):
        docs = self.bundle / "docs"
        (docs / "visualization.md").write_text(
            "Visualization nodes provide 8 GPUs each for remote rendering "
            "and ParaView sessions.\n"
        )
        job_doc = docs / "job_submission.md"
        original_stat = job_doc.stat()
        job_doc.write_text(
            job_doc.read_text()
            + "\nThe batch partition walltime limit was raised to 72 hours.\n"
        )
        os.utime(job_doc, (original_stat.st_atime, original_stat.st_mtime))
        (docs / "storage_guide.rst").unlink()
        nested = docs / "nested" / "job_submission.md"
        nested.write_text(
            "Advanced Job Topics rewritten: dependencies now support "
            "aftercorr chains.\n"
        )

        counter = CountingEmbedding()
        with patch_counting_embedding(counter):
            report = sync(self.bundle)

        self.assertEqual(report.added, ["visualization.md"])
        self.assertEqual(report.modified, ["job_submission.md", "nested/job_submission.md"])
        self.assertEqual(report.deleted, ["storage_guide.rst"])
        self.assertEqual(
            report.unchanged,
            ["getting_started.txt", "gpu_guide.pdf", "onboarding.docx"],
        )
        self.assertEqual(report.chunks_before, 9)
        self.assertEqual(report.chunks_after, len(report.added) * 0 + report.chunks_before
                         - report.chunks_removed + report.chunks_added)

        after = snapshot(self.store)
        gone = set(self.before["ids"]) - set(after["ids"])
        self.assertTrue(all(cid.startswith(("storage_guide.rst", "job_submission.md", "nested/")) for cid in gone))
        self.assertTrue(any(cid.startswith("visualization.md::") for cid in after["ids"]))
        job_text = "\n".join(
            chunk["document"]
            for cid, chunk in after["by_id"].items()
            if cid.startswith("job_submission.md::")
        )
        self.assertIn("72 hours", job_text)

        for unchanged_doc in ("getting_started.txt", "gpu_guide.pdf", "onboarding.docx"):
            old_ids = [
                cid
                for cid in self.before["ids"]
                if cid.startswith(f"{unchanged_doc}::")
            ]
            self.assertTrue(old_ids)
            for cid in old_ids:
                self.assertEqual(after["by_id"][cid], self.before["by_id"][cid])

        manifest = load_manifest(self.bundle / "manifest.json")
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])

        expected_embedded_texts = report.chunks_added
        self.assertEqual(counter.calls > 0, expected_embedded_texts > 0)
        self.assertEqual(counter.texts, expected_embedded_texts)

        result = self.store.query(
            ["remote rendering GPUs"],
            3,
            embedding_function=get_embedding_function(),
        )
        self.assertTrue(result["ids"][0][0].startswith("visualization.md"))

    def test_hash_change_detection_ignores_timestamps(self):
        docs = self.bundle / "docs"
        target = docs / "getting_started.txt"
        stat_before = target.stat()
        target.write_text(
            target.read_text() + "\nNew appendix: maintenance windows.\n"
        )
        os.utime(target, (stat_before.st_atime, stat_before.st_mtime))
        report = status(self.bundle)
        self.assertIn("getting_started.txt", report.pending_modified)
        with patch_counting_embedding(CountingEmbedding()):
            sync_report = sync(self.bundle)
        self.assertIn("getting_started.txt", sync_report.modified)


class NoopAndCompatibilityTests(unittest.TestCase):
    """R03-AC2: no-op sync and configuration compatibility rules."""

    def setUp(self):
        self.bundle = copy_alpha()
        build(self.bundle)
        self.store = open_store(self.bundle)
        self.manifest_before = (self.bundle / "manifest.json").read_bytes()

    def test_noop_sync_regenerates_nothing(self):
        counter = CountingEmbedding()
        with patch_counting_embedding(counter):
            report = sync(self.bundle)
        self.assertFalse(report.added)
        self.assertFalse(report.modified)
        self.assertFalse(report.deleted)
        self.assertEqual(len(report.unchanged), 6)
        self.assertEqual(report.chunks_added, 0)
        self.assertEqual(counter.calls, 0)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), self.manifest_before)

    def test_retrieval_only_change_never_reembeds(self):
        (self.bundle / "config.yaml").write_text(
            "retrieval:\n  top_k: 3\n  distance_threshold: 1.5\n"
        )
        counter = CountingEmbedding()
        with patch_counting_embedding(counter):
            report = sync(self.bundle)
        self.assertEqual(counter.calls, 0)
        self.assertFalse(report.added + report.modified + report.deleted)
        manifest = load_manifest(self.bundle / "manifest.json")
        self.assertEqual(manifest["indexing"]["batch_size"], 200)

    def test_chunking_change_reindexes_all_documents(self):
        (self.bundle / "config.yaml").write_text(
            "ingestion:\n  chunking:\n    size: 500\n    overlap: 50\n"
        )
        counter = CountingEmbedding()
        with patch_counting_embedding(counter):
            report = sync(self.bundle)
        self.assertTrue(report.reindexed_all)
        self.assertEqual(len(report.modified), 6)
        self.assertFalse(report.unchanged)
        self.assertGreater(counter.calls, 0)
        manifest = load_manifest(self.bundle / "manifest.json")
        self.assertEqual(manifest["indexing"]["chunking"], {
            "strategy": "recursive_character", "size": 500, "overlap": 50,
        })
        after = snapshot(self.store)
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])
        self.assertTrue(
            any(cid.startswith("job_submission.md::") for cid in after["ids"])
        )

    def test_unsupported_embedding_selector_rejected(self):
        (self.bundle / "config.yaml").write_text(
            "ingestion:\n  embedding:\n    model: minilm-large\n"
        )
        with self.assertRaises(ConfigError):
            sync(self.bundle)

    def test_embedding_identity_change_requires_rebuild(self):
        manifest = load_manifest(self.bundle / "manifest.json")
        manifest["indexing"]["embedding"]["model"] = "controlled-fixture-other-model"
        (self.bundle / "manifest.json").write_text(json.dumps(manifest, indent=2))
        before = snapshot(self.store)
        counter = CountingEmbedding()
        with patch_counting_embedding(counter):
            with self.assertRaises(StateError) as ctx:
                sync(self.bundle)
        self.assertIn("rebuild", str(ctx.exception))
        self.assertEqual(counter.calls, 0)
        self.assertEqual(snapshot(self.store), before)
        report = status(self.bundle)
        self.assertEqual(report.compatibility, "rebuild_required")


class FailurePreservationTests(unittest.TestCase):
    """R03-AC3: last valid state survives failed maintenance."""

    def setUp(self):
        self.bundle = copy_alpha()
        build(self.bundle)
        self.store = open_store(self.bundle)
        self.before = snapshot(self.store)
        self.manifest_before = (self.bundle / "manifest.json").read_bytes()
        docs = self.bundle / "docs"
        (docs / "new_doc.md").write_text("A brand new document about compilers.\n")
        target = docs / "getting_started.txt"
        target.write_text(target.read_text() + "\nEdited line.\n")

    def test_sync_failure_after_partial_writes_rolls_back(self):
        from haai_rag.store import VectorStore as Store

        original = Store.add_chunks
        state = {"calls": 0}

        def failing_add(self, ids, documents, metadatas, batch_size, **kwargs):
            state["calls"] += 1
            if state["calls"] == 2:
                raise RuntimeError("injected failure after partial writes")
            return original(self, ids, documents, metadatas, batch_size, **kwargs)

        with mock.patch.object(Store, "add_chunks", failing_add):
            with self.assertRaises(IngestError) as ctx:
                sync(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        self.assertGreaterEqual(state["calls"], 2)

        self.assertEqual(snapshot(self.store), self.before)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), self.manifest_before)
        result = self.store.query(
            ["getting started"],
            2,
            embedding_function=get_embedding_function(),
        )
        self.assertTrue(all(cid in self.before["ids"] for cid in result["ids"][0]))

        report = sync(self.bundle)
        self.assertEqual(report.added, ["new_doc.md"])
        self.assertEqual(report.modified, ["getting_started.txt"])
        after = snapshot(self.store)
        self.assertTrue(any(cid.startswith("new_doc.md::") for cid in after["ids"]))

    def test_sync_failure_restores_original_embeddings(self):
        from haai_rag.store import VectorStore as Store

        original = Store.delete_chunks

        def failing_delete(self, ids):
            original(self, ids)
            raise RuntimeError("injected failure after deletes")

        with mock.patch.object(Store, "delete_chunks", failing_delete):
            with self.assertRaises(IngestError):
                sync(self.bundle)
        after = snapshot(self.store)
        self.assertEqual(after, self.before)
        for cid, chunk in self.before["by_id"].items():
            self.assertEqual(after["by_id"][cid]["embedding"], chunk["embedding"])

    def test_failed_rebuild_protects_existing_state(self):
        from haai_rag.ingest import write_state

        def failing_write(*args, **kwargs):
            raise RuntimeError("injected rebuild failure")

        with mock.patch("haai_rag.maintenance.write_state", failing_write):
            with self.assertRaises(RuntimeError):
                rebuild(self.bundle)

        self.assertEqual(snapshot(self.store), self.before)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), self.manifest_before)
        config = load_config(self.bundle)
        self.assertFalse(
            config.storage_directory.with_name(
                config.storage_directory.name + ".rebuild-tmp"
            ).exists()
        )
        report = rebuild(self.bundle)
        self.assertGreaterEqual(report.chunks_created, len(self.before["ids"]))
        manifest = load_manifest(self.bundle / "manifest.json")
        self.assertIn("new_doc.md", manifest["documents"])
        after = snapshot(open_store(self.bundle))
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])

    def test_overlapping_maintenance_blocked_and_instances_isolated(self):
        other = copy_alpha()
        build(other)
        lock = lock_path(self.bundle)
        lock.write_text(
            json.dumps({"host": "otherhost", "pid": 4242, "started": "2026-12-18T00:00:00+00:00", "command": "sync"})
        )
        os.utime(lock, None)
        try:
            with self.assertRaises(MaintenanceLockError):
                sync(self.bundle)
            with self.assertRaises(MaintenanceLockError):
                rebuild(self.bundle)
            report = status(self.bundle)
            self.assertTrue(report.lock_held)
            self.assertEqual(report.lock_info.get("pid"), 4242)
            sync(other)
            rebuild(other)
        finally:
            lock.unlink(missing_ok=True)
        sync(self.bundle)

    def test_aged_lock_is_never_automatically_removed(self):
        # RAG-LOCK-DESIGN.md: no expiry, no automatic stale-lock recovery.
        # A leftover lock of any age blocks maintenance until an
        # administrator recovers it explicitly.
        from haai_rag.lockdiag import UNKNOWN, diagnose_lock, perform_lock_release

        lock = lock_path(self.bundle)
        lock.write_text(
            json.dumps({"host": "oldhost", "pid": 1, "started": "long ago", "command": "sync"})
        )
        stale = 1000000000
        os.utime(lock, (stale, stale))
        try:
            with self.assertRaises(MaintenanceLockError) as ctx:
                sync(self.bundle)
            self.assertIn("check-lock", str(ctx.exception))
            self.assertTrue(lock.exists(), "an aged lock must never be removed automatically")
            diagnosis = diagnose_lock(self.bundle)
            self.assertEqual(diagnosis.state, UNKNOWN)
            report = status(self.bundle)
            self.assertTrue(report.lock_held)
            self.assertEqual(report.lock_state, UNKNOWN)
        finally:
            # explicit administrator recovery (other-host holder: verified idle)
            result = perform_lock_release(
                self.bundle,
                expected_raw=lock.read_bytes(),
                authorized_state=UNKNOWN,
            )
            self.assertEqual(result.outcome, "released")
        self.assertFalse(lock.exists())
        report = sync(self.bundle)
        self.assertEqual(report.added, ["new_doc.md"])

    def test_sync_on_uninitialized_or_inconsistent_state(self):
        fresh = Path(tempfile.mkdtemp(prefix="rag03-fresh-")) / "b"
        shutil.copytree(FIXTURES / "bundle_beta", fresh)
        with self.assertRaises(Exception):
            sync(fresh)

        manifest = load_manifest(self.bundle / "manifest.json")
        first = sorted(manifest["documents"])[0]
        manifest["documents"][first]["chunk_ids"].append("ghost::00000")
        (self.bundle / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(StateError) as ctx:
            sync(self.bundle)
        self.assertIn("rebuild", str(ctx.exception))


class CliAndManualTriggerTests(unittest.TestCase):
    """R03-AC4: end-to-end CLI, exit codes, read-only status, manual trigger."""

    def setUp(self):
        self.bundle = copy_alpha()

    def test_full_lifecycle_exit_codes_and_summaries(self):
        result = run_cli("build", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("documents indexed : 6", result.stdout)

        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("manifest and index agree", result.stdout)
        self.assertIn("0 added, 0 modified, 0 deleted", result.stdout)

        docs = self.bundle / "docs"
        (docs / "storage_guide.rst").unlink()
        (docs / "extra.txt").write_text("Extra document about compilers.\n")

        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertIn("1 added, 0 modified, 1 deleted", result.stdout)
        self.assertIn("- storage_guide.rst", result.stdout)
        self.assertIn("+ extra.txt", result.stdout)

        result = run_cli("sync", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("deleted  : storage_guide.rst", result.stdout)
        self.assertIn("added    : extra.txt", result.stdout)

        result = run_cli("rebuild", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rebuilt knowledge state", result.stdout)

        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0)
        self.assertIn("6 document(s)", result.stdout)
        self.assertIn("8 chunk(s)", result.stdout)

    def test_status_is_readonly(self):
        run_cli("build", "--bundle", str(self.bundle))
        manifest_path = self.bundle / "manifest.json"
        manifest_bytes = manifest_path.read_bytes()
        manifest_mtime = manifest_path.stat().st_mtime_ns
        store = open_store(self.bundle)
        ids_before = sorted(store.fetch_all()["ids"])

        def boom(*args, **kwargs):
            raise AssertionError("status must not create the embedding function")

        with mock.patch("haai_rag.maintenance.get_embedding_function", boom), \
                mock.patch("haai_rag.store.get_embedding_function", boom), \
                mock.patch("haai_rag.ingest.get_embedding_function", boom):
            report = status(self.bundle)
        self.assertTrue(report.initialized)
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0)

        self.assertEqual(manifest_path.read_bytes(), manifest_bytes)
        self.assertEqual(manifest_path.stat().st_mtime_ns, manifest_mtime)
        self.assertEqual(sorted(open_store(self.bundle).fetch_all()["ids"]), ids_before)

    def test_status_on_uninitialized_bundle(self):
        fresh = Path(tempfile.mkdtemp(prefix="rag03-uninit-")) / "b"
        shutil.copytree(FIXTURES / "bundle_beta", fresh)
        result = run_cli("status", "--bundle", str(fresh))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("NOT INITIALIZED", result.stdout)
        self.assertFalse((fresh / "manifest.json").exists())
        self.assertFalse((fresh / "chroma_data").exists())

    def test_editing_files_alone_never_mutates(self):
        run_cli("build", "--bundle", str(self.bundle))
        store = open_store(self.bundle)
        before = snapshot(store)
        manifest_bytes = (self.bundle / "manifest.json").read_bytes()

        docs = self.bundle / "docs"
        (docs / "job_submission.md").write_text("Totally rewritten job guide.\n")
        (self.bundle / "config.yaml").write_text("retrieval:\n  top_k: 2\n")
        import time as _time

        _time.sleep(1.1)

        self.assertEqual(snapshot(open_store(self.bundle)), before)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), manifest_bytes)

    def test_rebuild_from_current_corpus(self):
        run_cli("build", "--bundle", str(self.bundle))
        docs = self.bundle / "docs"
        (docs / "onboarding.docx").unlink()
        (docs / "notes.rst").write_text("ReStructured notes about modules.\n")
        result = run_cli("rebuild", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = load_manifest(self.bundle / "manifest.json")
        self.assertIn("notes.rst", manifest["documents"])
        self.assertNotIn("onboarding.docx", manifest["documents"])
        after = snapshot(open_store(self.bundle))
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])
        self.assertFalse(any(cid.startswith("onboarding.docx") for cid in after["ids"]))

    def test_lock_conflict_exit_code_via_cli(self):
        run_cli("build", "--bundle", str(self.bundle))
        lock = lock_path(self.bundle)
        lock.write_text('{"host": "h", "pid": 1, "started": "now", "command": "sync"}')
        os.utime(lock, None)
        try:
            result = run_cli("sync", "--bundle", str(self.bundle))
            self.assertEqual(result.returncode, 1)
            self.assertIn("maintenance already in progress", result.stderr)
        finally:
            lock.unlink()

    def test_state_reopenable_in_fresh_process_after_sync(self):
        run_cli("build", "--bundle", str(self.bundle))
        (self.bundle / "docs" / "quicknote.md").write_text(
            "Quick note: use sinfo to inspect partitions.\n"
        )
        run_cli("sync", "--bundle", str(self.bundle))
        config = load_config(self.bundle)
        script = (
            "import chromadb, json\n"
            "from chromadb.config import Settings\n"
            f"client = chromadb.PersistentClient(path={str(config.storage_directory)!r}, "
            "settings=Settings(anonymized_telemetry=False))\n"
            "col = client.get_collection('haai_rag')\n"
            "print(json.dumps({'count': col.count()}))\n"
        )
        result = subprocess.run([PYTHON, "-c", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertGreater(payload["count"], 9)


class SyncFailureInjectionTests(unittest.TestCase):
    """Follow-up: deterministic failure injection at the two unprotected
    sync failure points (mid-batch insertion; final manifest write)."""

    def setUp(self):
        self.bundle = copy_alpha()
        (self.bundle / "config.yaml").write_text(
            "ingestion:\n  chunking:\n    size: 200\n    overlap: 20\n"
        )
        build(self.bundle)
        self.store = open_store(self.bundle)
        self.before = snapshot(self.store)
        self.manifest_before = (self.bundle / "manifest.json").read_bytes()
        docs = self.bundle / "docs"
        target = docs / "getting_started.txt"
        target.write_text(
            target.read_text()
            + "\nAppendix A: maintenance windows are announced weekly.\n"
            "Appendix B: the batch partition limit is now 72 hours.\n"
            "Appendix C: node health is published on the status page.\n"
        )
        (docs / "zz_new.md").write_text("A brand new document about compilers.\n")

    def assert_previous_state_intact(self):
        after = snapshot(open_store(self.bundle))
        self.assertEqual(after, self.before)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )

    def test_midbatch_insertion_failure_rolls_back_fully(self):
        from haai_rag.store import VectorStore as Store

        original = Store.add_chunks
        calls = {"n": 0}

        def partial_add(self, ids, documents, metadatas, batch_size, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                original(
                    self, ids[:1], documents[:1], metadatas[:1], batch_size, **kwargs
                )
                raise RuntimeError("injected mid-batch insertion failure")
            return original(self, ids, documents, metadatas, batch_size, **kwargs)

        with mock.patch.object(Store, "add_chunks", partial_add):
            with self.assertRaises(IngestError) as ctx:
                sync(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        # first call performed the real partial insert before raising; at
        # least one further call is the rollback restoring the old chunks
        self.assertGreaterEqual(calls["n"], 2)
        self.assert_previous_state_intact()

        report = sync(self.bundle)
        self.assertEqual(report.added, ["zz_new.md"])
        self.assertEqual(report.modified, ["getting_started.txt"])
        self.assertGreater(report.chunks_added, 2)

    def test_manifest_write_failure_after_db_writes_rolls_back(self):
        with mock.patch(
            "haai_rag.maintenance.write_manifest_atomic",
            side_effect=RuntimeError("injected manifest write failure"),
        ):
            with self.assertRaises(IngestError) as ctx:
                sync(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        self.assert_previous_state_intact()

        report = sync(self.bundle)
        self.assertEqual(report.added, ["zz_new.md"])
        self.assertEqual(report.modified, ["getting_started.txt"])


class RebuildFailureInjectionTests(unittest.TestCase):
    """Follow-up: deterministic failure injection at the rebuild replacement
    boundaries, and interrupted-rebuild consolidation."""

    def setUp(self):
        self.bundle = copy_alpha()
        build(self.bundle)
        self.store = open_store(self.bundle)
        self.before = snapshot(self.store)
        self.manifest_before = (self.bundle / "manifest.json").read_bytes()

    def derived_paths(self):
        config = load_config(self.bundle)
        storage = config.storage_directory
        return {
            "storage": storage,
            "staging": storage.with_name(storage.name + ".rebuild-tmp"),
            "old": storage.with_name(storage.name + ".rebuild-old"),
            "failed": storage.with_name(storage.name + ".rebuild-failed"),
            "staging_manifest": config.manifest_path.with_name(
                config.manifest_path.name + ".rebuild-tmp"
            ),
        }

    def assert_no_derived_leftovers(self):
        paths = self.derived_paths()
        for name in ("staging", "old", "failed", "staging_manifest"):
            self.assertFalse(paths[name].exists(), f"leftover {name} after rebuild")

    def assert_previous_state_intact(self):
        self.assertEqual(snapshot(open_store(self.bundle)), self.before)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )

    def _patch_os(self, func_name: str, src_suffix: str, dst_suffix: str):
        real = getattr(os, func_name)

        def selective(src, dst):
            if str(src).endswith(src_suffix) and str(dst).endswith(dst_suffix):
                raise OSError(f"injected {func_name} failure: {src} -> {dst}")
            return real(src, dst)

        return mock.patch(f"os.{func_name}", selective)

    def test_manifest_commit_failure_restores_previous_database(self):
        paths = self.derived_paths()
        with self._patch_os(
            "replace", paths["staging_manifest"].name, "manifest.json"
        ):
            with self.assertRaises(IngestError) as ctx:
                rebuild(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        self.assert_previous_state_intact()
        self.assert_no_derived_leftovers()

        report = rebuild(self.bundle)
        self.assertEqual(report.chunks_created, len(self.before["ids"]))
        self.assertFalse(report.recovery_notes)

    def test_swap_rename_failure_restores_previous_database(self):
        paths = self.derived_paths()
        with self._patch_os(
            "rename", paths["staging"].name, paths["storage"].name
        ):
            with self.assertRaises(IngestError) as ctx:
                rebuild(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        self.assert_previous_state_intact()
        self.assert_no_derived_leftovers()

        rebuild(self.bundle)

    def test_verification_failure_restores_previous_database(self):
        with mock.patch(
            "haai_rag.maintenance._verify_swapped_state",
            side_effect=IngestError("injected verification failure"),
        ):
            with self.assertRaises(IngestError) as ctx:
                rebuild(self.bundle)
        self.assertIn("restored", str(ctx.exception))
        self.assert_previous_state_intact()
        self.assert_no_derived_leftovers()

        rebuild(self.bundle)

    def simulate_interrupted_before_commit(self):
        """Reproduce a rebuild crash after the swap but before the manifest
        commit: the previous database sits in the backup, an unverified new
        build (carrying this instance's ownership marker, as any real
        interrupted build does) occupies the storage slot, and the staged
        manifest still exists."""

        paths = self.derived_paths()
        instance_id = load_manifest(self.bundle / "manifest.json")["instance_id"]
        os.rename(paths["storage"], paths["old"])
        paths["storage"].mkdir()
        (paths["storage"] / "marker.txt").write_text("unverified partial rebuild\n")
        write_marker(paths["storage"], instance_id)
        paths["staging_manifest"].write_text("{}\n")

    def test_interrupted_before_commit_restores_previous_database(self):
        paths = self.derived_paths()
        self.simulate_interrupted_before_commit()

        report = rebuild(self.bundle)
        self.assertTrue(
            any("interrupted rebuild" in note for note in report.recovery_notes),
            report.recovery_notes,
        )
        self.assertFalse((paths["storage"] / "marker.txt").exists())
        manifest = load_manifest(self.bundle / "manifest.json")
        after = snapshot(open_store(self.bundle))
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])
        self.assert_no_derived_leftovers()

    def test_interrupted_after_commit_discards_stale_backup(self):
        paths = self.derived_paths()
        rebuild(self.bundle)
        self.assertFalse(paths["old"].exists())
        shutil.copytree(paths["storage"], paths["old"])

        report = rebuild(self.bundle)
        self.assertTrue(
            any("stale" in note for note in report.recovery_notes),
            report.recovery_notes,
        )
        self.assertFalse(paths["old"].exists())
        manifest = load_manifest(self.bundle / "manifest.json")
        after = snapshot(open_store(self.bundle))
        manifest_ids = sorted(
            cid for entry in manifest["documents"].values() for cid in entry["chunk_ids"]
        )
        self.assertEqual(manifest_ids, after["ids"])

    def test_leftover_backup_never_deleted_when_new_build_fails(self):
        paths = self.derived_paths()
        self.simulate_interrupted_before_commit()

        with mock.patch(
            "haai_rag.maintenance.write_state",
            side_effect=RuntimeError("injected staging build failure"),
        ):
            with self.assertRaises(RuntimeError):
                rebuild(self.bundle)

        self.assert_previous_state_intact()
        self.assertFalse((paths["storage"] / "marker.txt").exists())
        self.assertFalse(paths["old"].exists())
        self.assert_no_derived_leftovers()

        rebuild(self.bundle)

    def test_rebuild_preserves_unrelated_bundle_content(self):
        (self.bundle / "notes.txt").write_text("admin notes, not RAG state\n")
        unrelated = self.bundle / "unrelated_dir"
        unrelated.mkdir()
        (unrelated / "keep.txt").write_text("keep me\n")

        rebuild(self.bundle)

        self.assertEqual((self.bundle / "notes.txt").read_text(), "admin notes, not RAG state\n")
        self.assertEqual((unrelated / "keep.txt").read_text(), "keep me\n")
        self.assert_no_derived_leftovers()

    def test_rebuild_with_dangerous_storage_config_rejected_before_destruction(self):
        (self.bundle / "config.yaml").write_text("storage:\n  directory: .\n")
        docs_before = sorted(
            p.relative_to(self.bundle).as_posix()
            for p in (self.bundle / "docs").rglob("*")
            if p.is_file()
        )
        result = run_cli("rebuild", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("bundle root", result.stderr)
        docs_after = sorted(
            p.relative_to(self.bundle).as_posix()
            for p in (self.bundle / "docs").rglob("*")
            if p.is_file()
        )
        self.assertEqual(docs_before, docs_after)
        self.assertTrue((self.bundle / "manifest.json").exists())
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )


def directory_fingerprint(path: Path) -> dict:
    """Content fingerprint of a directory tree (relative names + file bytes)."""

    fingerprint = {}
    for item in sorted(path.rglob("*")):
        relative = item.relative_to(path).as_posix()
        if item.is_dir():
            fingerprint[relative + "/"] = "dir"
        else:
            fingerprint[relative] = hashlib.sha256(item.read_bytes()).hexdigest()
    return fingerprint


class OwnershipValidationTests(unittest.TestCase):
    """Final follow-up: generated-state ownership validation.

    Path containment does not establish ownership: a storage directory
    accidentally pointed at unrelated files, or at another instance's
    database, must never be overwritten or deleted by maintenance.
    """

    def setUp(self):
        self.bundle = copy_alpha()
        build(self.bundle)
        self.store = open_store(self.bundle)
        self.before = snapshot(self.store)
        self.manifest_before = (self.bundle / "manifest.json").read_bytes()
        self.instance_id = load_manifest(self.bundle / "manifest.json")[
            "instance_id"
        ]

    def test_build_and_rebuild_ownership_lifecycle(self):
        marker = marker_path(load_config(self.bundle).storage_directory)
        self.assertEqual(
            json.loads(marker.read_text())["instance_id"], self.instance_id
        )
        report = status(self.bundle)
        self.assertEqual(report.ownership, "verified")
        self.assertEqual(report.instance_id, self.instance_id)

        rebuild(self.bundle)
        self.assertEqual(
            json.loads(marker.read_text())["instance_id"], self.instance_id
        )
        manifest = load_manifest(self.bundle / "manifest.json")
        self.assertEqual(manifest["instance_id"], self.instance_id)
        self.assertEqual(status(self.bundle).ownership, "verified")

    def test_unrelated_directory_as_storage_rejected(self):
        notes = self.bundle / "admin_notes"
        notes.mkdir()
        (notes / "keep.txt").write_text("important administrator notes\n")
        (notes / "sub").mkdir()
        (notes / "sub" / "data.csv").write_text("1,2,3\n")
        before = directory_fingerprint(notes)
        (self.bundle / "config.yaml").write_text(
            "storage:\n  directory: ./admin_notes\n"
        )

        for command, expected in (
            ("sync", "not verified as this instance"),
            ("rebuild", "not verified as this instance"),
            ("adopt", "not adopting"),
        ):
            with self.subTest(command=command):
                result = run_cli(command, "--bundle", str(self.bundle))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
        result = run_cli("build", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 1)
        self.assertIn("already initialized", result.stderr)

        self.assertEqual(directory_fingerprint(notes), before)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )
        self.assertEqual(
            snapshot(VectorStore(self.bundle / "chroma_data")), self.before
        )
        self.assertEqual(status(self.bundle).ownership, "not_a_database")

    def test_foreign_instance_storage_rejected(self):
        other = Path(tempfile.mkdtemp(prefix="rag03-other-")) / "other"
        shutil.copytree(FIXTURES / "bundle_beta", other)
        build(other)
        other_id = load_manifest(other / "manifest.json")["instance_id"]
        self.assertNotEqual(other_id, self.instance_id)

        foreign = self.bundle / "foreign_db"
        shutil.copytree(load_config(other).storage_directory, foreign)
        foreign_before = directory_fingerprint(foreign)
        (self.bundle / "config.yaml").write_text(
            "storage:\n  directory: ./foreign_db\n"
        )

        for command, expected in (
            ("sync", "different RAG instance"),
            ("rebuild", "different RAG instance"),
            ("adopt", "another RAG instance"),
        ):
            with self.subTest(command=command):
                result = run_cli(command, "--bundle", str(self.bundle))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
        self.assertEqual(directory_fingerprint(foreign), foreign_before)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )
        rebuild(other)

    def test_unrecognized_derived_directories_rejected(self):
        config = load_config(self.bundle)
        storage = config.storage_directory
        cases = {
            "staging": storage.with_name(storage.name + ".rebuild-tmp"),
            "old": storage.with_name(storage.name + ".rebuild-old"),
            "failed": storage.with_name(storage.name + ".rebuild-failed"),
        }
        for label, path in cases.items():
            with self.subTest(directory=label):
                path.mkdir()
                (path / "unrelated.txt").write_text("not RAG state\n")
                before = directory_fingerprint(path)
                with self.assertRaises(StateError) as ctx:
                    rebuild(self.bundle)
                self.assertIn("not verified as this instance", str(ctx.exception))
                self.assertEqual(directory_fingerprint(path), before)
                shutil.rmtree(path)

        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )
        self.assertEqual(snapshot(open_store(self.bundle)), self.before)

    def test_legacy_state_adoption(self):
        storage = load_config(self.bundle).storage_directory
        marker_path(storage).unlink()
        manifest = load_manifest(self.bundle / "manifest.json")
        del manifest["instance_id"]
        (self.bundle / "manifest.json").write_text(json.dumps(manifest, indent=2))

        report = status(self.bundle)
        self.assertEqual(report.ownership, "legacy")
        legacy_manifest_bytes = (self.bundle / "manifest.json").read_bytes()
        for command in ("sync", "rebuild"):
            with self.subTest(command=command):
                with self.assertRaises(StateError) as ctx:
                    (sync if command == "sync" else rebuild)(self.bundle)
                self.assertIn("adopt", str(ctx.exception))
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), legacy_manifest_bytes
        )

        adopt_report = adopt(self.bundle)
        self.assertFalse(adopt_report.already_owned)
        self.assertEqual(adopt_report.chunks, len(self.before["ids"]))
        adopted_id = json.loads(marker_path(storage).read_text())["instance_id"]
        self.assertEqual(adopt_report.instance_id, adopted_id)
        self.assertEqual(
            load_manifest(self.bundle / "manifest.json")["instance_id"], adopted_id
        )
        self.assertEqual(snapshot(open_store(self.bundle)), self.before)
        self.assertEqual(status(self.bundle).ownership, "verified")

        sync(self.bundle)
        rebuild(self.bundle)
        self.assertEqual(status(self.bundle).ownership, "verified")

    def test_adopt_refusals_and_idempotence(self):
        fresh = Path(tempfile.mkdtemp(prefix="rag03-fresh-")) / "b"
        shutil.copytree(FIXTURES / "bundle_beta", fresh)
        with self.assertRaises(Exception):
            adopt(fresh)
        self.assertFalse((fresh / "chroma_data").exists())

        # legacy storage whose manifest does not match: adoption must refuse
        storage = load_config(self.bundle).storage_directory
        marker_path(storage).unlink()
        legacy = load_manifest(self.bundle / "manifest.json")
        del legacy["instance_id"]
        legacy["documents"]["getting_started.txt"]["chunk_ids"].append("ghost::0")
        (self.bundle / "manifest.json").write_text(json.dumps(legacy, indent=2))
        with self.assertRaises(StateError) as ctx:
            adopt(self.bundle)
        self.assertIn("does not match the manifest", str(ctx.exception))
        self.assertFalse(marker_path(storage).exists())

        # restore consistent legacy state, adopt, then adopt again
        (self.bundle / "manifest.json").write_bytes(self.manifest_before)
        result = adopt(self.bundle)
        self.assertFalse(result.already_owned)
        result = adopt(self.bundle)
        self.assertTrue(result.already_owned)
        self.assertEqual(result.instance_id, result.instance_id or self.instance_id)

    def test_ownership_preserved_through_failed_rebuild_and_recovery(self):
        paths = self.derived_paths()
        with self._patch_os("replace", paths["staging_manifest"].name, "manifest.json"):
            with self.assertRaises(IngestError):
                rebuild(self.bundle)

        storage = load_config(self.bundle).storage_directory
        self.assertEqual(
            json.loads(marker_path(storage).read_text())["instance_id"],
            self.instance_id,
        )
        self.assertEqual(
            load_manifest(self.bundle / "manifest.json")["instance_id"],
            self.instance_id,
        )
        self.assertEqual(snapshot(open_store(self.bundle)), self.before)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), self.manifest_before
        )

        rebuild(self.bundle)
        self.assertEqual(
            json.loads(marker_path(storage).read_text())["instance_id"],
            self.instance_id,
        )
        self.assertEqual(
            load_manifest(self.bundle / "manifest.json")["instance_id"],
            self.instance_id,
        )

    def derived_paths(self):
        config = load_config(self.bundle)
        storage = config.storage_directory
        return {
            "storage": storage,
            "staging": storage.with_name(storage.name + ".rebuild-tmp"),
            "staging_manifest": config.manifest_path.with_name(
                config.manifest_path.name + ".rebuild-tmp"
            ),
        }

    def _patch_os(self, func_name: str, src_suffix: str, dst_suffix: str):
        real = getattr(os, func_name)

        def selective(src, dst):
            if str(src).endswith(src_suffix) and str(dst).endswith(dst_suffix):
                raise OSError(f"injected {func_name} failure: {src} -> {dst}")
            return real(src, dst)

        return mock.patch(f"os.{func_name}", selective)


if __name__ == "__main__":
    unittest.main()
