"""RAG-04 acceptance tests: semantic retrieval.

Covers R04-AC1..R04-AC4 and the local half of R04-AC5 (the PRACE run uses
prace-job.sh). Run with the implementation virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/rag04 -t . -v
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RAG02_FIXTURES = Path(__file__).resolve().parent.parent / "rag02" / "fixtures"
PYTHON = sys.executable

from haai_rag.config import load_config  # noqa: E402
from haai_rag.errors import ConfigError, InvalidQueryError, StateError  # noqa: E402
from haai_rag.ingest import build  # noqa: E402
from haai_rag.maintenance import sync  # noqa: E402
from haai_rag.manifest import load_manifest  # noqa: E402
from haai_rag.retrieve import Retriever, search  # noqa: E402
from haai_rag.store import VectorStore  # noqa: E402


def copy_fixture(name: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix=f"rag04-{name}-")) / name
    shutil.copytree(FIXTURES / name, target)
    return target


def snapshot(bundle: Path) -> dict:
    fetched = VectorStore(load_config(bundle).storage_directory).fetch_all()
    return {
        "ids": sorted(fetched["ids"]),
        "by_id": {
            cid: [fetched["documents"][i], fetched["metadatas"][i],
                  [float(v) for v in fetched["embeddings"][i]]]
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


class SemanticRelevanceTests(unittest.TestCase):
    """R04-AC1: real semantic retrieval with paraphrased queries."""

    @classmethod
    def setUpClass(cls):
        cls.gpu = copy_fixture("bundle_gpu")
        cls.storage = copy_fixture("bundle_storage")
        build(cls.gpu)
        build(cls.storage)

    def test_documented_query_set_finds_expected_sources(self):
        cases = [
            (self.gpu, "what is the maximum walltime for GPU jobs", "gpu_queues.md"),
            (self.gpu, "how do I request accelerators in a submission script", "gpu_scheduling.pdf"),
            (self.gpu, "which tool shows live GPU utilization", "gpu_monitoring.txt"),
            (self.storage, "how do I move large datasets to the cluster", "data_transfer.pdf"),
            (self.storage, "how is my home directory quota enforced", "quotas.md"),
            (self.storage, "are my files backed up", "backup_policy.txt"),
        ]
        for bundle, query, expected_source in cases:
            with self.subTest(query=query):
                response = search(str(bundle), query)
                self.assertTrue(response.results, f"no results for {query!r}")
                sources = [result.source for result in response.results]
                self.assertIn(
                    expected_source,
                    sources,
                    f"{expected_source!r} not in top results {sources} for {query!r}",
                )
                top = response.results[0]
                self.assertIsInstance(top.distance, float)
                self.assertGreaterEqual(top.distance, 0.0)

    def test_retrieval_uses_real_model_and_same_embedding_space(self):
        response = search(str(self.gpu), "GPU accounting")
        self.assertTrue(response.results)
        store = VectorStore(load_config(self.gpu).storage_directory)
        fetched = store.fetch_all()
        index = fetched["ids"].index(response.results[0].chunk_id)
        stored_text = fetched["documents"][index]
        self.assertEqual(response.results[0].text, stored_text)
        manifest = load_manifest(self.gpu / "manifest.json")
        self.assertEqual(
            manifest["indexing"]["embedding"]["model"], "default_minilm"
        )


class ConfigurationAndBoundaryTests(unittest.TestCase):
    """R04-AC2: admin configuration and the read-only query boundary."""

    @classmethod
    def setUpClass(cls):
        cls.gpu = copy_fixture("bundle_gpu")
        build(cls.gpu)
        cls.before = snapshot(cls.gpu)
        cls.manifest_before = (cls.gpu / "manifest.json").read_bytes()

    def test_default_top_k_and_override(self):
        config = load_config(self.gpu)
        self.assertEqual(config.top_k, 5)
        response = search(str(self.gpu), "GPU queues")
        self.assertLessEqual(len(response.results), 5)

        storage = copy_fixture("bundle_storage")
        build(storage)
        self.assertEqual(load_config(storage).top_k, 3)
        response = search(str(storage), "storage quotas")
        self.assertLessEqual(len(response.results), 3)

    def test_fewer_chunks_than_k(self):
        tiny = Path(tempfile.mkdtemp(prefix="rag04-tiny-")) / "tiny"
        (tiny / "docs").mkdir(parents=True)
        (tiny / "docs" / "only.txt").write_text("A single short document.\n")
        build(tiny)
        response = search(str(tiny), "anything at all")
        self.assertEqual(len(response.results), 1)

    def test_empty_index_returns_empty_results(self):
        empty = Path(tempfile.mkdtemp(prefix="rag04-empty-")) / "empty"
        (empty / "docs").mkdir(parents=True)
        build(empty)
        response = search(str(empty), "where are my results")
        self.assertEqual(response.results, [])

    def test_distance_threshold_semantics(self):
        unfiltered = copy_fixture("bundle_storage")
        build(unfiltered)

        thresholded = copy_fixture("bundle_storage")
        (thresholded / "config.yaml").write_text(
            "retrieval:\n  top_k: 3\n  distance_threshold: 0.4\n"
        )
        build(thresholded)

        query = "how do I move large datasets to the cluster"
        response = search(str(thresholded), query)
        self.assertTrue(
            all(result.distance <= 0.4 for result in response.results)
        )
        response_all = search(str(unfiltered), query)
        self.assertEqual(len(response_all.results), 3)
        self.assertLessEqual(len(response.results), len(response_all.results))

    def test_invalid_retrieval_settings_rejected(self):
        bundle = copy_fixture("bundle_gpu")
        (bundle / "config.yaml").write_text("retrieval:\n  top_k: 0\n")
        with self.assertRaises(ConfigError):
            Retriever(str(bundle))
        (bundle / "config.yaml").write_text("retrieval:\n  distance_threshold: -1\n")
        with self.assertRaises(ConfigError):
            Retriever(str(bundle))

    def test_query_side_overrides_are_not_possible(self):
        retriever = Retriever(str(self.gpu))
        import inspect

        parameters = list(inspect.signature(retriever.search).parameters)
        self.assertEqual(
            parameters, ["query"],
            "the public callable must accept the query only",
        )

    def test_invalid_and_empty_queries(self):
        for bad in ("", "   ", "\n\t", None, 42):
            with self.subTest(query=bad):
                with self.assertRaises(InvalidQueryError):
                    search(str(self.gpu), bad)

    def test_missing_state_is_explicit_and_never_auto_initialized(self):
        unbuilt = copy_fixture("bundle_storage")
        with self.assertRaises(StateError) as ctx:
            search(str(unbuilt), "anything")
        self.assertIn("build", str(ctx.exception))
        self.assertFalse((unbuilt / "manifest.json").exists())
        self.assertFalse((unbuilt / "chroma_data").exists())

        half = Path(tempfile.mkdtemp(prefix="rag04-half-")) / "half"
        shutil.copytree(FIXTURES / "bundle_gpu", half)
        build(half)
        shutil.rmtree(half / "chroma_data")
        with self.assertRaises(StateError):
            search(str(half), "gpu")
        self.assertFalse((half / "chroma_data").exists())

    def test_incompatible_state_is_explicit(self):
        bundle = copy_fixture("bundle_gpu")
        build(bundle)
        manifest = load_manifest(bundle / "manifest.json")
        manifest["indexing"]["embedding"]["model"] = "controlled-fixture-other"
        (bundle / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(StateError) as ctx:
            search(str(bundle), "gpu")
        self.assertIn("rebuild", str(ctx.exception))

    def test_search_performs_no_mutation(self):
        for query in ("GPU queues", "monitoring utilization", "nonexistent topic xyzzy"):
            search(str(self.gpu), query)
        run_cli("search", "--bundle", str(self.gpu), "gpu queues")
        self.assertEqual(snapshot(self.gpu), self.before)
        self.assertEqual((self.gpu / "manifest.json").read_bytes(), self.manifest_before)


class StructuredResultTests(unittest.TestCase):
    """R04-AC3: structured, traceable results."""

    @classmethod
    def setUpClass(cls):
        cls.gpu = copy_fixture("bundle_gpu")
        build(cls.gpu)

    def test_result_contract(self):
        response = search(str(self.gpu), "how do I request accelerators")
        self.assertTrue(response.results)
        for result in response.results:
            payload = result.to_dict()
            self.assertEqual(
                sorted(payload),
                ["chunk_id", "distance", "page", "source", "text"],
            )
            self.assertIsInstance(payload["text"], str)
            self.assertTrue(payload["text"])
            self.assertIsInstance(payload["source"], str)
            self.assertTrue(payload["source"])
            self.assertIsInstance(payload["chunk_id"], str)
            self.assertIsInstance(payload["distance"], float)
            self.assertTrue(payload["page"] is None or isinstance(payload["page"], int))

    def test_text_identical_to_stored_chunks(self):
        response = search(str(self.gpu), "gpu walltime policy")
        store = VectorStore(load_config(self.gpu).storage_directory)
        fetched = store.fetch_all()
        by_id = dict(zip(fetched["ids"], fetched["documents"]))
        for result in response.results:
            self.assertEqual(result.text, by_id[result.chunk_id])

    def test_page_metadata_preserved_and_not_fabricated(self):
        response = search(str(self.gpu), "request accelerators gres")
        pdf_results = [r for r in response.results if r.source == "gpu_scheduling.pdf"]
        self.assertTrue(pdf_results)
        self.assertEqual(pdf_results[0].page, 0)
        for result in response.results:
            if result.source != "gpu_scheduling.pdf":
                self.assertIsNone(result.page)

    def test_json_contract_via_cli(self):
        result = run_cli(
            "search", "--bundle", str(self.gpu),
            "how do I request accelerators", "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(sorted(payload), ["query", "results"])
        self.assertTrue(payload["results"])
        for item in payload["results"]:
            self.assertEqual(
                sorted(item), ["chunk_id", "distance", "page", "source", "text"]
            )


class IndependentInstanceTests(unittest.TestCase):
    """R04-AC4: independent instances, updated results, fresh-process reopen."""

    @classmethod
    def setUpClass(cls):
        cls.gpu = copy_fixture("bundle_gpu")
        cls.storage = copy_fixture("bundle_storage")
        build(cls.gpu)
        build(cls.storage)

    def test_no_cross_instance_results(self):
        gpu_docs = set(load_manifest(self.gpu / "manifest.json")["documents"])
        storage_docs = set(load_manifest(self.storage / "manifest.json")["documents"])
        self.assertFalse(gpu_docs & storage_docs)
        for query in ("quotas", "gpu queues", "backups", "monitoring", "transfers"):
            for result in search(str(self.gpu), query).results:
                self.assertIn(result.source, gpu_docs)
            for result in search(str(self.storage), query).results:
                self.assertIn(result.source, storage_docs)

    def test_different_admin_configurations(self):
        gpu_config = load_config(self.gpu)
        storage_config = load_config(self.storage)
        self.assertEqual(gpu_config.top_k, 5)
        self.assertEqual(storage_config.top_k, 3)
        self.assertGreaterEqual(
            len(search(str(self.gpu), "gpu").results),
            len(search(str(self.storage), "storage").results),
        )

    def test_sync_change_reflected_and_other_instance_untouched(self):
        storage_before = snapshot(self.storage)
        storage_manifest_before = (self.storage / "manifest.json").read_bytes()

        (self.gpu / "docs" / "sharing.md").write_text(
            "GPU sharing policy: fractional GPUs can be requested with "
            "--gres=gpu:1:quarter for lightweight inference workloads.\n"
        )
        sync(self.gpu)
        response = search(str(self.gpu), "fractional accelerator for inference")
        self.assertTrue(response.results)
        self.assertEqual(response.results[0].source, "sharing.md")

        deleted = "gpu_monitoring.txt"
        (self.gpu / "docs" / deleted).unlink()
        sync(self.gpu)
        response = search(str(self.gpu), "which tool shows live GPU utilization")
        sources = [result.source for result in response.results]
        self.assertNotIn(deleted, sources)

        self.assertEqual(snapshot(self.storage), storage_before)
        self.assertEqual(
            (self.storage / "manifest.json").read_bytes(), storage_manifest_before
        )

    def test_reopen_in_fresh_process(self):
        (self.gpu / "docs" / "reopen.md").write_text(
            "Fresh process probe: interconnect fabric uses InfiniBand HDR.\n"
        )
        sync(self.gpu)
        result = run_cli(
            "search", "--bundle", str(self.gpu),
            "what interconnect does the fabric use", "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["results"][0]["source"], "reopen.md")


class CombinedBackendTests(unittest.TestCase):
    """O5/O6: the complete backend demonstration in one flow."""

    def test_full_backend_flow(self):
        bundle = copy_fixture("bundle_storage")
        result = run_cli("build", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0)
        result = run_cli("search", "--bundle", str(bundle), "quota enforcement")
        self.assertEqual(result.returncode, 0)
        self.assertIn("quotas.md", result.stdout)

        (bundle / "docs" / "new_policy.txt").write_text(
            "New retention policy: scratch purge after 14 days.\n"
        )
        result = run_cli("sync", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0)
        result = run_cli(
            "search", "--bundle", str(bundle), "how long until scratch files are purged"
        )
        self.assertIn("new_policy.txt", result.stdout)

        result = run_cli("status", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0)
        self.assertIn("manifest and index agree", result.stdout)
        result = run_cli("rebuild", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0)
        result = run_cli(
            "search", "--bundle", str(bundle), "how long until scratch files are purged"
        )
        self.assertIn("new_policy.txt", result.stdout)


if __name__ == "__main__":
    unittest.main()
