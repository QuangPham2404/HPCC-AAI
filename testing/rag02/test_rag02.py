"""RAG-02 acceptance tests: initial ingestion and storage.

Covers task criteria R02-AC1..R02-AC4 locally (R02-AC5 adds the PRACE run;
see run_tests.sh, prace-job.sh and evidence/). Run with the implementation
virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/rag02 -t . -v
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

TESTING_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = TESTING_DIR.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
BROKEN_PDF = FIXTURES / "broken_files" / "broken.pdf"
PYTHON = sys.executable

from haai_rag.config import load_config  # noqa: E402
from haai_rag.errors import ConfigError, IngestError  # noqa: E402
from haai_rag.ingest import build  # noqa: E402
from haai_rag.manifest import load_manifest  # noqa: E402
from haai_rag.store import COLLECTION_NAME, VectorStore  # noqa: E402


def copy_fixture(name: str, target: Path | None = None) -> Path:
    source = FIXTURES / name
    target = target or Path(tempfile.mkdtemp(prefix=f"rag02-{name}-"))
    shutil.copytree(source, target / name)
    return target / name


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PYTHON, "-m", "haai_rag", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
    )


def open_store(bundle: Path) -> VectorStore:
    config = load_config(bundle)
    return VectorStore(config.storage_directory)


def chroma_collection(bundle: Path):
    import chromadb
    from chromadb.config import Settings

    client = chromadb.PersistentClient(
        path=str(bundle / "chroma_data"),
        settings=Settings(anonymized_telemetry=False),
    )
    return client.get_collection(COLLECTION_NAME)


class MixedFormatBuildTests(unittest.TestCase):
    """R02-AC1: mixed-format input, explicit skip behavior, isolated bundles."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("bundle_alpha")
        cls.report = build(cls.bundle)
        cls.store = open_store(cls.bundle)
        cls.fetched = cls.store.fetch_all()

    def test_all_formats_indexed_with_meaningful_content(self):
        by_source = {}
        for chunk_id, doc, meta in zip(
            self.fetched["ids"], self.fetched["documents"], self.fetched["metadatas"]
        ):
            by_source.setdefault(meta["source"], []).append((chunk_id, doc))
        expected_content = {
            "getting_started.txt": "cirrus-login.example.org",
            "job_submission.md": "sbatch",
            "nested/job_submission.md": "--array=1-100",
            "storage_guide.rst": "purged 30 days",
            "gpu_guide.pdf": "--gres=gpu:2",
            "onboarding.docx": "helpdesk@cirrus.example.org",
        }
        for source, needle in expected_content.items():
            self.assertIn(source, by_source, f"{source} was not indexed")
            joined = "\n".join(text for _, text in by_source[source])
            self.assertIn(
                needle,
                joined,
                f"expected parsed content {needle!r} missing from {source}",
            )
        self.assertEqual(len(by_source), 6)

    def test_pdf_page_metadata_preserved_and_correct(self):
        pdf_chunks = {
            meta["page"]: doc
            for meta, doc in zip(self.fetched["metadatas"], self.fetched["documents"])
            if meta["source"] == "gpu_guide.pdf"
        }
        self.assertEqual(set(pdf_chunks), {0, 1})
        self.assertIn("--gres=gpu:2", pdf_chunks[0])
        self.assertIn("sacct -o JobID,AllocTRES,Elapsed", pdf_chunks[1])
        for meta in self.fetched["metadatas"]:
            if meta["source"] != "gpu_guide.pdf":
                self.assertNotIn("page", meta, "page metadata fabricated for non-PDF")

    def test_unsupported_file_reported_not_indexed(self):
        self.assertIn("legacy_notes.dat", self.report.skipped_unsupported)
        sources = {meta["source"] for meta in self.fetched["metadatas"]}
        self.assertNotIn("legacy_notes.dat", sources)
        self.assertFalse(
            any("legacy_notes" in cid for cid in self.fetched["ids"])
        )

    def test_same_basename_different_directories_distinct_identity(self):
        ids = set(self.fetched["ids"])
        self.assertIn("job_submission.md::00000", ids)
        self.assertIn("nested/job_submission.md::00000", ids)

    def test_two_bundles_independent_state(self):
        beta = copy_fixture("bundle_beta")
        report_beta = build(beta)
        self.assertEqual(report_beta.documents_indexed, 2)
        alpha_ids = set(self.fetched["ids"])
        beta_ids = set(open_store(beta).fetch_all()["ids"])
        self.assertTrue(alpha_ids)
        self.assertTrue(beta_ids)
        self.assertFalse(alpha_ids & beta_ids)
        self.assertNotIn("quickstart.txt", {m["source"] for m in self.fetched["metadatas"]})
        beta_manifest = json.loads((beta / "manifest.json").read_text())
        alpha_manifest = json.loads((self.bundle / "manifest.json").read_text())
        self.assertEqual(set(beta_manifest["documents"]), {"quickstart.txt", "faq.md"})
        self.assertNotEqual(set(alpha_manifest["documents"]), set(beta_manifest["documents"]))
        self.assertTrue((beta / "chroma_data").is_dir())
        self.assertTrue((self.bundle / "chroma_data").is_dir())


class ConfigurationTests(unittest.TestCase):
    """R02-AC2: defaults, overrides, validation and path resolution."""

    def test_folder_only_bundle_uses_defaults(self):
        beta = copy_fixture("bundle_beta")
        config = load_config(beta)
        self.assertIsNone(config.config_path)
        self.assertEqual(config.documents_directory, beta / "docs")
        self.assertEqual(config.storage_directory, beta / "chroma_data")
        self.assertEqual(
            config.formats, ("txt", "md", "rst", "pdf", "docx")
        )
        self.assertEqual(config.chunk_size, 1000)
        self.assertEqual(config.chunk_overlap, 200)
        self.assertEqual(config.batch_size, 200)
        self.assertEqual(config.embedding_model, "default_minilm")
        self.assertEqual(config.storage_backend, "chromadb")
        self.assertEqual(config.retrieval_strategy, "semantic")
        self.assertEqual(config.top_k, 5)
        self.assertIsNone(config.distance_threshold)
        report = build(beta)
        self.assertEqual(report.documents_indexed, 2)

    def test_config_overrides_applied(self):
        bundle = copy_fixture("bundle_config")
        config = load_config(bundle)
        self.assertEqual(config.documents_directory, bundle / "sources")
        self.assertEqual(config.storage_directory, bundle / "vector_store")
        self.assertEqual(config.chunk_size, 300)
        self.assertEqual(config.chunk_overlap, 30)
        self.assertEqual(config.batch_size, 2)
        self.assertEqual(config.top_k, 3)
        report = build(bundle)
        self.assertTrue((bundle / "vector_store").is_dir())
        self.assertFalse((bundle / "chroma_data").exists())
        self.assertFalse((bundle / "docs").exists())
        fetched = open_store(bundle).fetch_all()
        for doc in fetched["documents"]:
            self.assertLessEqual(
                len(doc), 300, "chunk exceeds configured chunk size"
            )
        manifest = load_manifest(bundle / "manifest.json")
        self.assertEqual(manifest["indexing"]["chunking"]["size"], 300)
        self.assertEqual(manifest["indexing"]["chunking"]["overlap"], 30)
        self.assertEqual(manifest["indexing"]["batch_size"], 2)
        self.assertGreater(
            len(fetched["ids"]), 2, "small chunk size should produce several chunks"
        )

    def _write_config(self, text: str) -> Path:
        bundle = copy_fixture("bundle_beta")
        (bundle / "docs" / "keep.txt").write_text("placeholder content\n")
        (bundle / "config.yaml").write_text(text)
        return bundle

    def test_invalid_configs_rejected_before_writing_state(self):
        cases = {
            "size string": "ingestion:\n  chunking:\n    size: big\n",
            "size zero": "ingestion:\n  chunking:\n    size: 0\n",
            "negative overlap": "ingestion:\n  chunking:\n    overlap: -5\n",
            "overlap >= size": "ingestion:\n  chunking:\n    size: 100\n    overlap: 100\n",
            "bool as size": "ingestion:\n  chunking:\n    size: true\n",
            "batch zero": "ingestion:\n  batch_size: 0\n",
            "unsupported strategy": "ingestion:\n  chunking:\n    strategy: token\n",
            "unsupported embedding": "ingestion:\n  embedding:\n    model: minilm-v2\n",
            "unsupported backend": "storage:\n  backend: faiss\n",
            "unsupported format": "documents:\n  formats: [txt, htmlx]\n",
            "empty formats": "documents:\n  formats: []\n",
            "duplicate formats": "documents:\n  formats: [txt, txt]\n",
            "format not list": "documents:\n  formats: txt\n",
            "top_k zero": "retrieval:\n  top_k: 0\n",
            "top_k negative": "retrieval:\n  top_k: -3\n",
            "threshold zero": "retrieval:\n  distance_threshold: 0\n",
            "threshold negative": "retrieval:\n  distance_threshold: -1.5\n",
            "threshold string": "retrieval:\n  distance_threshold: auto\n",
            "unsupported retrieval strategy": "retrieval:\n  strategy: hybrid\n",
            "unknown top-level key": "retrival:\n  top_k: 3\n",
            "unknown nested key": "ingestion:\n  chunking:\n    sizes: 300\n",
            "name wrong type": "name: 123\n",
            "directory wrong type": "documents:\n  directory: 42\n",
            "non-mapping document": "- a\n- b\n",
            "bad yaml": "documents: [unclosed\n",
            "section not mapping": "documents: flat\n",
        }
        for label, text in cases.items():
            with self.subTest(label=label):
                bundle = self._write_config(text)
                with self.assertRaises(ConfigError, msg=label):
                    load_config(bundle)
                result = run_cli("build", "--bundle", str(bundle))
                self.assertEqual(result.returncode, 2, f"{label}: {result.stderr}")
                self.assertFalse(
                    (bundle / "manifest.json").exists(),
                    f"{label}: state written despite invalid config",
                )
                self.assertFalse(
                    (bundle / "chroma_data").exists(),
                    f"{label}: storage written despite invalid config",
                )

    def test_relative_paths_resolve_against_bundle_not_cwd(self):
        bundle = copy_fixture("bundle_beta")
        elsewhere = Path(tempfile.mkdtemp(prefix="rag02-cwd-"))
        result = run_cli("build", "--bundle", str(bundle), cwd=elsewhere)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((bundle / "chroma_data").is_dir())
        self.assertTrue((bundle / "manifest.json").is_file())
        self.assertFalse((elsewhere / "chroma_data").exists())
        result = run_cli("build", "--bundle", bundle.name, cwd=bundle.parent)
        self.assertEqual(result.returncode, 1, "second build must refuse existing state")
        self.assertIn("already", result.stderr)


class RealIngestionTests(unittest.TestCase):
    """R02-AC3: true baseline ingestion, persistent storage, fresh reopen."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("bundle_alpha")
        cls.report = build(cls.bundle)
        cls.store = open_store(cls.bundle)
        cls.fetched = cls.store.fetch_all()

    def test_real_miniLM_embeddings(self):
        embeddings = self.fetched["embeddings"]
        self.assertEqual(len(embeddings), self.report.chunks_created)
        for embedding in embeddings:
            self.assertEqual(len(embedding), 384)
            self.assertTrue(any(abs(v) > 1e-6 for v in embedding))
        self.assertEqual(self.store.count(), self.report.chunks_created)

    def test_chunk_metadata_complete(self):
        for meta in self.fetched["metadatas"]:
            self.assertIn("source", meta)
            self.assertIn("format", meta)
            self.assertIn(meta["format"], ("txt", "md", "rst", "pdf", "docx"))

    def test_configured_chunk_size_respected(self):
        bundle = copy_fixture("bundle_config")
        build(bundle)
        fetched = open_store(bundle).fetch_all()
        self.assertTrue(fetched["documents"])
        for doc in fetched["documents"]:
            self.assertLessEqual(len(doc), 300)

    def test_batched_inserts(self):
        with tempfile.TemporaryDirectory(prefix="rag02-batch-") as tmp:
            store = VectorStore(Path(tmp), create=True)
            ids = [f"doc::chunk_{i:03d}" for i in range(5)]
            documents = [f"chunk number {i}" for i in range(5)]
            metadatas = [{"source": "doc", "format": "txt"}] * 5
            added = store.add_chunks(
                ids, documents, metadatas, batch_size=2,
                embedding_function=None,
            )
            self.assertEqual(added, 5)
            self.assertEqual(store.count(), 5)

    def test_direct_chroma_query_known_content(self):
        collection = chroma_collection(self.bundle)
        result = collection.query(
            query_texts=["How do I request GPU resources for a batch job?"],
            n_results=3,
        )
        self.assertEqual(result["ids"][0][0], "gpu_guide.pdf::00000")
        self.assertLess(result["distances"][0][0], 1.5)

    def test_reopen_in_fresh_process_without_reingestion(self):
        manifest = load_manifest(self.bundle / "manifest.json")
        expected = sum(
            entry["num_chunks"] for entry in manifest["documents"].values()
        )
        script = (
            "import chromadb, json\n"
            "from chromadb.config import Settings\n"
            f"client = chromadb.PersistentClient(path={str(self.bundle / 'chroma_data')!r}, "
            "settings=Settings(anonymized_telemetry=False))\n"
            f"col = client.get_collection({COLLECTION_NAME!r})\n"
            "count = col.count()\n"
            "hit = col.query(query_texts=['scratch purge policy'], n_results=2)\n"
            "print(json.dumps({'count': count, 'top': hit['ids'][0][0]}))\n"
        )
        result = subprocess.run(
            [PYTHON, "-c", script], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["count"], expected)
        self.assertTrue(
            payload["top"].startswith("storage_guide.rst::"),
            f"unexpected top hit {payload['top']}",
        )


class ManifestConsistencyTests(unittest.TestCase):
    """R02-AC4: manifest consistency, repeated build, failing builds."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("bundle_alpha")
        build(cls.bundle)
        cls.manifest = load_manifest(cls.bundle / "manifest.json")
        cls.fetched = open_store(cls.bundle).fetch_all()

    def test_content_hashes_match_files(self):
        for relpath, entry in self.manifest["documents"].items():
            digest = hashlib.sha256(
                (self.bundle / "docs" / relpath).read_bytes()
            ).hexdigest()
            self.assertEqual(digest, entry["hash"], relpath)

    def test_manifest_and_index_chunk_ids_identical(self):
        manifest_ids = sorted(
            cid
            for entry in self.manifest["documents"].values()
            for cid in entry["chunk_ids"]
        )
        store_ids = sorted(self.fetched["ids"])
        self.assertEqual(manifest_ids, store_ids)
        self.assertEqual(len(store_ids), len(set(store_ids)), "duplicate chunk IDs")
        for relpath, entry in self.manifest["documents"].items():
            self.assertEqual(entry["num_chunks"], len(entry["chunk_ids"]), relpath)

    def test_effective_indexing_configuration_recorded(self):
        indexing = self.manifest["indexing"]
        self.assertEqual(indexing["chunking"], {
            "strategy": "recursive_character", "size": 1000, "overlap": 200,
        })
        self.assertEqual(indexing["embedding"], {"model": "default_minilm"})
        self.assertEqual(indexing["storage"], {"backend": "chromadb"})
        self.assertEqual(indexing["batch_size"], 200)
        self.assertEqual(indexing["formats"], ["txt", "md", "rst", "pdf", "docx"])
        self.assertIn("chromadb", indexing["tool"])

    def test_manifest_persists_across_process(self):
        raw = json.loads((self.bundle / "manifest.json").read_text())
        self.assertEqual(raw["manifest_version"], 1)
        self.assertEqual(raw["documents"].keys(), self.manifest["documents"].keys())

    def test_repeated_build_refuses_without_touching_state(self):
        before = (self.bundle / "manifest.json").read_bytes()
        with self.assertRaises(IngestError):
            build(self.bundle)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), before)

    def test_failing_document_leaves_no_state(self):
        bundle = copy_fixture("bundle_alpha")
        shutil.copy(BROKEN_PDF, bundle / "docs" / "broken.pdf")
        with self.assertRaises(IngestError) as ctx:
            build(bundle)
        self.assertIn("broken.pdf", str(ctx.exception))
        self.assertFalse((bundle / "manifest.json").exists())
        self.assertFalse((bundle / "chroma_data").exists())

    def test_midwrite_failure_cleans_up(self):
        import haai_rag.ingest as ingest_module

        bundle = copy_fixture("bundle_alpha")
        original = ingest_module.VectorStore.add_chunks

        def failing_add(self, ids, documents, metadatas, batch_size, **kwargs):
            raise RuntimeError("injected storage failure")

        ingest_module.VectorStore.add_chunks = failing_add
        try:
            with self.assertRaises(IngestError):
                build(bundle)
        finally:
            ingest_module.VectorStore.add_chunks = original
        self.assertFalse((bundle / "manifest.json").exists())
        self.assertFalse((bundle / "chroma_data").exists())

    def test_missing_documents_directory_clear_error(self):
        bundle = Path(tempfile.mkdtemp(prefix="rag02-nodocs-")) / "empty-bundle"
        bundle.mkdir()
        with self.assertRaises(IngestError) as ctx:
            build(bundle)
        self.assertIn("documents directory not found", str(ctx.exception))


class CliTests(unittest.TestCase):
    def test_version_and_usage(self):
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertIn("haai-rag", result.stdout)
        result = run_cli("build")
        self.assertEqual(result.returncode, 2)
        result = run_cli("build", "--bundle", "/nonexistent/bundle")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not found", result.stderr)

    def test_build_success_output_and_exit_code(self):
        bundle = copy_fixture("bundle_beta")
        result = run_cli("build", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("documents indexed : 2", result.stdout)
        self.assertIn("chunks created", result.stdout)
        self.assertTrue((bundle / "manifest.json").is_file())


class StoragePathSafetyTests(unittest.TestCase):
    """Follow-up: storage-path validation must reject layouts that could let
    maintenance operations destroy documents, the bundle or another
    instance's database — before any destructive operation runs."""

    def setUp(self):
        self.bundle = copy_fixture("bundle_beta")
        self.decoy = Path(tempfile.mkdtemp(prefix="rag02-decoy-"))
        (self.decoy / "other_instance.sqlite3").write_text("another instance's data\n")
        (self.decoy / "marker.txt").write_text("unrelated\n")

    def assert_decoy_untouched(self):
        self.assertEqual(
            (self.decoy / "other_instance.sqlite3").read_text(),
            "another instance's data\n",
        )
        self.assertEqual((self.decoy / "marker.txt").read_text(), "unrelated\n")

    def _rejected(self, config_text: str, label: str):
        with self.subTest(label=label):
            (self.bundle / "config.yaml").write_text(config_text)
            with self.assertRaises(ConfigError) as ctx:
                load_config(self.bundle)
            result = run_cli("build", "--bundle", str(self.bundle))
            self.assertEqual(result.returncode, 2, f"{label}: {result.stderr}")
            self.assertFalse((self.bundle / "manifest.json").exists())
            self.assertFalse((self.bundle / "chroma_data").exists())
            self.assertTrue((self.bundle / "docs" / "quickstart.txt").is_file())
            return str(ctx.exception)

    def test_storage_at_bundle_root_rejected(self):
        message = self._rejected("storage:\n  directory: .\n", "storage == bundle root")
        self.assertIn("bundle root", message)

    def test_storage_equal_to_documents_rejected(self):
        message = self._rejected(
            "storage:\n  directory: ./docs\n", "storage == documents"
        )
        self.assertIn("documents directory", message)

    def test_storage_containing_documents_rejected(self):
        self._rejected(
            "documents:\n  directory: ./data/docs\nstorage:\n  directory: ./data\n",
            "storage contains documents",
        )

    def test_storage_inside_documents_rejected(self):
        self._rejected(
            "storage:\n  directory: ./docs/generated\n", "storage inside documents"
        )

    def test_storage_path_colliding_with_manifest_rejected(self):
        self._rejected(
            "storage:\n  directory: ./manifest.json\n", "storage collides with manifest"
        )

    def test_documents_outside_bundle_rejected(self):
        message = self._rejected(
            f"documents:\n  directory: {self.decoy}\n",
            "documents outside bundle (absolute)",
        )
        self.assertIn("outside the bundle", message)

    def test_storage_outside_bundle_absolute_rejected(self):
        message = self._rejected(
            f"storage:\n  directory: {self.decoy}\n",
            "storage outside bundle (absolute)",
        )
        self.assertIn("outside the bundle", message)
        self.assert_decoy_untouched()

    def test_storage_escaping_via_dotdot_rejected(self):
        self._rejected(
            "storage:\n  directory: ../outside-db\n", "storage via .."
        )
        self.assertFalse((self.bundle.parent / "outside-db").exists())

    def test_storage_symlink_escape_rejected(self):
        os.symlink(self.decoy, self.bundle / "chroma_data")
        try:
            with self.assertRaises(ConfigError) as ctx:
                load_config(self.bundle)
            self.assertIn("outside the bundle", str(ctx.exception))
            result = run_cli("build", "--bundle", str(self.bundle))
            self.assertEqual(result.returncode, 2)
            self.assertFalse((self.bundle / "manifest.json").exists())
            self.assert_decoy_untouched()
        finally:
            (self.bundle / "chroma_data").unlink()

    def test_documents_symlink_escape_rejected(self):
        link = self.bundle / "docs_link"
        os.symlink(self.decoy, link)
        try:
            (self.bundle / "config.yaml").write_text(
                "documents:\n  directory: ./docs_link\n"
            )
            with self.assertRaises(ConfigError):
                load_config(self.bundle)
            self.assert_decoy_untouched()
        finally:
            link.unlink()

    def test_symlinked_storage_inside_bundle_still_valid(self):
        real = self.bundle / "generated"
        real.mkdir()
        os.symlink("generated", self.bundle / "chroma_link")
        try:
            (self.bundle / "config.yaml").write_text(
                "storage:\n  directory: ./chroma_link\n"
            )
            config = load_config(self.bundle)
            self.assertEqual(config.storage_directory, self.bundle / "chroma_link")
            report = build(self.bundle)
            self.assertEqual(report.documents_indexed, 2)
            self.assertTrue((real / "chroma.sqlite3").exists() or any(real.iterdir()))
        finally:
            (self.bundle / "chroma_link").unlink()


class OwnershipMarkerTests(unittest.TestCase):
    """Final follow-up: build establishes generated-state ownership."""

    def test_build_writes_marker_and_matching_manifest_id(self):
        bundle = copy_fixture("bundle_beta")
        build(bundle)
        marker = json.loads(
            (bundle / "chroma_data" / ".haai_ownership.json").read_text()
        )
        manifest = json.loads((bundle / "manifest.json").read_text())
        self.assertEqual(marker["marker_version"], 1)
        self.assertTrue(marker["instance_id"])
        self.assertEqual(marker["instance_id"], manifest["instance_id"])

        fetched = open_store(bundle).fetch_all()
        self.assertTrue(fetched["ids"])

    def test_empty_storage_directory_initialized_safely(self):
        bundle = copy_fixture("bundle_beta")
        (bundle / "chroma_data").mkdir()
        (bundle / "chroma_data" / ".keep").unlink(missing_ok=True)
        report = build(bundle)
        self.assertEqual(report.documents_indexed, 2)
        marker = bundle / "chroma_data" / ".haai_ownership.json"
        self.assertTrue(marker.is_file())
        self.assertEqual(open_store(bundle).count(), report.chunks_created)


if __name__ == "__main__":
    unittest.main()
