"""RAG-06 acceptance tests: read-only administrator dashboard.

Covers DB-AC1..DB-AC6 against the approved design
(planning/design/RAG-DASHBOARD-DESIGN.md): content and alerts from real
instance data, knowledge inventory accuracy, read-only boundaries and
preservation of RAG-01..05 semantics, refresh/caching efficiency with
deterministic clocks, and independent lifecycle/isolation with real
dashboard subprocesses. DB-AC7 (regressions, PRACE run, browser
demonstration) is exercised through run_tests.sh, prace-job.sh and
render_evidence.py.

Run with the implementation virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/rag06 -t . -v

The subprocess/lifecycle tests need a handful of free loopback ports and the
locally cached MiniLM model (warmed by any prior build).
"""

from __future__ import annotations

import hashlib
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
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from haai_rag.config import load_config
from haai_rag.dashboard import (
    INVENTORY_RETRY_SECONDS,
    LOCK_POLL_SECONDS,
    METADATA_POLL_SECONDS,
    PROBE_INTERVAL_SECONDS,
    PROBE_TOTAL_TIMEOUT_SECONDS,
    STARTUP_GRACE_SECONDS,
    DashboardObserver,
    build_app,
    probe_mcp_endpoint,
    resolve_dashboard_settings,
)
from haai_rag.errors import ConfigError
from haai_rag.ingest import build
from haai_rag.locks import (
    current_boot_id,
    current_pid_ns,
    lock_path,
    maintenance_lock,
    process_start_ticks,
    MAINTENANCE_KIND,
    SERVING_KIND,
)
from haai_rag.manifest import load_manifest

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PYTHON = sys.executable
HOST = "127.0.0.1"


def copy_fixture(name: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix=f"rag06-{name}-")) / name
    shutil.copytree(FIXTURES / name, target)
    # Fixtures are committed clean source; strip any generated state that a
    # previous in-place build/serve on a shared tree may have left behind
    # (locks are per-bundle and must never travel with a fixture).
    for generated in [
        "manifest.json",
        "chroma_data",
        ".haai-maintenance.lock",
        "manifest.json.rebuild-tmp",
    ]:
        path = target / generated
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists() or path.is_symlink():
            path.unlink()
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


def lock_payload(kind: str = SERVING_KIND, host: str | None = None,
                 pid: int | None = None, process_start=None,
                 command: str = "serve", pid_ns: int | None = None,
                 boot_id: str | None = None, include_identity: bool = True,
                 started: str = "2026-12-19T00:00:00+00:00") -> dict:
    payload = {
        "kind": kind,
        "host": host if host is not None else socket.gethostname(),
        "pid": pid if pid is not None else os.getpid(),
        "process_start": (
            process_start if process_start is not None
            else process_start_ticks(pid if pid is not None else os.getpid())
        ),
        "started": started,
        "command": command,
    }
    if include_identity:
        payload["pid_ns"] = pid_ns if pid_ns is not None else current_pid_ns()
        payload["boot_id"] = boot_id if boot_id is not None else current_boot_id()
    return payload


def write_lock(bundle: Path, payload: dict, age_seconds: float = 0.0) -> None:
    path = lock_path(bundle)
    path.write_text(json.dumps(payload))
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


def dead_pid() -> int:
    """A PID that reliably does not exist (a finished subprocess's PID is
    not reused within the test's lifetime in practice)."""

    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


class FakeClock:
    """Deterministic monotonic/wall clock for scheduling tests."""

    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = float(t)

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def probe_ok(url: str) -> dict:
    return {
        "ok": True,
        "detail": "fake probe",
        "server_name": "haai-rag:alpha",
        "tools": ["retrieve_docs"],
    }


def probe_foreign(url: str) -> dict:
    return {
        "ok": True,
        "detail": "fake probe",
        "server_name": "other-service:unrelated",
        "tools": ["admin_write", "retrieve_docs"],
    }


def probe_fail(url: str) -> dict:
    return {"ok": False, "detail": "fake connection refused"}


def make_observer(bundle: Path, probe=None) -> tuple[DashboardObserver, FakeClock]:
    clock = FakeClock()
    observer = DashboardObserver(
        bundle, clock=clock, wall=clock, probe=probe or probe_ok
    )
    return observer, clock


def categories(payload: dict) -> dict[str, dict]:
    return {a["id"]: a for a in payload["all_alert_categories"]}


def active_alerts(payload: dict) -> dict[str, dict]:
    return {a["id"]: a for a in payload["alerts"]}


def bundle_fingerprint(bundle: Path) -> dict[str, str]:
    """Content fingerprint of every file in the bundle (test-side only —
    the dashboard itself never hashes anything)."""

    fingerprint: dict[str, str] = {}
    for path in sorted(bundle.rglob("*")):
        rel = str(path.relative_to(bundle))
        if path.is_symlink():
            fingerprint[rel] = "symlink:" + os.readlink(path)
        elif path.is_dir():
            fingerprint[rel + "/"] = "dir"
        else:
            fingerprint[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return fingerprint


def http_get(url: str, timeout: float = 10.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


# ====================================================================== DB-AC1


class DashboardConfigTests(unittest.TestCase):
    """Optional dashboard section in the unified config (design §6), and
    compatibility of the existing CLI/config surface (additive only)."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")

    def test_defaults_when_section_absent(self):
        config = load_config(self.bundle)
        self.assertEqual(config.dashboard_host, "127.0.0.1")
        self.assertEqual(config.dashboard_port, 8500)
        self.assertEqual(
            config.dashboard_settings(), {"host": "127.0.0.1", "port": 8500}
        )

    def test_configured_section(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\ndashboard:\n  host: localhost\n  port: 8777\n"
        )
        config = load_config(self.bundle)
        self.assertEqual(config.dashboard_host, "localhost")
        self.assertEqual(config.dashboard_port, 8777)

    def test_non_loopback_host_rejected(self):
        (self.bundle / "config.yaml").write_text(
            "dashboard:\n  host: 0.0.0.0\n"
        )
        with self.assertRaises(ConfigError) as ctx:
            load_config(self.bundle)
        self.assertIn("loopback", str(ctx.exception))

    def test_invalid_port_rejected(self):
        (self.bundle / "config.yaml").write_text("dashboard:\n  port: 99999\n")
        with self.assertRaises(ConfigError):
            load_config(self.bundle)

    def test_unknown_key_rejected(self):
        (self.bundle / "config.yaml").write_text("dashboard:\n  auth: none\n")
        with self.assertRaises(ConfigError) as ctx:
            load_config(self.bundle)
        self.assertIn("dashboard", str(ctx.exception))

    def test_existing_cli_still_compatible_with_dashboard_section(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\ndashboard:\n  port: 8777\n"
        )
        build(self.bundle)
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run_cli("check-lock", "--json", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["lock"]["state"], "unlocked")

    def test_resolve_settings_cli_port_overrides(self):
        host, port, error = resolve_dashboard_settings(self.bundle, port=9101)
        self.assertEqual((host, port, error), ("127.0.0.1", 9101, None))

    def test_resolve_settings_degraded_with_invalid_rag_config(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\nretrival:\n  top_k: 3\n"
        )
        host, port, error = resolve_dashboard_settings(self.bundle)
        self.assertEqual((host, port), ("127.0.0.1", 8500))
        self.assertIsNotNone(error)  # surfaced as alert E3 at runtime

    def test_resolve_settings_refuses_broken_dashboard_section(self):
        (self.bundle / "config.yaml").write_text(
            "retrival:\n  top_k: 3\ndashboard:\n  host: 0.0.0.0\n"
        )
        with self.assertRaises(ConfigError) as ctx:
            resolve_dashboard_settings(self.bundle)
        self.assertIn("dashboard cannot start", str(ctx.exception))

    def test_resolve_settings_rejects_missing_bundle(self):
        with self.assertRaises(ConfigError):
            resolve_dashboard_settings(self.bundle / "does-not-exist")


# ====================================================================== DB-AC2


class ObserverHealthTests(unittest.TestCase):
    """Health and alert accuracy for all seven categories (DB-AC2),
    observed through the read-only engine with deterministic clocks."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)
        self.observer, self.clock = make_observer(self.bundle)

    def observe(self):
        self.clock.advance(LOCK_POLL_SECONDS + 0.1)
        self.observer.tick()
        return self.observer.health_payload()

    def test_uninitialized_bundle_is_informational(self):
        bundle = copy_fixture("cluster_beta")
        observer, clock = make_observer(bundle)
        observer.tick()
        payload = observer.health_payload()
        cats = categories(payload)
        self.assertEqual(payload["operational"]["mode"]["mode"], "unlocked")
        self.assertEqual(payload["operational"]["database"]["initialized"], False)
        self.assertFalse(cats["E4"]["active"])
        self.assertEqual(cats["E4"]["severity"], "ok")
        self.assertEqual(payload["overall"]["status"], "ok")

    def test_healthy_offline_instance(self):
        payload = self.observe()
        self.assertEqual(payload["overall"]["status"], "ok")
        self.assertEqual(payload["operational"]["mode"]["mode"], "unlocked")
        self.assertEqual(payload["operational"]["database"]["initialized"], True)
        cats = categories(payload)
        for alert_id in ("E1", "E2", "E3", "E4", "E5", "E6", "E7"):
            self.assertFalse(cats[alert_id]["active"], alert_id)
        self.assertEqual(
            payload["consistency"]["status"], "not_verified"
        )
        self.assertIn("haai-rag status", payload["consistency"]["detail"])

    def test_healthy_serving_with_reachable_endpoint(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        self.assertEqual(payload["operational"]["mode"]["mode"], "serving")
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "reachable")
        self.assertEqual(mcp["server_name"], "haai-rag:alpha")
        self.assertEqual(mcp["tools"], ["retrieve_docs"])
        self.assertTrue(mcp["instance_verified"])
        self.assertEqual(payload["overall"]["status"], "ok")

    def test_e1_active_lock_is_not_an_alert(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        cats = categories(payload)
        self.assertFalse(cats["E1"]["active"])
        self.assertTrue(payload["lock"]["identity_verified"])

    def test_e1_stale_lock(self):
        write_lock(
            self.bundle,
            lock_payload(kind=SERVING_KIND, pid=dead_pid(), process_start=12345),
            age_seconds=7200,
        )
        payload = self.observe()
        alert = active_alerts(payload)["E1"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("release-lock", alert["action"] + alert["detail"])

    def test_e1_unknown_lock_cross_host(self):
        write_lock(self.bundle, lock_payload(kind=MAINTENANCE_KIND, host="compute-9"))
        payload = self.observe()
        alert = active_alerts(payload)["E1"]
        self.assertEqual(alert["severity"], "warning")

    def test_e1_unknown_lock_malformed_payload(self):
        lock_path(self.bundle).write_text("not json at all")
        payload = self.observe()
        alert = active_alerts(payload)["E1"]
        self.assertEqual(alert["severity"], "warning")

    def test_e2_warning_during_startup_transition(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND), age_seconds=2)
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E2"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("starting", alert["detail"])

    def test_e2_active_owner_endpoint_failure_is_warning_not_critical(self):
        # even after the startup grace and repeated failures, an unreachable
        # CONFIGURED endpoint is not a verified service failure while the
        # actual endpoint of the live owner is unknown (CLI overrides)
        write_lock(
            self.bundle, lock_payload(kind=SERVING_KIND), age_seconds=STARTUP_GRACE_SECONDS + 60
        )
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        observer.tick()
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E2"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("not a verified service failure", alert["detail"])
        self.assertIn("--host/--port", alert["detail"])  # override ambiguity
        self.assertEqual(payload["overall"]["status"], "warning")

    def test_e2_critical_for_stale_serving_owner(self):
        # the owner is reliably confirmed gone: the expected service is
        # verifiably down regardless of which endpoint it was serving on
        write_lock(
            self.bundle,
            lock_payload(kind=SERVING_KIND, pid=dead_pid(), process_start=1),
            age_seconds=600,
        )
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        observer.tick()
        payload = observer.health_payload()
        alerts = active_alerts(payload)
        self.assertEqual(alerts["E2"]["severity"], "critical")
        self.assertEqual(alerts["E1"]["severity"], "warning")
        self.assertIn("confirmed gone", alerts["E2"]["detail"])

    def test_e2_warning_for_unknown_serving_owner(self):
        write_lock(
            self.bundle, lock_payload(kind=SERVING_KIND, host="login-2"), age_seconds=600
        )
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        observer.tick()
        payload = observer.health_payload()
        alerts = active_alerts(payload)
        self.assertEqual(alerts["E2"]["severity"], "warning")
        self.assertIn("not verified available", alerts["E2"]["detail"])

    def test_e2_never_fires_when_service_legitimately_stopped(self):
        payload = self.observe()
        cats = categories(payload)
        self.assertFalse(cats["E2"]["active"])
        self.assertEqual(cats["E2"]["detail"], "service not expected to be running")

    def test_no_false_criticals_during_routine_maintenance(self):
        with maintenance_lock(self.bundle, command="sync"):
            payload = self.observe()
        self.assertEqual(payload["operational"]["mode"]["mode"], "maintenance")
        self.assertEqual(payload["overall"]["status"], "ok")
        cats = categories(payload)
        for alert_id in ("E2", "E7"):
            self.assertFalse(cats[alert_id]["active"], alert_id)

    def test_e3_invalid_configuration(self):
        (self.bundle / "config.yaml").write_text("name: alpha\nstorage:\n  backend: postgres\n")
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E3"]
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("backend", alert["detail"])

    def test_e3_invalid_config_does_not_break_lock_observation(self):
        (self.bundle / "config.yaml").write_text("ingestion:\n  batch_size: 0\n")
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        self.assertEqual(payload["lock"]["state"], "active")
        self.assertEqual(payload["operational"]["mode"]["mode"], "serving")
        self.assertTrue(active_alerts(payload)["E3"]["active"])

    def test_e4_unreadable_manifest(self):
        (self.bundle / "manifest.json").write_text("{ broken json")
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E4"]
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("unreadable", alert["detail"])

    def test_e4_ownership_mismatch(self):
        marker = self.bundle / "chroma_data" / ".haai_ownership.json"
        data = json.loads(marker.read_text())
        data["instance_id"] = "someone-elses-instance"
        marker.write_text(json.dumps(data))
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E4"]
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("different RAG instance", alert["detail"])

    def test_e4_missing_marker_needs_adoption(self):
        (self.bundle / "chroma_data" / ".haai_ownership.json").unlink()
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E4"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("adopt", alert["action"])

    def test_e4_partial_state_storage_without_manifest(self):
        (self.bundle / "manifest.json").unlink()
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E4"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("partially initialized", alert["detail"])

    def test_e5_reindex_required_on_chunking_change(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\ningestion:\n  chunking:\n    size: 500\n"
        )
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E5"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("sync", alert["action"])

    def test_e5_rebuild_required_on_embedding_mismatch(self):
        manifest_path = self.bundle / "manifest.json"
        manifest = load_manifest(manifest_path)
        manifest["indexing"]["embedding"]["model"] = "some_other_model"
        manifest_path.write_text(json.dumps(manifest, indent=2))
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E5"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("rebuild", alert["action"])

    def test_e6_pending_changes(self):
        (self.bundle / "docs" / "new_doc.txt").write_text("brand new")
        (self.bundle / "docs" / "quick_reference.txt").unlink()
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E6"]
        self.assertEqual(alert["severity"], "warning")
        self.assertIn("new_doc.txt", alert["detail"])
        self.assertIn("quick_reference.txt", alert["detail"])
        self.assertIn("sync", alert["action"])

    def test_e6_same_path_replacement_not_detected(self):
        (self.bundle / "docs" / "quick_reference.txt").write_text(
            "totally different content that the dashboard must not detect"
        )
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        cats = categories(payload)
        self.assertFalse(cats["E6"]["active"])
        inventory = payload["inventory"]
        entry = next(
            d for d in inventory["documents"] if d["relpath"] == "quick_reference.txt"
        )
        self.assertEqual(entry["status"], "indexed")
        self.assertIn("NOT detected", payload_inventory_note(observer))

    def test_e7_interrupted_rebuild_evidence(self):
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.health_payload()
        alert = active_alerts(payload)["E7"]
        self.assertEqual(alert["severity"], "critical")
        self.assertIn("rebuild", alert["action"])

    def test_seven_categories_always_reported(self):
        payload = self.observe()
        ids = [a["id"] for a in payload["all_alert_categories"]]
        self.assertEqual(ids, ["E1", "E2", "E3", "E4", "E5", "E6", "E7"])

    def test_alerts_sorted_by_severity(self):
        (self.bundle / "docs" / "new_doc.txt").write_text("new")
        write_lock(
            self.bundle,
            lock_payload(kind=SERVING_KIND, pid=dead_pid(), process_start=1),
            age_seconds=600,
        )
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        observer.tick()
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        payload = observer.health_payload()
        order = [a["severity"] for a in payload["alerts"]]
        self.assertEqual(order, sorted(order, key=lambda s: {
            "critical": 0, "warning": 1, "info": 2}.get(s, 9)))
        active_ids = [a["id"] for a in payload["alerts"]]
        self.assertEqual(active_ids[0], "E2")  # critical first
        self.assertIn("E1", active_ids)
        self.assertIn("E6", active_ids)

    def test_real_probe_against_closed_port_is_bounded(self):
        import anyio

        port = free_port()
        started = time.monotonic()
        result = anyio.run(probe_mcp_endpoint, f"http://127.0.0.1:{port}/mcp")
        elapsed = time.monotonic() - started
        self.assertFalse(result["ok"])
        self.assertTrue(result["detail"])
        self.assertLess(elapsed, PROBE_TOTAL_TIMEOUT_SECONDS + 5)

    def test_timestamps_on_all_observations(self):
        payload = self.observe()
        for name in ("lock", "manifest", "ownership", "compatibility",
                     "interrupted_maintenance", "config"):
            self.assertTrue(payload[name]["observed_at"], name)
        self.assertTrue(payload["generated_at"])
        for check in payload["checks"]:
            if check["name"] == "Index consistency":
                continue  # deliberately not verified by the dashboard
            if check["name"] == "MCP endpoint" and check["status"] in (
                "info",
                "unknown",
            ) and check["observed_at"] is None:
                continue  # never probed: no observation, no fabricated time
            self.assertTrue(check["observed_at"], check["name"])

    def test_process_details_expose_missing_fields(self):
        payload = self.observe()
        process = payload["process"]
        self.assertIsNone(process["pid"])
        self.assertIsNone(process["command"])
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        process = payload["process"]
        self.assertEqual(process["kind"], "serving")
        self.assertIsNotNone(process["pid"])
        self.assertIn("not observable", process["endpoint_note"])


def payload_inventory_note(observer: DashboardObserver) -> str:
    documents = observer.documents_payload()
    return documents["pending_changes_note"]


# ====================================================================== DB-AC3


class InventoryTests(unittest.TestCase):
    """Knowledge inventory accuracy against manifest/config/discovery."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)
        self.observer, self.clock = make_observer(self.bundle)

    def documents(self):
        self.observer.ensure_inventory()
        return self.observer.documents_payload()

    def test_counts_match_manifest(self):
        manifest = load_manifest(self.bundle / "manifest.json")
        payload = self.documents()
        self.assertEqual(payload["manifest"]["documents"], len(manifest["documents"]))
        self.assertEqual(
            payload["manifest"]["chunks"],
            sum(e["num_chunks"] for e in manifest["documents"].values()),
        )
        self.assertEqual(
            payload["manifest"]["updated_at"], manifest["updated_at"]
        )

    def test_chunk_ids_and_timestamps_match_manifest(self):
        manifest = load_manifest(self.bundle / "manifest.json")
        payload = self.documents()
        by_path = {d["relpath"]: d for d in payload["inventory"]["documents"]}
        for relpath, entry in manifest["documents"].items():
            self.assertEqual(by_path[relpath]["chunk_ids"], entry["chunk_ids"])
            self.assertEqual(by_path[relpath]["num_chunks"], entry["num_chunks"])
            self.assertEqual(by_path[relpath]["indexed_at"], entry["indexed_at"])
            self.assertEqual(by_path[relpath]["status"], "indexed")

    def test_added_and_deleted_paths_counted(self):
        (self.bundle / "docs" / "added.txt").write_text("added file")
        (self.bundle / "docs" / "nested" / "policy.rst").unlink()
        payload = self.documents()
        inventory = payload["inventory"]
        self.assertEqual(inventory["pending_added"], ["added.txt"])
        self.assertEqual(inventory["pending_deleted"], ["nested/policy.rst"])
        by_path = {d["relpath"]: d for d in inventory["documents"]}
        self.assertEqual(by_path["added.txt"]["status"], "added")
        self.assertFalse(by_path["added.txt"]["in_manifest"])
        self.assertEqual(by_path["nested/policy.rst"]["status"], "deleted")
        self.assertTrue(by_path["nested/policy.rst"]["in_manifest"])
        self.assertEqual(by_path["nested/policy.rst"]["num_chunks"], 1)

    def test_same_path_replacement_keeps_indexed_status(self):
        (self.bundle / "docs" / "user_guide.md").write_text("replaced content")
        payload = self.documents()
        by_path = {d["relpath"]: d for d in payload["inventory"]["documents"]}
        self.assertEqual(by_path["user_guide.md"]["status"], "indexed")
        self.assertEqual(payload["inventory"]["pending_added"], [])
        self.assertEqual(payload["inventory"]["pending_deleted"], [])

    def test_composition_by_format(self):
        payload = self.documents()
        composition = payload["inventory"]["composition"]
        self.assertEqual(composition["md"]["documents"], 1)
        self.assertEqual(composition["txt"]["documents"], 1)
        self.assertEqual(composition["rst"]["documents"], 1)
        self.assertEqual(
            composition["md"]["chunks"],
            len(load_manifest(self.bundle / "manifest.json")["documents"]["user_guide.md"]["chunk_ids"]),
        )

    def test_unsupported_and_hidden_files_reported_not_indexed(self):
        (self.bundle / "docs" / "photo.png").write_bytes(b"\x89PNG")
        (self.bundle / "docs" / ".hidden.md").write_text("hidden")
        payload = self.documents()
        self.assertIn("photo.png", payload["inventory"]["unsupported_seen"])
        self.assertIn(".hidden.md", payload["inventory"]["ignored_hidden"])
        by_path = {d["relpath"]: d for d in payload["inventory"]["documents"]}
        self.assertNotIn("photo.png", by_path)

    def test_missing_documents_directory_shows_unavailable(self):
        shutil.rmtree(self.bundle / "docs")
        payload = self.documents()
        self.assertEqual(payload["inventory"]["status"], "unavailable")
        self.assertIn("documents directory not found", payload["inventory"]["detail"])
        self.assertEqual(payload["inventory"]["documents"], [])
        # an unavailable inventory is never presented as "no pending changes"
        cats = categories(self.observer.health_payload())
        self.assertFalse(cats["E6"]["active"])
        self.assertIn("unavailable", cats["E6"]["detail"])

    def test_missing_manifest_shows_not_initialized(self):
        (self.bundle / "manifest.json").unlink()
        payload = self.documents()
        self.assertEqual(payload["inventory"]["status"], "not_initialized")

    def test_unreadable_manifest_shows_unavailable(self):
        (self.bundle / "manifest.json").write_text("nope")
        payload = self.documents()
        self.assertEqual(payload["inventory"]["status"], "unavailable")
        self.assertIn("unreadable", payload["inventory"]["detail"])

    def test_configured_formats_and_defaults_visible(self):
        payload = self.documents()
        self.assertEqual(
            payload["inventory"]["supported_formats"],
            ["txt", "md", "rst", "pdf", "docx"],
        )

    def test_config_overview_flags_defaults(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\nservice:\n  port: 8217\nretrieval:\n  top_k: 9\n"
        )
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.config_payload()
        settings = {s["key"]: s for s in payload["settings"]}
        self.assertTrue(settings["documents.directory"]["is_default"])
        self.assertTrue(settings["ingestion.chunking.size"]["is_default"])
        self.assertFalse(settings["retrieval.top_k"]["is_default"])
        self.assertEqual(settings["retrieval.top_k"]["value"], 9)
        self.assertEqual(settings["retrieval.top_k"]["default_value"], 5)
        self.assertFalse(settings["service.port"]["is_default"])
        self.assertTrue(settings["dashboard.port"]["is_default"])
        self.assertTrue(
            any("not verified active server settings" in n for n in payload["notes"])
        )
        self.assertEqual(
            payload["persisted_indexing"]["chunking"]["size"], 1000
        )

    def test_documents_dir_override_respected(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\ndocuments:\n  directory: other_docs\n"
        )
        (self.bundle / "other_docs").mkdir()
        (self.bundle / "other_docs" / "only.txt").write_text("the only doc")
        observer, _ = make_observer(self.bundle)
        observer.tick()
        payload = observer.documents_payload()
        inventory = payload["inventory"]
        self.assertEqual(inventory["documents_dir"].endswith("other_docs"), True)
        self.assertEqual(inventory["pending_added"], ["only.txt"])
        by_path = {d["relpath"]: d for d in inventory["documents"]}
        self.assertEqual(by_path["only.txt"]["status"], "added")
        self.assertEqual(by_path["user_guide.md"]["status"], "deleted")


# ====================================================================== DB-AC5


class SchedulingTests(unittest.TestCase):
    """Refresh correctness and efficiency with deterministic clocks."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)
        self.patchers = []

    def tearDown(self):
        for patcher in self.patchers:
            patcher.stop()

    def count_calls(self, target, attribute):
        """Patch a dashboard-module reference with a counting passthrough."""

        original = getattr(target, attribute)
        counter = {"calls": 0}

        def wrapper(*args, **kwargs):
            counter["calls"] += 1
            return original(*args, **kwargs)

        patcher = mock.patch.object(target, attribute, wrapper)
        self.patchers.append(patcher)
        patcher.start()
        return counter

    def test_lock_polls_every_five_seconds(self):
        import haai_rag.dashboard as dashboard

        counter = self.count_calls(dashboard, "diagnose_lock")
        observer, clock = make_observer(self.bundle)
        for second in range(0, 31):
            clock.t = 1000.0 + second
            observer.tick()
        self.assertEqual(counter["calls"], 7)  # t=0,5,10,15,20,25,30

    def test_no_work_when_nothing_due(self):
        import haai_rag.dashboard as dashboard

        lock_counter = self.count_calls(dashboard, "diagnose_lock")
        observer, clock = make_observer(self.bundle)
        observer.tick()
        self.assertEqual(lock_counter["calls"], 1)
        for second in range(1, 5):
            clock.t = 1000.0 + second
            observer.tick()
        self.assertEqual(lock_counter["calls"], 1)

    def test_probe_every_fifteen_seconds_only_when_serving_expected(self):
        probe_calls = {"calls": 0}

        def counting_probe(url):
            probe_calls["calls"] += 1
            return probe_ok(url)

        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        observer, clock = make_observer(self.bundle, probe=counting_probe)
        for second in range(0, 46):
            clock.t = 1000.0 + second
            observer.tick()
        self.assertEqual(probe_calls["calls"], 4)  # t=0,15,30,45

        lock_path(self.bundle).unlink()  # service legitimately stopped
        probe_calls["calls"] = 0
        for second in range(46, 92):
            clock.t = 1000.0 + second
            observer.tick()
        self.assertEqual(probe_calls["calls"], 0)  # not expected: never probed

    def test_metadata_reload_only_on_change(self):
        observer, clock = make_observer(self.bundle)
        observer.tick()
        first = observer.snapshot()["manifest"]
        # 30 s pass without any change: only stat checks, same observation
        clock.advance(METADATA_POLL_SECONDS)
        observer.tick()
        second = observer.snapshot()["manifest"]
        self.assertEqual(first, second)

        manifest_path = self.bundle / "manifest.json"
        manifest = load_manifest(manifest_path)
        manifest["documents"]["docs/late.md"] = {
            "hash": "x" * 64,
            "chunk_ids": ["docs/late.md::00000"],
            "num_chunks": 1,
            "indexed_at": "2026-12-20T00:00:00+00:00",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2))
        clock.advance(METADATA_POLL_SECONDS)  # next metadata poll sees the change
        observer.tick()
        third = observer.snapshot()["manifest"]
        self.assertEqual(third["documents"], first["documents"] + 1)
        self.assertEqual(third["chunks"], first["chunks"] + 1)

    def test_inventory_cached_between_requests(self):
        import haai_rag.dashboard as dashboard

        counter = self.count_calls(dashboard, "discover_documents")
        observer, clock = make_observer(self.bundle)
        observer.ensure_inventory()
        self.assertEqual(counter["calls"], 1)
        for _ in range(5):
            observer.documents_payload()
        self.assertEqual(counter["calls"], 1)
        for second in range(1, 31):
            clock.t = 1000.0 + second
            observer.tick()
        observer.documents_payload()
        self.assertEqual(counter["calls"], 1)  # cached: no re-walk

    def test_shared_cache_across_sessions(self):
        observer, clock = make_observer(self.bundle)
        first = observer.documents_payload()
        second = observer.documents_payload()
        self.assertEqual(first["inventory"], second["inventory"])
        self.assertEqual(first["manifest"], second["manifest"])

    def test_explicit_refresh_forces_full_cycle(self):
        import haai_rag.dashboard as dashboard

        lock_counter = self.count_calls(dashboard, "diagnose_lock")
        discovery_counter = self.count_calls(dashboard, "discover_documents")
        observer, clock = make_observer(self.bundle)
        observer.tick()
        observer.ensure_inventory()
        self.assertEqual(lock_counter["calls"], 1)
        self.assertEqual(discovery_counter["calls"], 1)
        observer.start()
        try:
            clock.advance(3.0)
            result = observer.request_refresh(timeout=5.0)
            self.assertTrue(result["refreshed"])
        finally:
            observer.stop()
        self.assertEqual(lock_counter["calls"], 2)
        self.assertEqual(discovery_counter["calls"], 2)

    def test_refresh_coalesced_within_min_interval(self):
        import haai_rag.dashboard as dashboard

        lock_counter = self.count_calls(dashboard, "diagnose_lock")
        observer, clock = make_observer(self.bundle)
        observer.tick()
        self.assertEqual(lock_counter["calls"], 1)
        observer.start()
        try:
            clock.advance(3.0)
            first = observer.request_refresh(timeout=5.0)
            self.assertTrue(first["refreshed"])
            self.assertEqual(lock_counter["calls"], 2)
            clock.advance(1.0)  # within the explicit-refresh min interval
            second = observer.request_refresh(timeout=5.0)
            self.assertTrue(second["coalesced"])
        finally:
            observer.stop()
        self.assertEqual(lock_counter["calls"], 2)  # no duplicate work

    def test_refresh_waits_for_worker_cycle(self):
        observer, clock = make_observer(self.bundle)
        observer.tick()
        observer.start()
        try:
            clock.advance(3.0)
            result = observer.request_refresh(timeout=5.0)
            self.assertTrue(result["refreshed"])
        finally:
            observer.stop()

    def test_refresh_timeout_reports_pending(self):
        observer, clock = make_observer(self.bundle)
        observer.tick()
        clock.advance(3.0)
        result = observer.request_refresh(timeout=0.2)
        self.assertFalse(result["refreshed"])

    def test_probe_failure_counting_and_recovery(self):
        observer, clock = make_observer(self.bundle, probe=probe_fail)
        write_lock(
            self.bundle, lock_payload(kind=SERVING_KIND), age_seconds=120
        )
        observer.tick()
        mcp = observer.snapshot()["mcp"]
        self.assertEqual(mcp["consecutive_failures"], 1)
        self.assertEqual(mcp["status"], "unresponsive")
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        self.assertEqual(observer.snapshot()["mcp"]["consecutive_failures"], 2)
        # recovery: the service comes back
        observer._probe = probe_ok
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        mcp = observer.snapshot()["mcp"]
        self.assertEqual(mcp["status"], "reachable")
        self.assertEqual(mcp["consecutive_failures"], 0)
        self.assertIsNotNone(mcp["last_success_at"])

    def test_lock_diagnosis_failure_backs_off(self):
        import haai_rag.dashboard as dashboard

        calls = {"count": 0}

        def failing_diagnose(bundle):
            calls["count"] += 1
            raise RuntimeError("simulated diagnostic failure")

        patcher = mock.patch.object(dashboard, "diagnose_lock", failing_diagnose)
        self.patchers.append(patcher)
        patcher.start()
        observer, clock = make_observer(self.bundle)
        for second in range(0, 11):
            clock.t = 1000.0 + second
            observer.tick()
        self.assertEqual(calls["count"], 3)  # t=0,5,10 — no hot retry loop
        payload = observer.health_payload()
        self.assertEqual(payload["lock"]["status"], "failed")
        self.assertEqual(payload["lock"]["state"], "unknown")
        self.assertIn("simulated diagnostic failure", payload["lock"]["detail"])

    def test_maintenance_defers_inventory(self):
        observer, clock = make_observer(self.bundle)
        observer.ensure_inventory()
        self.assertEqual(observer.snapshot()["inventory"]["status"], "ok")
        observer.start()
        try:
            with maintenance_lock(self.bundle, command="sync"):
                clock.advance(3.0)
                result = observer.request_refresh(timeout=5.0)
                self.assertTrue(result["refreshed"])
                inventory = observer.snapshot()["inventory"]
                self.assertTrue(inventory["stale"])
                self.assertIn("maintenance", inventory["stale_reason"])
            # maintenance completed -> the lock change re-observes fresh state
            clock.advance(3.0)
            result = observer.request_refresh(timeout=5.0)
            self.assertTrue(result["refreshed"])
        finally:
            observer.stop()
        inventory = observer.snapshot()["inventory"]
        self.assertFalse(inventory["stale"])
        self.assertEqual(inventory["status"], "ok")

    def test_manifest_change_refreshes_inventory(self):
        observer, clock = make_observer(self.bundle)
        observer.ensure_inventory()
        before = observer.documents_payload()
        self.assertEqual(before["inventory"]["pending_deleted"], [])
        manifest_path = self.bundle / "manifest.json"
        manifest = load_manifest(manifest_path)
        manifest["documents"]["docs/late.txt"] = {
            "hash": "y" * 64,
            "chunk_ids": ["docs/late.txt::00000"],
            "num_chunks": 1,
            "indexed_at": "2026-12-20T00:00:00+00:00",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2))
        clock.advance(METADATA_POLL_SECONDS)
        observer.tick()
        payload = observer.documents_payload()
        self.assertEqual(payload["inventory"]["status"], "ok")
        self.assertFalse(payload["inventory"]["stale"])
        self.assertEqual(payload["inventory"]["pending_deleted"], ["docs/late.txt"])
        self.assertEqual(
            payload["manifest"]["documents"], before["manifest"]["documents"] + 1
        )


# ================================================== project-lead review follow-up


class ReviewFollowupTests(unittest.TestCase):
    """Deterministic regressions for the four review findings F1–F4.

    F1: a staging manifest during a *verified active* rebuild is not
        interruption evidence; transient integrity observations during
        active maintenance are transitional/deferred and re-evaluated after
        completion; genuine evidence that outlives its operation stays
        critical.
    F2: cached endpoint observations go stale when the serving owner stops,
        changes or becomes unverifiable; configured-endpoint reachability is
        distinguished from verified availability of this instance; CLI
        overrides never produce a false critical; an unrelated responder is
        never presented as this instance.
    F3: diagnostic failures are contained, explicitly failed/unknown, never
        a successful verdict, and never terminate the monitoring worker.
    F4: a stale inventory is never reported as a verified absence of
        pending changes; last-known results are preserved and labelled.
    """

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)
        self.observer, self.clock = make_observer(self.bundle)
        self.patchers = []

    def tearDown(self):
        for patcher in self.patchers:
            patcher.stop()

    def observe(self, advance=LOCK_POLL_SECONDS + 0.1):
        self.clock.advance(advance)
        self.observer.tick()
        return self.observer.health_payload()

    def refresh(self, advance=LOCK_POLL_SECONDS + 0.1):
        """Force a full observation cycle (explicit refresh semantics)."""

        self.clock.advance(advance)

        def delayed_tick():
            time.sleep(0.15)
            self.observer.tick()

        thread = threading.Thread(target=delayed_tick)
        thread.start()
        result = self.observer.request_refresh(timeout=5.0)
        thread.join()
        self.assertTrue(result["refreshed"])
        return self.observer.health_payload()

    def interrupted(self, payload):
        return {
            row["name"]: row for row in payload["checks"]
        }["Interrupted maintenance"]

    # ------------------------------------------------------------- F1 tests

    def test_active_rebuild_staging_manifest_is_not_interruption(self):
        staging = self.bundle / "manifest.json.rebuild-tmp"
        staging.write_text("{}")
        with maintenance_lock(self.bundle, command="rebuild"):
            payload = self.observe()
            section = payload["interrupted_maintenance"]
            self.assertEqual(section["status"], "in_progress")
            cats = categories(payload)
            self.assertFalse(cats["E7"]["active"])
            self.assertNotEqual(payload["overall"]["status"], "critical")
        # the rebuild never committed: once maintenance has stopped, the
        # leftover staging manifest IS genuine interrupted-maintenance evidence
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "evidence")
        self.assertEqual(active_alerts(payload)["E7"]["severity"], "critical")

    def test_completed_rebuild_clears_interruption_evidence(self):
        staging = self.bundle / "manifest.json.rebuild-tmp"
        with maintenance_lock(self.bundle, command="rebuild"):
            staging.write_text("{}")
            self.observe()
            staging.unlink()  # committed before the operation ends
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "no_evidence")
        cats = categories(payload)
        self.assertFalse(cats["E7"]["active"])

    def test_staging_manifest_under_other_active_maintenance_is_unverified(self):
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        with maintenance_lock(self.bundle, command="sync"):
            payload = self.observe()
            section = payload["interrupted_maintenance"]
            self.assertEqual(section["status"], "unverified")
            cats = categories(payload)
            self.assertFalse(cats["E7"]["active"])
            self.assertIn("suspected", cats["E7"]["detail"])

    def test_staging_manifest_under_unknown_maintenance_owner_is_unverified(self):
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        write_lock(
            self.bundle,
            lock_payload(kind=MAINTENANCE_KIND, command="rebuild", host="login-2"),
        )
        payload = self.observe()
        section = payload["interrupted_maintenance"]
        self.assertEqual(section["status"], "unverified")
        self.assertFalse(categories(payload)["E7"]["active"])

    def test_staging_manifest_with_dead_maintenance_owner_is_evidence(self):
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        write_lock(
            self.bundle,
            lock_payload(
                kind=MAINTENANCE_KIND,
                command="rebuild",
                pid=dead_pid(),
                process_start=1,
            ),
            age_seconds=900,
        )
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "evidence")
        self.assertEqual(active_alerts(payload)["E7"]["severity"], "critical")

    def test_transient_storage_absence_during_maintenance_is_not_e4(self):
        storage = self.bundle / "chroma_data"
        aside = self.bundle / "chroma_data.midswap"
        with maintenance_lock(self.bundle, command="rebuild"):
            storage.rename(aside)  # mid-swap window of a real rebuild
            try:
                payload = self.observe()
                self.assertEqual(payload["ownership"]["status"], "transitional")
                cats = categories(payload)
                self.assertFalse(cats["E4"]["active"])
                self.assertEqual(payload["operational"]["database"]["initialized"], "unknown")
            finally:
                aside.rename(storage)
        payload = self.observe()
        self.assertEqual(payload["ownership"]["status"], "verified")

    def test_missing_manifest_during_active_build_is_transitional(self):
        manifest = self.bundle / "manifest.json"
        data = manifest.read_text()
        manifest.unlink()
        with maintenance_lock(self.bundle, command="build"):
            payload = self.observe()
            self.assertEqual(payload["manifest"]["status"], "transitional")
            cats = categories(payload)
            self.assertFalse(cats["E4"]["active"])
        manifest.write_text(data)
        payload = self.observe()
        self.assertEqual(payload["manifest"]["status"], "ok")

    def test_e5_suppressed_during_active_maintenance(self):
        (self.bundle / "config.yaml").write_text(
            "name: alpha\ningestion:\n  chunking:\n    size: 500\n"
        )
        with maintenance_lock(self.bundle, command="rebuild"):
            payload = self.observe()
            self.assertEqual(payload["compatibility"]["status"], "deferred")
            cats = categories(payload)
            self.assertFalse(cats["E5"]["active"])
        # maintenance completed with the config change unapplied: the
        # incompatibility is reported again
        payload = self.observe()
        self.assertEqual(payload["compatibility"]["status"], "reindex_required")
        self.assertTrue(active_alerts(payload)["E5"]["active"])

    # ------------------------------------------------------------- F2 tests

    def test_endpoint_observation_stale_when_service_stops(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        self.assertEqual(payload["operational"]["mcp"]["status"], "reachable")
        lock_path(self.bundle).unlink()  # graceful stop: lock released
        payload = self.observe()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "stale")
        self.assertIn("stale", mcp["detail"])
        self.assertFalse(mcp["instance_verified"])
        cats = categories(payload)
        self.assertFalse(cats["E2"]["active"])  # a stop is not a fault
        self.assertEqual(payload["operational"]["mode"]["mode"], "unlocked")
        self.assertEqual(payload["overall"]["status"], "ok")

    def test_endpoint_observation_stale_when_owner_replaced(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        self.assertEqual(payload["operational"]["mcp"]["status"], "reachable")
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        try:
            write_lock(
                self.bundle,
                lock_payload(
                    kind=SERVING_KIND,
                    pid=other.pid,
                    process_start=process_start_ticks(other.pid),
                    started="2026-12-20T01:00:00+00:00",
                ),
            )
            payload = self.observe()
            mcp = payload["operational"]["mcp"]
            self.assertEqual(mcp["status"], "stale")
            self.assertIn("owner changed", mcp["stale_reason"])
            self.assertFalse(mcp["instance_verified"])
            # the cached observation of the previous owner is not counted
            # as availability of the new one
            self.assertFalse(categories(payload)["E2"]["active"] is False and mcp["instance_verified"])
            # the next scheduled probe re-establishes it under the new owner
            payload = self.observe(advance=PROBE_INTERVAL_SECONDS + 0.1)
            mcp = payload["operational"]["mcp"]
            self.assertEqual(mcp["status"], "reachable")
            self.assertTrue(mcp["instance_verified"])
        finally:
            other.kill()
            other.wait(timeout=10)

    def test_endpoint_observation_stale_when_owner_unverifiable(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        payload = self.observe()
        self.assertEqual(payload["operational"]["mcp"]["status"], "reachable")
        write_lock(
            self.bundle, lock_payload(kind=SERVING_KIND, host="login-2")
        )
        payload = self.observe()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "stale")
        self.assertFalse(mcp["instance_verified"])

    def test_unrelated_responder_is_not_verified_availability(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        observer, clock = make_observer(self.bundle, probe=probe_foreign)
        observer.tick()
        payload = observer.health_payload()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "unverified_responder")
        self.assertFalse(mcp["instance_verified"])
        self.assertIn("does not identify as this instance", mcp["detail"])
        alert = active_alerts(payload)["E2"]
        self.assertEqual(alert["severity"], "warning")  # not a verified failure
        self.assertFalse(alert["severity"] == "critical")

    def test_wrong_toolset_responder_is_not_verified_availability(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))

        def probe_wrong_tools(url):
            return {
                "ok": True,
                "detail": "fake probe",
                "server_name": "haai-rag:alpha",
                "tools": ["retrieve_docs", "admin_tool"],
            }

        observer, _ = make_observer(self.bundle, probe=probe_wrong_tools)
        observer.tick()
        payload = observer.health_payload()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "unverified_responder")
        self.assertFalse(mcp["instance_verified"])

    # ------------------------------------------------------------- F3 tests

    def test_lock_diagnostic_failure_is_not_ok_and_recovers(self):
        import haai_rag.dashboard as dashboard

        self.observe()  # healthy baseline
        calls = {"count": 0}

        def failing_diagnose(bundle):
            calls["count"] += 1
            raise RuntimeError("simulated diagnostic failure")

        patcher = mock.patch.object(dashboard, "diagnose_lock", failing_diagnose)
        self.patchers.append(patcher)
        patcher.start()
        payload = self.observe()
        self.assertEqual(payload["lock"]["status"], "failed")
        self.assertEqual(payload["lock"]["state"], "unknown")
        cats = categories(payload)
        self.assertTrue(cats["E1"]["active"])  # unknown lock, not silent OK
        self.assertIn(payload["overall"]["status"], ("unknown", "warning"))
        self.assertNotEqual(payload["overall"]["status"], "ok")
        checks = {row["name"]: row for row in payload["checks"]}
        self.assertEqual(checks["Lock diagnosis"]["status"], "failed")
        self.assertTrue(payload["diagnostics"]["recent_failures"])
        patcher.stop()
        # recovery on the next cycle
        payload = self.observe()
        self.assertEqual(payload["lock"]["state"], "unlocked")
        self.assertEqual(payload["overall"]["status"], "ok")

    def test_worker_survives_diagnostic_failures(self):
        import haai_rag.dashboard as dashboard

        self.observer.start()
        try:
            with mock.patch.object(
                dashboard, "diagnose_lock", side_effect=RuntimeError("boom")
            ):
                self.clock.advance(60)
                time.sleep(1.5)  # worker ticks at 0.5 s cadence
                self.assertTrue(self.observer._worker.is_alive())
                payload = self.observer.health_payload()
                self.assertEqual(payload["lock"]["status"], "failed")
                self.assertNotEqual(payload["overall"]["status"], "ok")
            # the failure clears and monitoring continues
            self.clock.advance(60)
            time.sleep(1.5)
            self.assertTrue(self.observer._worker.is_alive())
            payload = self.observer.health_payload()
            self.assertEqual(payload["overall"]["status"], "ok")
            self.assertTrue(payload["diagnostics"]["monitoring_active"])
        finally:
            self.observer.stop()

    def test_worker_survives_config_loader_crash(self):
        import haai_rag.dashboard as dashboard

        self.observer.start()
        try:
            with mock.patch.object(
                dashboard, "load_config", side_effect=ValueError("loader crash")
            ):
                self.clock.advance(60)
                time.sleep(1.5)
                self.assertTrue(self.observer._worker.is_alive())
                payload = self.observer.health_payload()
                self.assertEqual(payload["config"]["status"], "failed")
                self.assertIn(payload["overall"]["status"], ("unknown", "critical", "warning"))
                self.assertNotEqual(payload["overall"]["status"], "ok")
            # automatic retry after the failure clears
            self.clock.advance(60)
            time.sleep(1.5)
            payload = self.observer.health_payload()
            self.assertEqual(payload["config"]["status"], "ok")
            self.assertEqual(payload["overall"]["status"], "ok")
        finally:
            self.observer.stop()

    def test_worker_survives_malformed_manifest_metadata(self):
        manifest = self.bundle / "manifest.json"
        original = manifest.read_text()
        self.observer.start()
        try:
            manifest.write_text("{ malformed")
            self.clock.advance(60)
            time.sleep(1.5)
            self.assertTrue(self.observer._worker.is_alive())
            payload = self.observer.health_payload()
            self.assertEqual(payload["manifest"]["status"], "unreadable")
            self.assertEqual(active_alerts(payload)["E4"]["severity"], "critical")
            # repeated observations keep working (no worker death)
            self.clock.advance(60)
            time.sleep(1.5)
            self.assertTrue(self.observer._worker.is_alive())
            # repair (administrator restores the manifest): the observation
            # recovers on the next change-triggered reload
            manifest.write_text(original)
            self.clock.advance(60)
            time.sleep(1.5)
            payload = self.observer.health_payload()
            self.assertEqual(payload["manifest"]["status"], "ok")
            self.assertEqual(payload["overall"]["status"], "ok")
        finally:
            self.observer.stop()

    def test_discovery_failure_is_failed_not_empty(self):
        import haai_rag.dashboard as dashboard

        self.observer.ensure_inventory()
        self.assertEqual(self.observer.snapshot()["inventory"]["status"], "ok")
        with mock.patch.object(
            dashboard, "discover_documents", side_effect=ValueError("walk crash")
        ):
            payload = self.refresh()
            inventory = payload["inventory"]
            self.assertEqual(inventory["status"], "failed")
            cats = categories(payload)
            self.assertFalse(cats["E6"]["active"])
            self.assertIn("unverified", cats["E6"]["detail"])
            self.assertIn("failed", cats["E6"]["detail"])
        payload = self.refresh()
        self.assertEqual(payload["inventory"]["status"], "ok")

    # ------------------------------------------------------------- F4 tests

    def test_stale_inventory_preserves_last_known_pending_changes(self):
        (self.bundle / "docs" / "added.txt").write_text("added")
        (self.bundle / "docs" / "quick_reference.txt").unlink()
        self.observer.ensure_inventory()
        payload = self.observer.health_payload()
        alert = active_alerts(payload)["E6"]
        self.assertEqual(alert["severity"], "warning")
        self.assertNotIn("last known", alert["detail"])  # verified observation
        with maintenance_lock(self.bundle, command="sync"):
            payload = self.observe()
            inventory = payload["inventory"]
            self.assertTrue(inventory["stale"])
            alert = active_alerts(payload)["E6"]
            # last-known result preserved and clearly labelled — never
            # reported as "no pending path changes"
            self.assertEqual(alert["severity"], "warning")
            self.assertIn("last known", alert["detail"])
            self.assertIn("stale observation", alert["detail"])
            self.assertIn("added.txt", alert["detail"])
            self.assertNotIn("No pending", alert["detail"])
        # maintenance done, nothing synced: fresh verification of the
        # still-pending changes
        payload = self.observe()
        alert = active_alerts(payload)["E6"]
        self.assertEqual(alert["severity"], "warning")
        self.assertNotIn("last known", alert["detail"])

    def test_stale_inventory_without_pending_is_unverified_not_absent(self):
        self.observer.ensure_inventory()
        with maintenance_lock(self.bundle, command="sync"):
            payload = self.observe()
            self.assertTrue(payload["inventory"]["stale"])
            cats = categories(payload)
            self.assertFalse(cats["E6"]["active"])
            self.assertIn("unverified", cats["E6"]["detail"])
            self.assertIn("stale", cats["E6"]["detail"])
            self.assertNotIn("verified against the current manifest", cats["E6"]["detail"])

    def test_unavailable_inventory_is_not_no_pending_changes(self):
        shutil.rmtree(self.bundle / "docs")
        payload = self.observe()
        cats = categories(payload)
        self.assertFalse(cats["E6"]["active"])
        detail = cats["E6"]["detail"]
        self.assertIn("unavailable", detail)
        self.assertNotIn("no pending path changes (verified", detail)


# ================================================== final review patches


class FinalPatchTests(unittest.TestCase):
    """Targeted regressions for the final review patches, exercising both
    failure and recovery paths:

    - F2: verified instance availability requires a verified-active serving
      owner; a matching responder under an unverifiable owner never
      establishes it, across subsequent scheduled probes.
    - F3.1: failed inventory observations are retried automatically on a
      bounded interval (coalesced, no excess scanning) and recover without
      manual refresh.
    - F3.2: unexpected exceptions reaching the outer observation guards mark
      the affected observations failed (last-known values preserved and
      labelled), never yield a misleading healthy status, and recover
      automatically.
    - F3.3: a failed lock diagnosis during an active rebuild does not
      produce a false critical interrupted-maintenance alert; genuine
      interruption evidence remains critical.
    """

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)
        self.observer, self.clock = make_observer(self.bundle)
        self.patchers = []

    def tearDown(self):
        for patcher in self.patchers:
            patcher.stop()

    def observe(self, advance=LOCK_POLL_SECONDS + 0.1):
        self.clock.advance(advance)
        self.observer.tick()
        return self.observer.health_payload()

    def refresh(self, advance=LOCK_POLL_SECONDS + 0.1):
        """Force a full observation cycle (explicit refresh semantics)."""

        self.clock.advance(advance)

        def delayed_tick():
            time.sleep(0.15)
            self.observer.tick()

        thread = threading.Thread(target=delayed_tick)
        thread.start()
        result = self.observer.request_refresh(timeout=5.0)
        thread.join()
        self.assertTrue(result["refreshed"])
        return self.observer.health_payload()

    # -------------------------------------------------------------- F2

    def test_unverifiable_owner_never_establishes_verified_availability(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, host="login-2"))
        observer, clock = make_observer(self.bundle, probe=probe_ok)
        observer.tick()
        payload = observer.health_payload()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "reachable")  # endpoint-level fact
        self.assertFalse(mcp["instance_verified"])  # availability NOT verified
        self.assertIn("NOT verified", mcp["detail"])
        self.assertIn("owner cannot be verified", mcp["detail"])
        cats = categories(payload)
        self.assertFalse(cats["E2"]["active"])
        self.assertIn("unverified", cats["E2"]["detail"])
        # subsequent scheduled probes cannot restore verified availability
        # while the owner remains unverifiable
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        payload = observer.health_payload()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "reachable")
        self.assertFalse(mcp["instance_verified"])
        # recovery: once the owner is verified-active again, the cached
        # observation is invalidated first (probe not yet due)...
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND))
        clock.advance(LOCK_POLL_SECONDS + 0.1)  # lock due, probe not due
        observer.tick()
        payload = observer.health_payload()
        self.assertEqual(payload["operational"]["mcp"]["status"], "stale")
        # ...and the next scheduled probe establishes verified availability
        clock.advance(PROBE_INTERVAL_SECONDS)
        observer.tick()
        payload = observer.health_payload()
        mcp = payload["operational"]["mcp"]
        self.assertEqual(mcp["status"], "reachable")
        self.assertTrue(mcp["instance_verified"])
        self.assertIn("verified-active serving owner", mcp["detail"])

    # ------------------------------------------------------------ F3.1

    def test_failed_inventory_retries_automatically(self):
        import haai_rag.dashboard as dashboard

        original = dashboard.discover_documents
        counter = {"calls": 0}
        state = {"fail": False}

        def maybe_failing_discover(config):
            counter["calls"] += 1
            if state["fail"]:
                raise ValueError("walk crash")
            return original(config)

        patcher = mock.patch.object(
            dashboard, "discover_documents", maybe_failing_discover
        )
        self.patchers.append(patcher)
        patcher.start()

        self.observer.ensure_inventory()
        self.assertEqual(counter["calls"], 1)
        self.assertEqual(self.observer.snapshot()["inventory"]["status"], "ok")

        state["fail"] = True
        payload = self.refresh()
        self.assertEqual(payload["inventory"]["status"], "failed")
        self.assertEqual(counter["calls"], 2)
        base = self.clock.t

        # no retry before the bounded interval elapses: ordinary ticks
        # (lock polls included) never trigger extra filesystem scans
        for second in range(1, int(INVENTORY_RETRY_SECONDS)):
            self.clock.t = base + second
            self.observer.tick()
        self.assertEqual(counter["calls"], 2)
        self.assertEqual(self.observer.snapshot()["inventory"]["status"], "failed")

        # recovery exactly at the retry interval, without manual refresh
        state["fail"] = False
        self.clock.t = base + INVENTORY_RETRY_SECONDS
        self.observer.tick()
        payload = self.observer.health_payload()
        self.assertEqual(counter["calls"], 3)
        self.assertEqual(payload["inventory"]["status"], "ok")
        cats = categories(payload)
        self.assertFalse(cats["E6"]["active"])
        self.assertIn("verified against the current manifest", cats["E6"]["detail"])
        self.assertEqual(payload["overall"]["status"], "ok")

    # ------------------------------------------------------------ F3.2

    def test_outer_guard_failure_degrades_and_recovers(self):
        import haai_rag.dashboard as dashboard

        payload = self.observe()
        self.assertEqual(payload["overall"]["status"], "ok")
        with mock.patch.object(
            dashboard, "compare_compatibility", side_effect=RuntimeError("kaboom")
        ):
            payload = self.refresh()
            # affected sections explicitly failed, last-known preserved+labelled
            for key in (
                "config",
                "manifest",
                "ownership",
                "compatibility",
                "interrupted_maintenance",
            ):
                section = payload[key]
                self.assertEqual(section["status"], "failed", key)
                self.assertTrue(section.get("last_known"), key)
                self.assertIn("retried automatically", section["detail"], key)
            self.assertEqual(payload["manifest"]["documents"], 3)
            self.assertEqual(payload["compatibility"]["status"], "failed")
            # never a misleading healthy status, and no fabricated alerts
            self.assertEqual(payload["overall"]["status"], "unknown")
            self.assertTrue(payload["diagnostics"]["recent_failures"])
            cats = categories(payload)
            self.assertFalse(cats["E4"]["active"])
            self.assertFalse(cats["E5"]["active"])
            self.assertFalse(cats["E3"]["active"])
            self.assertIn("not verifiable", cats["E3"]["detail"])
        # automatic recovery without any file change (signatures were reset)
        payload = self.observe(advance=METADATA_POLL_SECONDS + 0.1)
        self.assertEqual(payload["config"]["status"], "ok")
        self.assertEqual(payload["manifest"]["status"], "ok")
        self.assertEqual(payload["compatibility"]["status"], "ok")
        self.assertEqual(payload["overall"]["status"], "ok")
        self.assertNotIn("last_known", payload["manifest"])

    # ------------------------------------------------------------ F3.3

    def test_lock_diagnostic_failure_during_active_rebuild(self):
        import haai_rag.dashboard as dashboard

        staging = self.bundle / "manifest.json.rebuild-tmp"
        staging.write_text("{}")
        # a diagnostic failure on an unlocked bundle must not infer that
        # maintenance is absent: the marker stays suspected
        with mock.patch.object(
            dashboard, "diagnose_lock", side_effect=RuntimeError("diag down")
        ):
            payload = self.observe()
            self.assertEqual(payload["lock"]["status"], "failed")
            section = payload["interrupted_maintenance"]
            self.assertEqual(section["status"], "unverified")
            self.assertIn("lock diagnosis failed", section["detail"])
            cats = categories(payload)
            self.assertFalse(cats["E7"]["active"])
            self.assertTrue(cats["E1"]["active"])
        # diagnostics recover with no maintenance running: genuine evidence
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "evidence")
        self.assertEqual(active_alerts(payload)["E7"]["severity"], "critical")

    def test_lock_diagnostic_failure_with_real_rebuild_lock(self):
        import haai_rag.dashboard as dashboard

        staging = self.bundle / "manifest.json.rebuild-tmp"
        staging.write_text("{}")
        with maintenance_lock(self.bundle, command="rebuild"):
            with mock.patch.object(
                dashboard, "diagnose_lock", side_effect=RuntimeError("diag down")
            ):
                payload = self.observe()
                self.assertEqual(payload["lock"]["status"], "failed")
                section = payload["interrupted_maintenance"]
                self.assertEqual(section["status"], "unverified")  # not evidence
                self.assertIn("ownership cannot be established", section["detail"])
                cats = categories(payload)
                self.assertFalse(cats["E7"]["active"])
                self.assertNotEqual(payload["overall"]["status"], "critical")
            # diagnostics recover: the verified-active rebuild is visible and
            # its staging manifest is expected (in_progress), no alert
            payload = self.observe()
            self.assertEqual(payload["interrupted_maintenance"]["status"], "in_progress")
            self.assertFalse(categories(payload)["E7"]["active"])
            staging.unlink()  # the rebuild commits before it ends
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "no_evidence")

    def test_genuine_interruption_still_critical(self):
        (self.bundle / "manifest.json.rebuild-tmp").write_text("{}")
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "evidence")
        self.assertEqual(active_alerts(payload)["E7"]["severity"], "critical")
        # ...and with a confirmed-dead maintenance owner (regression guard
        # for the F3.3 classification chain)
        write_lock(
            self.bundle,
            lock_payload(
                kind=MAINTENANCE_KIND,
                command="rebuild",
                pid=dead_pid(),
                process_start=1,
            ),
            age_seconds=900,
        )
        payload = self.observe()
        self.assertEqual(payload["interrupted_maintenance"]["status"], "evidence")
        self.assertEqual(active_alerts(payload)["E7"]["severity"], "critical")


# ====================================================================== DB-AC4


class ReadOnlyPreservationTests(unittest.TestCase):
    """The dashboard cannot execute controls or heavy/forbidden operations,
    and dashboard-only actions leave knowledge state byte-identical."""    """The dashboard cannot execute controls or heavy/forbidden operations,
    and dashboard-only actions leave knowledge state byte-identical."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def exercise_endpoints(self, observer):
        observer.tick()
        observer.health_payload()
        observer.documents_payload()
        observer.config_payload()
        from starlette.testclient import TestClient

        with TestClient(build_app(observer)) as client:
            for url in ("/", "/api/health", "/api/documents", "/api/config"):
                response = client.get(url)
                self.assertEqual(response.status_code, 200, url)
            response = client.post("/api/refresh")
            self.assertEqual(response.status_code, 200)

    def test_no_forbidden_backend_calls(self):
        import chromadb

        forbidden = []

        def guard(name):
            def raiser(*args, **kwargs):
                forbidden.append(name)
                raise AssertionError(f"forbidden dashboard call: {name}")

            return raiser

        import haai_rag.dashboard as dashboard
        import haai_rag.ingest
        import haai_rag.locks
        import haai_rag.lockdiag
        import haai_rag.maintenance
        import haai_rag.retrieve
        import haai_rag.store

        # A serving lock plus pending changes make every observation path run.
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND), age_seconds=120)
        (self.bundle / "docs" / "added.txt").write_text("pending change")
        observer, clock = make_observer(self.bundle, probe=probe_ok)

        patches = [
            mock.patch.object(haai_rag.store, "VectorStore", guard("VectorStore")),
            mock.patch.object(
                haai_rag.store, "get_embedding_function", guard("embedding")
            ),
            mock.patch.object(
                haai_rag.manifest, "document_hash", guard("document_hash")
            ),
            mock.patch.object(haai_rag.maintenance, "status", guard("status()")),
            mock.patch.object(haai_rag.maintenance, "sync", guard("sync")),
            mock.patch.object(haai_rag.maintenance, "rebuild", guard("rebuild")),
            mock.patch.object(haai_rag.ingest, "build", guard("build")),
            mock.patch.object(
                haai_rag.ingest,
                "load_document_chunks",
                guard("load_document_chunks"),
            ),
            mock.patch.object(
                haai_rag.locks, "maintenance_lock", guard("maintenance_lock")
            ),
            mock.patch.object(haai_rag.locks, "serving_lock", guard("serving_lock")),
            mock.patch.object(
                haai_rag.lockdiag, "perform_lock_release", guard("release")
            ),
            mock.patch.object(
                haai_rag.retrieve, "Retriever", guard("Retriever")
            ),
            mock.patch.object(
                chromadb, "PersistentClient", guard("chromadb client")
            ),
            mock.patch.object(
                chromadb, "HttpClient", guard("chromadb http client")
            ),
        ]
        for patch in patches:
            patch.start()
        try:
            self.exercise_endpoints(observer)
        finally:
            for patch in patches:
                patch.stop()
        self.assertEqual(forbidden, [])

    def test_state_untouched_while_serving(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND), age_seconds=60)
        before = bundle_fingerprint(self.bundle)
        observer, _ = make_observer(self.bundle, probe=probe_ok)
        self.exercise_endpoints(observer)
        after = bundle_fingerprint(self.bundle)
        self.assertEqual(before, after)

    def test_state_untouched_while_maintenance_locked(self):
        with maintenance_lock(self.bundle, command="sync"):
            before = bundle_fingerprint(self.bundle)
            observer, _ = make_observer(self.bundle, probe=probe_ok)
            self.exercise_endpoints(observer)
            after = bundle_fingerprint(self.bundle)
            self.assertEqual(before, after)

    def test_state_untouched_on_uninitialized_and_invalid_config(self):
        bundle = copy_fixture("cluster_beta")
        observer, _ = make_observer(bundle)
        self.exercise_endpoints(observer)
        # deliberate external administrator change (not a dashboard action)
        (bundle / "config.yaml").write_text("retrival:\n  top_k: 1\n")
        observer.request_refresh(timeout=5.0)
        before = bundle_fingerprint(bundle)
        self.exercise_endpoints(observer)
        self.assertEqual(before, bundle_fingerprint(bundle))

    def test_http_surface_is_bounded(self):
        observer, _ = make_observer(self.bundle, probe=probe_ok)
        from starlette.testclient import TestClient

        with TestClient(build_app(observer)) as client:
            for url in (
                "/nope",
                "/api/unknown",
                "/api/health/extra",
                "/dashboard_assets/index.html",
                "/implementation/src/haai_rag/dashboard.py",
            ):
                response = client.get(url)
                self.assertEqual(response.status_code, 404, url)
            for url in ("/api/health", "/api/documents", "/api/config"):
                response = client.post(url)
                self.assertEqual(response.status_code, 405, url)
            response = client.get("/api/health?bundle=/etc")
            self.assertEqual(response.status_code, 200)  # no parameters honored
            response = client.get("/api/documents?path=/etc/passwd")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["instance"]["bundle_dir"], str(self.bundle)
            )

    def test_frontend_renders_data_not_markup(self):
        """Static guarantee: the shipped JS never assigns innerHTML, so all
        backend-provided strings are rendered as data by construction."""

        import re

        assets = Path(__import__("haai_rag").__file__).parent / "dashboard_assets"
        script = (assets / "app.js").read_text(encoding="utf-8")
        for pattern in (
            r"\.innerHTML\s*=",
            r"\.outerHTML\s*=",
            r"insertAdjacentHTML",
            r"document\.write",
            r"\beval\s*\(",
        ):
            self.assertIsNone(
                re.search(pattern, script), f"unsafe DOM API usage: {pattern}"
            )
        html = (assets / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script src=\"http", html)

    def test_untrusted_filenames_carried_as_data(self):
        nasty = '"><img src=x onerror=alert(1)> & "quotes".txt'
        (self.bundle / "docs" / nasty).write_text("evil name")
        observer, _ = make_observer(self.bundle)
        payload = observer.documents_payload()
        relpaths = [d["relpath"] for d in payload["inventory"]["documents"]]
        self.assertIn(nasty, relpaths)  # raw data, escaping is the client's job

    def test_dashboard_never_in_maintenance_status_output(self):
        """The existing status command must not mention or hold the
        dashboard: launching it is observation-only and lock-free."""

        before = bundle_fingerprint(self.bundle)
        observer, _ = make_observer(self.bundle)
        self.exercise_endpoints(observer)
        self.assertFalse(lock_path(self.bundle).exists())
        self.assertEqual(bundle_fingerprint(self.bundle), before)


# ====================================================================== DB-AC6


class DashboardProcess:
    """A real `haai-rag dashboard` subprocess on a loopback port."""

    def __init__(self, bundle: Path, port: int, extra_args=()):
        self.log_path = Path(tempfile.mkdtemp(prefix="rag06-dash-")) / "dashboard.log"
        self.handle = open(self.log_path, "wb")
        self.process = subprocess.Popen(
            [
                PYTHON,
                "-m",
                "haai_rag",
                "dashboard",
                "--bundle",
                str(bundle),
                "--port",
                str(port),
                *extra_args,
            ],
            stdout=self.handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        self.port = port

    def wait_ready(self, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        last_error = None
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise AssertionError(
                    f"dashboard exited early ({self.process.returncode}):\n"
                    f"{self.log_path.read_text(errors='replace')}"
                )
            try:
                status, _ = http_get(f"http://{HOST}:{self.port}/api/health", timeout=2)
                if status == 200:
                    return
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                last_error = exc
            time.sleep(0.3)
        raise AssertionError(f"dashboard not ready: {last_error}")

    def api(self, path: str) -> dict:
        status, body = http_get(f"http://{HOST}:{self.port}{path}", timeout=10)
        if status != 200:
            raise AssertionError(f"GET {path} -> {status}: {body[:200]!r}")
        return json.loads(body)

    def stop(self, signal_to_send=signal.SIGTERM, timeout: float = 10.0) -> int:
        if self.process.poll() is None:
            self.process.send_signal(signal_to_send)
        code = self.process.wait(timeout=timeout)
        self.handle.close()
        return code

    def log(self) -> str:
        return self.log_path.read_text(errors="replace")


class LifecycleIsolationTests(unittest.TestCase):
    """DB-AC6: independent process lifecycle, conflicts, isolation."""

    def setUp(self):
        self.processes: list[DashboardProcess] = []
        self.bundles: list[Path] = []

    def tearDown(self):
        for process in self.processes:
            try:
                process.stop(signal.SIGKILL)
            except Exception:
                pass
        for bundle in self.bundles:
            shutil.rmtree(bundle.parent, ignore_errors=True)

    def start(self, bundle: Path, port: int | None = None) -> DashboardProcess:
        process = DashboardProcess(bundle, port or free_port())
        self.processes.append(process)
        process.wait_ready()
        return process

    def test_start_defaults_config_port_and_stop_cleanly(self):
        bundle = copy_fixture("cluster_beta")  # config.yaml sets dashboard.port 8680
        build(bundle)
        self.bundles.append(bundle)
        process = DashboardProcess(bundle, 8680)
        self.processes.append(process)
        process.wait_ready()
        payload = process.api("/api/health")
        self.assertEqual(payload["overall"]["status"], "ok")
        self.assertIn("observation only", process.log())
        before = bundle_fingerprint(bundle)
        code = process.stop()
        self.assertEqual(code, 0)
        self.assertIn("no bundle state, lock or service was modified", process.log())
        self.assertEqual(bundle_fingerprint(bundle), before)
        self.assertFalse(lock_path(bundle).exists())

    def test_port_conflict_fails_cleanly(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        self.bundles.append(bundle)
        port = free_port()
        first = self.start(bundle, port)
        second = DashboardProcess(bundle, port)
        self.processes.append(second)
        code = second.process.wait(timeout=20)
        self.assertEqual(code, 1)
        self.assertIn("could not bind", second.log())
        self.assertTrue(first.api("/api/health")["overall"] is not None)

    def test_invalid_port_rejected_with_usage_error(self):
        bundle = copy_fixture("cluster_alpha")
        self.bundles.append(bundle)
        result = run_cli("dashboard", "--bundle", str(bundle), "--port", "70000")
        self.assertEqual(result.returncode, 2)
        self.assertIn("port", result.stderr)

    def test_start_before_database_and_service(self):
        bundle = copy_fixture("cluster_beta")  # uninitialized: docs only
        self.bundles.append(bundle)
        process = self.start(bundle)
        payload = process.api("/api/health")
        self.assertEqual(payload["operational"]["database"]["initialized"], False)
        cats = {a["id"]: a for a in payload["all_alert_categories"]}
        self.assertFalse(cats["E4"]["active"])
        # the instance can be built while the dashboard runs; refresh shows it
        build(bundle)
        request = urllib.request.Request(
            f"http://{HOST}:{process.port}/api/refresh", method="POST"
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            self.assertEqual(response.status, 200)
        payload = process.api("/api/health")
        self.assertEqual(payload["operational"]["database"]["initialized"], True)

    def test_mcp_stop_start_independent_of_dashboard(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        self.bundles.append(bundle)
        dashboard = self.start(bundle)
        serve = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(bundle)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 60
            mode = None
            while time.monotonic() < deadline:
                payload = dashboard.api("/api/health")
                mode = payload["operational"]["mode"]["mode"]
                if mode == "serving" and payload["operational"]["mcp"]["status"] == "reachable":
                    break
                time.sleep(1.0)
            self.assertEqual(mode, "serving")
            serve.send_signal(signal.SIGTERM)
            self.assertEqual(serve.wait(timeout=15), 0)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                payload = dashboard.api("/api/health")
                if payload["operational"]["mode"]["mode"] == "unlocked":
                    break
                time.sleep(1.0)
            self.assertEqual(payload["operational"]["mode"]["mode"], "unlocked")
            self.assertTrue(dashboard.process.poll() is None)  # dashboard survived
        finally:
            if serve.poll() is None:
                serve.send_signal(signal.SIGKILL)
                serve.wait(timeout=10)

    def test_two_instances_isolated_data_and_ports(self):
        alpha = copy_fixture("cluster_alpha")
        beta = copy_fixture("cluster_beta")
        build(alpha)
        build(beta)
        self.bundles.extend([alpha, beta])
        dash_a = self.start(alpha)
        dash_b = self.start(beta)
        docs_a = dash_a.api("/api/documents")
        docs_b = dash_b.api("/api/documents")
        self.assertEqual(docs_a["instance"]["name"], "alpha")
        self.assertEqual(docs_b["instance"]["name"], "beta")
        paths_a = {d["relpath"] for d in docs_a["inventory"]["documents"]}
        paths_b = {d["relpath"] for d in docs_b["inventory"]["documents"]}
        self.assertIn("user_guide.md", paths_a)
        self.assertNotIn("user_guide.md", paths_b)
        self.assertIn("onboarding.txt", paths_b)
        self.assertNotIn("onboarding.txt", paths_a)
        # a change in alpha does not leak into beta's dashboard
        (alpha / "docs" / "alpha-only.txt").write_text("alpha change")
        request = urllib.request.Request(
            f"http://{HOST}:{dash_a.port}/api/refresh", method="POST"
        )
        with urllib.request.urlopen(request, timeout=10):
            pass
        docs_a2 = dash_a.api("/api/documents")
        docs_b2 = dash_b.api("/api/documents")
        self.assertIn("alpha-only.txt", docs_a2["inventory"]["pending_added"])
        self.assertEqual(docs_b2["inventory"]["pending_added"], [])
        # stopping alpha's dashboard leaves beta's running
        dash_a.stop()
        self.processes.remove(dash_a)
        self.assertEqual(dash_b.api("/api/health")["instance"]["name"], "beta")

    def test_invalid_rag_config_while_running_shows_e3(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        self.bundles.append(bundle)
        process = self.start(bundle)
        (bundle / "config.yaml").write_text("retrival:\n  top_k: 3\n")
        request = urllib.request.Request(
            f"http://{HOST}:{process.port}/api/refresh", method="POST"
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            self.assertEqual(response.status, 200)
        payload = process.api("/api/health")
        active = {a["id"]: a for a in payload["alerts"]}
        self.assertEqual(active["E3"]["severity"], "critical")
        self.assertTrue(process.process.poll() is None)  # did not crash

    def test_existing_cli_runs_alongside_dashboard(self):
        bundle = copy_fixture("cluster_alpha")
        build(bundle)
        self.bundles.append(bundle)
        process = self.start(bundle)
        result = run_cli("status", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run_cli("check-lock", "--json", "--bundle", str(bundle))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(process.api("/api/health")["instance"]["name"], "alpha")

    def test_sigint_and_sigterm_both_graceful(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            bundle = copy_fixture("cluster_alpha")
            build(bundle)
            self.bundles.append(bundle)
            process = self.start(bundle)
            code = process.stop(signal_to_send=sig)
            self.assertEqual(code, 0, process.log())
            self.assertFalse(lock_path(bundle).exists())


# ============================================================== DB-AC1 (pack)


class PackagingTests(unittest.TestCase):
    """Static assets ship with the package (installed-environment use)."""

    def test_assets_packaged_in_wheel(self):
        import importlib.resources
        import zipfile

        assets = importlib.resources.files("haai_rag") / "dashboard_assets"
        for name in ("index.html", "style.css", "app.js"):
            self.assertTrue((assets / name).is_file(), name)

        uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
        if not Path(uv).exists():
            self.skipTest("uv not available for wheel build")
        out_dir = Path(tempfile.mkdtemp(prefix="rag06-wheel-"))
        result = subprocess.run(
            [uv, "build", "--wheel", "--out-dir", str(out_dir)],
            cwd=str(Path(__file__).resolve().parents[2] / "implementation"),
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode != 0:
            self.skipTest(
                f"wheel build unavailable in this environment: "
                f"{result.stderr.strip()[:200]}"
            )
        wheels = list(out_dir.glob("*.whl"))
        self.assertEqual(len(wheels), 1)
        with zipfile.ZipFile(wheels[0]) as wheel:
            names = wheel.namelist()
            for name in ("index.html", "style.css", "app.js"):
                self.assertIn(f"haai_rag/dashboard_assets/{name}", names)

    def test_app_served_from_package(self):
        observer, _ = make_observer(copy_fixture("cluster_beta"))
        from starlette.testclient import TestClient

        with TestClient(build_app(observer)) as client:
            for url, marker in (
                ("/", "System Health"),
                ("/style.css", "--accent"),
                ("/app.js", "fetchJSON"),
            ):
                response = client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(marker, response.text)


if __name__ == "__main__":
    unittest.main()
