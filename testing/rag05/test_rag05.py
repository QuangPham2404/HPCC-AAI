"""RAG-05 acceptance tests: remote MCP exposure.

Covers R05-AC1..R05-AC6 (the local half; the PRACE run uses prace-job.sh and
the login-pod smoke procedure documented in README.md). Run with the
implementation virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/rag05 -t . -v

The live-protocol tests start real `haai-rag serve` subprocesses and talk to
them with the official MCP SDK client over Streamable HTTP (never in-process
imports of the server). They need a handful of free loopback ports and the
locally cached MiniLM embedding model (warmed by any prior build).
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import anyio

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from haai_rag.config import load_config
from haai_rag.errors import ConfigError, HaaiRagError, MaintenanceLockError, StateError
from haai_rag.ingest import build
from haai_rag.locks import (
    lock_path,
    maintenance_lock,
    read_lock,
    serving_lock,
    SERVING_KIND,
    MAINTENANCE_KIND,
)
from haai_rag.maintenance import sync, rebuild, adopt, status
from haai_rag.manifest import load_manifest
from haai_rag.retrieve import Retriever
from haai_rag.serve import validate_serving_state
from haai_rag.store import VectorStore

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PYTHON = sys.executable
HOST = "127.0.0.1"


def copy_fixture(name: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix=f"rag05-{name}-")) / name
    shutil.copytree(FIXTURES / name, target)
    return target


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def run_cli(*args: str, timeout: float = 300.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PYTHON, "-m", "haai_rag", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


class ServerProcess:
    """A real `haai-rag serve` subprocess plus readiness handling.

    Output goes to a log file, never an undrained pipe: on PRACE the server's
    stderr (uvicorn request logs plus onnxruntime affinity warnings) can
    exceed the 64 KiB pipe buffer, which blocks the server on its next log
    write and wedges it mid-request — observed as a client hang in job 3128.
    """

    def __init__(self, bundle: Path, port: int, *extra: str):
        self.bundle = bundle
        self.port = port
        self.log_path = bundle.parent / f"serve-{bundle.name}-{port}.log"
        self._log_handle = open(self.log_path, "w", encoding="utf-8")
        self.output = ""
        self.proc = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(bundle),
             "--port", str(port), *extra],
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def url(self, endpoint: str = "/mcp") -> str:
        return f"http://{HOST}:{self.port}{endpoint}"

    def _read_log(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def wait_ready(self, timeout: float = 180.0) -> "ServerProcess":
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                self.output = self._read_log()
                raise AssertionError(
                    f"server exited early with {self.proc.returncode}:\n{self.output}"
                )
            try:
                with socket.create_connection((HOST, self.port), timeout=0.5):
                    return self
            except OSError:
                time.sleep(0.3)
        raise AssertionError(f"server on port {self.port} did not become ready")

    def stop(self, sig: int = signal.SIGTERM, timeout: float = 30.0) -> subprocess.Popen:
        if self.proc.poll() is not None:
            return self.proc
        self.proc.send_signal(sig)
        try:
            self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            self.output = self._read_log()
            raise AssertionError(f"server did not stop on signal {sig}:\n{self.output}")
        self.output = self._read_log()
        self._log_handle.close()
        return self.proc

    def assert_stopped_cleanly(self) -> None:
        self.stop()
        assert self.proc.returncode == 0, f"exit {self.proc.returncode}:\n{self.output}"
        assert "service stopped" in self.output, self.output
        assert not lock_path(self.bundle).exists(), "serving lock not released"


async def _with_session(url: str, fn) -> object:
    # A generous overall timeout: a wedged server must fail the test
    # instead of hanging the whole suite (observed on PRACE before the
    # server-output-to-pipe fix).
    with anyio.fail_after(300):
        async with streamablehttp_client(url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)


def mcp_call(url: str, fn) -> object:
    """Run one client interaction (initialize + fn) against a live server."""
    return anyio.run(_with_session, url, fn)


def lock_payload(kind: str = SERVING_KIND, host: str | None = None,
                 pid: int = 9999999, process_start: int = 1,
                 pid_ns: int | None = None, boot_id: str | None = None,
                 include_identity: bool = True) -> dict:
    from haai_rag.locks import current_boot_id, current_pid_ns

    payload = {
        "kind": kind,
        "host": host if host is not None else socket.gethostname(),
        "pid": pid,
        "process_start": process_start,
        "started": "2026-12-18T00:00:00+00:00",
        "command": "serve" if kind == SERVING_KIND else "sync",
    }
    if include_identity:
        payload["pid_ns"] = pid_ns if pid_ns is not None else current_pid_ns()
        payload["boot_id"] = boot_id if boot_id is not None else current_boot_id()
    return payload


def age_lock_file(path: Path, seconds: float) -> None:
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))


class ServiceConfigTests(unittest.TestCase):
    """R05-AC2: unified administrator-owned service configuration."""

    def test_document_only_bundle_uses_safe_defaults(self):
        bundle = Path(tempfile.mkdtemp(prefix="rag05-plain-")) / "plain"
        shutil.copytree(FIXTURES / "cluster_alpha", bundle)
        (bundle / "config.yaml").unlink()
        config = load_config(bundle)
        self.assertEqual(config.service_host, "127.0.0.1")
        self.assertEqual(config.service_port, 8000)
        self.assertEqual(config.service_endpoint, "/mcp")
        self.assertEqual(config.top_k, 5)

    def test_explicit_service_settings(self):
        bundle = copy_fixture("cluster_alpha")
        config = load_config(bundle)
        self.assertEqual(config.service_host, "127.0.0.1")
        self.assertEqual(config.service_port, 8021)
        self.assertEqual(config.service_endpoint, "/mcp")
        self.assertEqual(config.name, "alpha")
        self.assertEqual(config.top_k, 3)

    def test_invalid_service_settings_rejected(self):
        bundle = copy_fixture("cluster_alpha")
        base = "name: alpha\nretrieval:\n  top_k: 3\n"
        cases = [
            ("service:\n  port: 0\n", "port 0"),
            ("service:\n  port: 70000\n", "port 70000"),
            ("service:\n  port: eight-thousand\n", "port string"),
            ("service:\n  host: ''\n", "empty host"),
            ("service:\n  endpoint: mcp\n", "relative endpoint"),
            ("service:\n  endpoint: '/a b'\n", "whitespace endpoint"),
            ("service:\n  unknown_key: 1\n", "unknown key"),
        ]
        for service_yaml, label in cases:
            with self.subTest(label):
                (bundle / "config.yaml").write_text(base + service_yaml)
                with self.assertRaises(ConfigError):
                    load_config(bundle)
        # A valid service section still parses on the same bundle.
        (bundle / "config.yaml").write_text(base + "service:\n  port: 8021\n")
        self.assertEqual(load_config(bundle).service_port, 8021)

    def test_service_and_retrieval_changes_do_not_require_reindexing(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        before = (bundle / "manifest.json").read_bytes()
        manifest_before = load_manifest(bundle / "manifest.json")

        config_text = (bundle / "config.yaml").read_text()
        (bundle / "config.yaml").write_text(
            config_text.replace("port: 8021", "port: 8031").replace("top_k: 3", "top_k: 2")
        )
        report = status(bundle)
        self.assertEqual(report.compatibility, "ok")
        report_sync = sync(bundle)
        self.assertEqual(
            (report_sync.added, report_sync.modified, report_sync.deleted),
            ([], [], []),
        )
        self.assertEqual((bundle / "manifest.json").read_bytes(), before)
        self.assertEqual(
            load_manifest(bundle / "manifest.json")["documents"],
            manifest_before["documents"],
        )


class LockCoordinationTests(unittest.TestCase):
    """R05-AC3: atomic mutual exclusion between serving and maintenance."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("cluster_alpha")
        build(cls.bundle)
        cls.other = copy_fixture("cluster_beta")
        build(cls.other)

    def test_serving_lock_blocks_all_mutating_commands(self):
        lock = lock_path(self.bundle)
        lock.write_text(json.dumps(lock_payload(kind=SERVING_KIND, host="otherhost")))
        try:
            for operation in (sync, rebuild, adopt):
                with self.subTest(operation.__name__):
                    with self.assertRaises(MaintenanceLockError):
                        operation(self.bundle)
            with self.assertRaises(MaintenanceLockError):
                build(self.bundle)
            # read-only status still works and reports the holder
            report = status(self.bundle)
            self.assertTrue(report.lock_held)
            self.assertEqual(report.lock_info.get("kind"), SERVING_KIND)
        finally:
            lock.unlink(missing_ok=True)

    def test_live_serving_lock_is_never_evicted_because_of_age(self):
        lock = lock_path(self.bundle)
        lock.write_text(
            json.dumps(lock_payload(kind=SERVING_KIND, host="otherhost", pid=4242))
        )
        age_lock_file(lock, 2 * 3600)
        try:
            self.assertIsNotNone(read_lock(self.bundle))
            with self.assertRaises(MaintenanceLockError) as ctx:
                sync(self.bundle)
            self.assertIn("live MCP service", str(ctx.exception))
            self.assertIn("check-lock", str(ctx.exception))
            self.assertTrue(lock.exists(), "aged serving lock must not be broken")
        finally:
            lock.unlink(missing_ok=True)

    def test_confirmed_dead_owner_is_never_automatically_removed(self):
        # RAG-LOCK-DESIGN.md: no liveness-based takeover. Same host and a
        # recorded PID that no longer exists still blocks maintenance until
        # an administrator recovers the lock explicitly.
        from haai_rag.lockdiag import STALE, diagnose_lock, perform_lock_release

        lock = lock_path(self.bundle)
        lock.write_text(json.dumps(lock_payload(kind=SERVING_KIND)))
        try:
            self.assertEqual(diagnose_lock(self.bundle).state, STALE)
            with self.assertRaises(MaintenanceLockError) as ctx:
                sync(self.bundle)
            self.assertIn("release-lock", str(ctx.exception))
            self.assertTrue(lock.exists(), "a stale lock must never be removed automatically")
        finally:
            result = perform_lock_release(
                self.bundle,
                expected_raw=lock.read_bytes(),
                authorized_state=STALE,
            )
            self.assertEqual(result.outcome, "released")
        self.assertFalse(lock.exists())

    def test_serving_lock_on_unprovable_holder_fails_closed(self):
        lock = lock_path(self.bundle)
        # Different host: liveness cannot be proven across hosts/PID namespaces.
        lock.write_text(
            json.dumps(lock_payload(kind=SERVING_KIND, host="compute-node-7"))
        )
        try:
            with self.assertRaises(MaintenanceLockError) as ctx:
                sync(self.bundle)
            self.assertIn("release-lock", str(ctx.exception))
            self.assertTrue(lock.exists())
        finally:
            lock.unlink(missing_ok=True)

    def test_maintenance_lock_blocks_serving(self):
        lock = lock_path(self.bundle)
        lock.write_text(json.dumps(lock_payload(kind=MAINTENANCE_KIND, host="otherhost")))
        try:
            with self.assertRaises(MaintenanceLockError):
                with serving_lock(self.bundle):
                    pass
        finally:
            lock.unlink(missing_ok=True)

    def test_aged_maintenance_lock_blocks_serving_until_recovered(self):
        from haai_rag.lockdiag import UNKNOWN, diagnose_lock, perform_lock_release

        lock = lock_path(self.bundle)
        lock.write_text(json.dumps(lock_payload(kind=MAINTENANCE_KIND, host="oldhost")))
        age_lock_file(lock, 2 * 3600)
        try:
            with self.assertRaises(MaintenanceLockError) as ctx:
                with serving_lock(self.bundle):
                    pass
            self.assertIn("maintenance is in progress", str(ctx.exception))
            self.assertTrue(lock.exists())
            self.assertEqual(diagnose_lock(self.bundle).state, UNKNOWN)
        finally:
            result = perform_lock_release(
                self.bundle,
                expected_raw=lock.read_bytes(),
                authorized_state=UNKNOWN,
            )
            self.assertEqual(result.outcome, "released")
        self.assertFalse(lock.exists())

    def test_concurrent_acquire_attempts_cannot_overlap(self):
        winners: list[int] = []
        refused: list[int] = []
        start = threading.Barrier(8)

        def attempt() -> None:
            start.wait()
            try:
                with serving_lock(self.bundle):
                    winners.append(threading.get_ident())
                    time.sleep(0.05)
            except MaintenanceLockError:
                refused.append(threading.get_ident())

        threads = [threading.Thread(target=attempt) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(winners), 1)
        self.assertEqual(len(refused), 7)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_separate_bundles_are_independent(self):
        with serving_lock(self.bundle):
            # The other instance can be served and maintained freely while
            # this one is serving.
            with serving_lock(self.other):
                pass
            sync(self.other)
            rebuild(self.other)
        # With the service stopped, this instance can be maintained again.
        sync(self.bundle)
        self.assertFalse(lock_path(self.bundle).exists())
        self.assertFalse(lock_path(self.other).exists())


class ReadinessValidationTests(unittest.TestCase):
    """R05-AC3: fail-closed readiness validation before serving."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")

    def test_uninitialized_bundle_fails_closed_without_side_effects(self):
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("build", str(ctx.exception))
        result = run_cli("serve", "--bundle", str(self.bundle), timeout=120)
        self.assertEqual(result.returncode, 1)
        self.assertIn("build", result.stderr)
        self.assertFalse((self.bundle / "chroma_data").exists())
        self.assertFalse((self.bundle / "manifest.json").exists())
        self.assertFalse(lock_path(self.bundle).exists())

    def test_ready_state_validates(self):
        build(self.bundle)
        readiness = validate_serving_state(load_config(self.bundle))
        self.assertEqual(readiness["ownership"], "verified")
        self.assertGreater(readiness["chunks"], 0)

    def test_foreign_owned_storage_fails_closed(self):
        build(self.bundle)
        marker = self.bundle / "chroma_data" / ".haai_ownership.json"
        marker_data = json.loads(marker.read_text())
        marker_data["instance_id"] = "foreign-instance-id"
        marker.write_text(json.dumps(marker_data))
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("different RAG", str(ctx.exception))

    def test_missing_ownership_marker_fails_closed(self):
        build(self.bundle)
        (self.bundle / "chroma_data" / ".haai_ownership.json").unlink()
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("adopt", str(ctx.exception))

    def test_inconsistent_index_fails_closed(self):
        build(self.bundle)
        manifest = load_manifest(self.bundle / "manifest.json")
        some_chunk = next(iter(manifest["documents"].values()))["chunk_ids"][0]
        VectorStore(load_config(self.bundle).storage_directory).delete_chunks([some_chunk])
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("rebuild", str(ctx.exception))

    def test_interrupted_rebuild_fails_closed(self):
        build(self.bundle)
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("rebuild", str(ctx.exception))

    def test_embedding_incompatible_state_fails_closed(self):
        build(self.bundle)
        manifest = load_manifest(self.bundle / "manifest.json")
        manifest["indexing"]["embedding"]["model"] = "controlled-fixture-other"
        (self.bundle / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("rebuild", str(ctx.exception))

    def test_chunking_incompatible_state_fails_closed(self):
        build(self.bundle)
        config_text = (self.bundle / "config.yaml").read_text()
        (self.bundle / "config.yaml").write_text(
            config_text.replace("retrieval:", "ingestion:\n  chunking:\n    size: 600\nretrieval:")
        )
        with self.assertRaises(StateError) as ctx:
            validate_serving_state(load_config(self.bundle))
        self.assertIn("sync", str(ctx.exception))

    def test_validation_never_mutates_state(self):
        build(self.bundle)
        manifest_before = (self.bundle / "manifest.json").read_bytes()
        validate_serving_state(load_config(self.bundle))
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), manifest_before)


class LiveMcpProtocolTests(unittest.TestCase):
    """R05-AC1: real server process + independent official MCP client."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("cluster_alpha")
        build(cls.bundle)
        cls.config_before = (cls.bundle / "config.yaml").read_bytes()
        cls.manifest_before = (cls.bundle / "manifest.json").read_bytes()
        cls.port = free_port()
        cls.server = ServerProcess(cls.bundle, cls.port).wait_ready()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        assert cls.config_before == (cls.bundle / "config.yaml").read_bytes(), (
            "query clients must not be able to change the service configuration"
        )
        assert cls.manifest_before == (cls.bundle / "manifest.json").read_bytes(), (
            "serving must not mutate the indexing manifest"
        )

    def test_initialize_and_tool_discovery(self):
        async def checks(session: ClientSession):
            init = await session.initialize()
            self.assertEqual(init.serverInfo.name, "haai-rag:alpha")
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            self.assertEqual(names, ["retrieve_docs"])
            schema = tools.tools[0].inputSchema
            self.assertEqual(sorted(schema.get("properties", {})), ["query"])
            self.assertEqual(schema.get("required"), ["query"])
            return names

        mcp_call(self.server.url(), checks)

    def test_retrieve_docs_matches_direct_retrieval(self):
        query = "how do I request GPU nodes"

        async def checks(session: ClientSession):
            return await session.call_tool("retrieve_docs", {"query": query})

        response = mcp_call(self.server.url(), checks)
        self.assertFalse(response.isError)
        payload = response.structuredContent or {}
        direct = Retriever(str(self.bundle)).search(query).to_dict()
        self.assertEqual(payload["query"], direct["query"])
        self.assertEqual(
            [
                (r["chunk_id"], r["text"], r["source"], r["page"], r["distance"])
                for r in payload["results"]
            ],
            [
                (r["chunk_id"], r["text"], r["source"], r["page"], r["distance"])
                for r in direct["results"]
            ],
        )
        first = payload["results"][0]
        for field in ("text", "source", "chunk_id", "distance", "page"):
            self.assertIn(field, first)

    def test_pdf_page_metadata_preserved(self):
        async def checks(session: ClientSession):
            return await session.call_tool(
                "retrieve_docs", {"query": "when is AlphaGrid taken offline for maintenance"}
            )

        response = mcp_call(self.server.url(), checks)
        payload = response.structuredContent or {}
        self.assertTrue(payload["results"])
        self.assertIn("maintenance.pdf", payload["results"][0]["source"])
        self.assertIsNotNone(payload["results"][0]["page"])

    def test_admin_boundaries_and_invalid_input(self):
        async def checks(session: ClientSession):
            results = {}
            results["empty"] = await session.call_tool("retrieve_docs", {"query": "   "})
            results["wrong_type"] = await session.call_tool("retrieve_docs", {"query": 12345})
            results["extra_arg"] = await session.call_tool(
                "retrieve_docs", {"query": "storage", "top_k": 1}
            )
            results["instance_switch"] = await session.call_tool(
                "retrieve_docs", {"query": "storage", "bundle": "/etc"}
            )
            try:
                results["admin_tool"] = await session.call_tool("rebuild_database", {})
            except Exception as exc:  # unknown tool is a protocol error
                results["admin_tool"] = exc
            try:
                results["admin_tool2"] = await session.call_tool("sync", {})
            except Exception as exc:
                results["admin_tool2"] = exc
            tools = await session.list_tools()
            results["tool_names"] = [t.name for t in tools.tools]
            return results

        results = mcp_call(self.server.url(), checks)
        self.assertTrue(results["empty"].isError)
        self.assertIn("query", results["empty"].content[0].text)
        self.assertTrue(results["wrong_type"].isError)
        self.assertTrue(results["extra_arg"].isError, "top_k override must be rejected")
        self.assertTrue(results["instance_switch"].isError, "bundle override must be rejected")
        self.assertTrue(isinstance(results["admin_tool"], Exception) or results["admin_tool"].isError)
        self.assertTrue(isinstance(results["admin_tool2"], Exception) or results["admin_tool2"].isError)
        self.assertEqual(results["tool_names"], ["retrieve_docs"])

    def test_serving_does_not_mutate_the_index(self):
        storage = load_config(self.bundle).storage_directory
        before = sorted(VectorStore(storage).fetch_all()["ids"])

        async def checks(session: ClientSession):
            for query in ("scheduling", "storage quota", "nonsense xyzzy", "   "):
                await session.call_tool("retrieve_docs", {"query": query} if query.strip() else {"query": "x"})
            return True

        mcp_call(self.server.url(), checks)
        after = sorted(VectorStore(storage).fetch_all()["ids"])
        self.assertEqual(before, after)
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), self.manifest_before)


class ServiceLifecycleTests(unittest.TestCase):
    """R05-AC3: safe lifecycle — stop/update/validate/restart and cleanup."""

    def test_graceful_stop_releases_lock_and_restart_persists_without_reindexing(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        manifest_before = (bundle / "manifest.json").read_bytes()
        port = free_port()

        first = ServerProcess(bundle, port).wait_ready()
        first.assert_stopped_cleanly()

        # Restarting serves the same persisted state without reindexing:
        # the manifest is byte-identical and results are unchanged.
        second = ServerProcess(bundle, port).wait_ready()

        async def query(session: ClientSession):
            return await session.call_tool("retrieve_docs", {"query": "storage quota"})

        response = mcp_call(second.url(), query)
        self.assertFalse(response.isError)
        second.assert_stopped_cleanly()
        self.assertEqual((bundle / "manifest.json").read_bytes(), manifest_before)

    def test_port_conflict_fails_clearly_and_releases_lock(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        blocker = socket.socket()
        blocker.bind((HOST, 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        try:
            result = run_cli("serve", "--bundle", str(bundle), "--port", str(port), timeout=180)
            self.assertEqual(result.returncode, 1)
            self.assertIn("could not bind", result.stderr)
            self.assertIn(str(port), result.stderr)
            self.assertFalse(lock_path(bundle).exists(), "startup failure must release the lock")
        finally:
            blocker.close()

    def test_live_service_blocks_maintenance_and_maintenance_blocks_service(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        port = free_port()

        server = ServerProcess(bundle, port).wait_ready()
        try:
            for command in ("sync", "rebuild", "adopt", "build"):
                result = run_cli(command, "--bundle", str(bundle), timeout=180)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("live MCP service", result.stderr)
        finally:
            server.assert_stopped_cleanly()

        # Fresh maintenance (other-host holder, unit-level) blocks serving.
        lock = lock_path(bundle)
        lock.write_text(json.dumps(lock_payload(kind=MAINTENANCE_KIND, host="otherhost")))
        try:
            result = run_cli("serve", "--bundle", str(bundle), timeout=180)
            self.assertEqual(result.returncode, 1)
            self.assertIn("maintenance is in progress", result.stderr)
        finally:
            lock.unlink(missing_ok=True)

    def test_stop_update_validate_restart_flow_changes_retrieval(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        port = free_port()

        async def top_result(session: ClientSession):
            response = await session.call_tool(
                "retrieve_docs", {"query": "how are published datasets archived"}
            )
            payload = response.structuredContent or {}
            return [r["source"] for r in payload["results"]]

        first = ServerProcess(bundle, port).wait_ready()
        before_sources = mcp_call(first.url(), top_result)
        self.assertNotIn("extra_policies.txt", before_sources)
        first.assert_stopped_cleanly()

        # Administrator update while stopped: new document + retrieval setting.
        (bundle / "docs" / "extra_policies.txt").write_text(
            "Published datasets on AlphaGrid are archived to the tape tier with "
            "the amigrate command after the data steward approves the release.\n"
        )
        config_text = (bundle / "config.yaml").read_text()
        (bundle / "config.yaml").write_text(config_text.replace("top_k: 3", "top_k: 2"))
        report = sync(bundle)
        self.assertEqual(report.added, ["extra_policies.txt"])

        # Validate, then restart: the service serves the changed retrieval.
        readiness = validate_serving_state(load_config(bundle))
        self.assertEqual(readiness["ownership"], "verified")
        second = ServerProcess(bundle, port).wait_ready()
        after_sources = mcp_call(second.url(), top_result)
        self.assertIn("extra_policies.txt", after_sources)

        async def count(session: ClientSession):
            response = await session.call_tool(
                "retrieve_docs", {"query": "storage and archives"}
            )
            payload = response.structuredContent or {}
            return len(payload["results"])

        self.assertLessEqual(mcp_call(second.url(), count), 2)
        second.assert_stopped_cleanly()

    def test_hard_crash_leaves_recoverable_lock(self):
        # RAG-LOCK-DESIGN.md: a hard crash leaves the lock in place; nothing
        # removes it automatically; an administrator recovers explicitly and
        # the service restarts.
        from haai_rag.lockdiag import STALE, diagnose_lock, perform_lock_release

        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        port = free_port()

        server = ServerProcess(bundle, port).wait_ready()
        server.proc.send_signal(signal.SIGKILL)
        server.proc.wait()
        # The lock survives a hard crash (fail closed)...
        self.assertTrue(lock_path(bundle).exists())
        # ...maintenance is refused while the leftover lock exists...
        with self.assertRaises(MaintenanceLockError):
            sync(bundle)
        # ...the diagnosis identifies it as stale (same host, dead PID)...
        self.assertEqual(diagnose_lock(bundle).state, STALE)
        # ...and explicit administrator recovery unblocks maintenance.
        result = perform_lock_release(
            bundle,
            expected_raw=lock_path(bundle).read_bytes(),
            authorized_state=STALE,
        )
        self.assertEqual(result.outcome, "released")
        report = sync(bundle)
        self.assertEqual((report.added, report.modified, report.deleted), ([], [], []))
        restarted = ServerProcess(bundle, port).wait_ready()
        restarted.assert_stopped_cleanly()

    def test_startup_output_reports_effective_endpoint(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        port = free_port()
        server = ServerProcess(bundle, port).wait_ready()
        server.stop()
        output = server.output or ""
        self.assertIn(f"endpoint  : http://{HOST}:{port}/mcp", output)
        self.assertIn("Streamable HTTP", output)
        self.assertIn("top_k=3", output)
        self.assertFalse(lock_path(bundle).exists())


class IndependentInstancesTests(unittest.TestCase):
    """R05-AC5: two live instances, same code, distinct everything else."""

    @classmethod
    def setUpClass(cls):
        cls.alpha = copy_fixture("cluster_alpha")
        cls.beta = copy_fixture("cluster_beta")
        build(cls.alpha)
        build(cls.beta)
        cls.alpha_port = free_port()
        cls.beta_port = free_port()
        cls.alpha_server = ServerProcess(cls.alpha, cls.alpha_port).wait_ready()
        cls.beta_server = ServerProcess(cls.beta, cls.beta_port).wait_ready()

    @classmethod
    def tearDownClass(cls):
        cls.alpha_server.stop()
        cls.beta_server.stop()

    @staticmethod
    def _query_tool(url: str, query: str):
        async def checks(session: ClientSession):
            response = await session.call_tool("retrieve_docs", {"query": query})
            payload = response.structuredContent or {}
            return {
                "sources": [r["source"] for r in payload.get("results", [])],
                "n": len(payload.get("results", [])),
            }

        return mcp_call(url, checks)

    def test_distinct_corpora_no_cross_instance_results(self):
        alpha_result = self._query_tool(
            self.alpha_server.url(), "maximum walltime for jobs"
        )
        self.assertTrue(alpha_result["sources"])
        for source in alpha_result["sources"]:
            self.assertTrue(source)
        beta_result = self._query_tool(
            self.beta_server.url("/knowledge"), "maximum walltime for jobs"
        )
        self.assertTrue(beta_result["sources"])
        # The same natural-language question is answered by each cluster's own
        # corpus (alpha: scheduling.txt, beta: workflows.txt) — never mixed.
        self.assertIn("scheduling.txt", alpha_result["sources"])
        self.assertIn("workflows.txt", beta_result["sources"])
        self.assertNotIn("scheduling.txt", beta_result["sources"])
        self.assertNotIn("workflows.txt", alpha_result["sources"])

    def test_admin_controlled_settings_differ_between_instances(self):
        # alpha: top_k=3, no threshold; beta: top_k=2 with threshold 0.85.
        self.assertLessEqual(
            self._query_tool(self.alpha_server.url(), "storage policies")["n"], 3
        )
        self.assertGreaterEqual(
            self._query_tool(self.alpha_server.url(), "storage policies")["n"], 1
        )
        beta_relevant = self._query_tool(
            self.beta_server.url("/knowledge"), "workflow step walltime"
        )
        self.assertLessEqual(beta_relevant["n"], 2)

        # Beta's distance threshold yields explicit empty results for
        # off-corpus queries instead of force-returning nearest chunks.
        empty = self._query_tool(
            self.beta_server.url("/knowledge"), "jazz improvisation chord progressions"
        )
        self.assertEqual(empty["n"], 0)

    def test_stop_and_maintain_one_instance_other_remains_queryable(self):
        self.alpha_server.assert_stopped_cleanly()

        # Maintain alpha (maintenance runs; beta keeps serving throughout).
        (self.alpha / "docs" / "new_rule.txt").write_text(
            "AlphaGrid introduced quiet hours: no loud node draining between "
            "06:00 and 08:00 to protect overnight simulations.\n"
        )
        report = sync(self.alpha)
        self.assertEqual(report.added, ["new_rule.txt"])
        during = self._query_tool(
            self.beta_server.url("/knowledge"), "two-factor authentication"
        )
        self.assertTrue(during["sources"])
        self.assertIn("access.rst", during["sources"])

        # Restart alpha with the same unchanged code: it serves the update.
        restarted = ServerProcess(self.alpha, self.alpha_port).wait_ready()
        try:
            updated = self._query_tool(
                restarted.url(), "quiet hours for overnight simulations"
            )
            self.assertIn("new_rule.txt", updated["sources"])
        finally:
            restarted.assert_stopped_cleanly()

        # Beta was never touched by alpha's maintenance.
        beta_after = self._query_tool(
            self.beta_server.url("/knowledge"), "two-factor authentication"
        )
        self.assertEqual(during["sources"], beta_after["sources"])

    def test_concurrent_same_bundle_serving_refused(self):
        second = ServerProcess(self.alpha, free_port())
        try:
            deadline = time.monotonic() + 120
            while second.proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.5)
            self.assertIsNotNone(second.proc.poll(), "second server did not exit")
            second.output = second._read_log()
            self.assertEqual(second.proc.returncode, 1)
            self.assertIn("another MCP service already serves", second.output)
        finally:
            if second.proc.poll() is None:
                second.proc.kill()
                second.proc.wait()
        # The original holder keeps serving; its lock was never broken.
        self.assertTrue(lock_path(self.alpha).exists())
        self.assertEqual(read_lock(self.alpha).get("pid"), self.alpha_server.proc.pid)
        alpha_result = self._query_tool(self.alpha_server.url(), "job scheduling")
        self.assertTrue(alpha_result["sources"])


if __name__ == "__main__":
    unittest.main()
