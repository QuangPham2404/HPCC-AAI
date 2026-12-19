"""RAG-05 lock-management follow-up tests (RAG-LOCK-DESIGN.md §7).

Covers the approved lock policy: no expiry and no automatic stale-lock
recovery, read-only diagnostics (unlocked/active/stale/unknown with
PID-reuse and cross-host conservatism), explicit administrator recovery
(refuses active owners and changed locks, cannot remove a newly acquired
lock), lifecycle reporting, and the live MCP service boundary. Run with the
implementation virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/rag05 -t . -v
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from haai_rag.config import load_config
from haai_rag.errors import MaintenanceLockError
from haai_rag.ingest import build
from haai_rag.lockdiag import (
    ACTIVE,
    ALREADY_RELEASED,
    REFUSED,
    RELEASED,
    STALE,
    UNKNOWN,
    UNLOCKED,
    diagnose_lock,
    perform_lock_release,
)
from haai_rag.locks import (
    current_boot_id,
    current_pid_ns,
    lock_path,
    maintenance_lock,
    process_start_ticks,
    serving_lock,
    MAINTENANCE_KIND,
    SERVING_KIND,
)
from haai_rag.maintenance import status, sync

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOSTNAME = socket.gethostname()
PYTHON = sys.executable


def copy_fixture(name: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix="rag05lk-")) / name
    shutil.copytree(FIXTURES / name, target)
    return target


def run_cli(*args: str, stdin: str | None = None, timeout: float = 300.0):
    return subprocess.run(
        [PYTHON, "-m", "haai_rag", *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def lock_payload(kind: str = SERVING_KIND, host: str | None = None,
                 pid: int | None = None, process_start=None,
                 command: str = "serve", extra: dict | None = None,
                 pid_ns: int | None = None, boot_id: str | None = None,
                 include_identity: bool = True) -> dict:
    payload = {
        "kind": kind,
        "host": host if host is not None else HOSTNAME,
        "pid": pid if pid is not None else os.getpid(),
        "process_start": process_start,
        "started": "2026-12-19T00:00:00+00:00",
        "command": command,
    }
    if include_identity:
        payload["pid_ns"] = pid_ns if pid_ns is not None else current_pid_ns()
        payload["boot_id"] = boot_id if boot_id is not None else current_boot_id()
    if extra:
        payload.update(extra)
    return payload


def write_lock(bundle: Path, payload: dict, age_seconds: float = 0.0) -> bytes:
    path = lock_path(bundle)
    path.write_text(json.dumps(payload))
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))
    return path.read_bytes()


class DiagnosticsTests(unittest.TestCase):
    """RAG-LOCK-DESIGN §4: read-only diagnostics, four states, conservative."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def test_unlocked(self):
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNLOCKED)
        self.assertFalse(diagnosis.identity_verified)
        self.assertIn("not proof", diagnosis.recommended_action)

    def test_active_owner_in_process(self):
        with maintenance_lock(self.bundle, command="sync"):
            diagnosis = diagnose_lock(self.bundle)
            self.assertEqual(diagnosis.state, ACTIVE)
            self.assertTrue(diagnosis.identity_verified)
            self.assertEqual(diagnosis.kind, MAINTENANCE_KIND)
            self.assertEqual(diagnosis.pid, os.getpid())
            self.assertEqual(diagnosis.process_start, process_start_ticks(os.getpid()))

    def test_active_owner_of_arbitrary_age(self):
        # Age is context only: a 3-hour-old lock with a live owner is active.
        with serving_lock(self.bundle, command="serve"):
            path = lock_path(self.bundle)
            stamp = time.time() - 3 * 3600
            os.utime(path, (stamp, stamp))
            diagnosis = diagnose_lock(self.bundle)
            self.assertEqual(diagnosis.state, ACTIVE)
            self.assertTrue(diagnosis.identity_verified)
            self.assertEqual(diagnosis.pid, os.getpid())
            self.assertGreater(diagnosis.age_seconds, 2 * 3600)
            with self.assertRaises(MaintenanceLockError):
                with maintenance_lock(self.bundle):
                    pass

    def test_stale_dead_pid_same_host(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, STALE)
        self.assertFalse(diagnosis.identity_verified)
        self.assertIn("release-lock", diagnosis.recommended_action)
        # Stale still blocks acquisition (never removed automatically).
        with self.assertRaises(MaintenanceLockError):
            with maintenance_lock(self.bundle):
                pass

    def test_stale_pid_reuse_distinguished_from_owner(self):
        # The recorded PID exists but belongs to a different process:
        # the original owner is confirmed gone (not active-by-PID-confusion).
        write_lock(
            self.bundle,
            lock_payload(kind=SERVING_KIND, process_start=(process_start_ticks(os.getpid()) or 0) + 12345),
        )
        self.assertEqual(diagnose_lock(self.bundle).state, STALE)

    def test_unknown_other_host(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, host="compute-node-7"))
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNKNOWN)
        self.assertIn("cannot be verified", diagnosis.detail)
        self.assertIn("i-have-verified-idle", diagnosis.recommended_action)

    def test_unknown_legacy_payload_with_live_pid(self):
        # Pre-RAG-05 payload: no kind, no namespace/boot identity, no
        # process-start; a live PID here cannot be attributed to the
        # original owner.
        write_lock(
            self.bundle,
            lock_payload(
                host=HOSTNAME,
                process_start=None,
                include_identity=False,
                extra={"kind": None},
            ),
        )
        self.assertEqual(diagnose_lock(self.bundle).state, UNKNOWN)

    def test_unknown_payload_without_process_start_identity(self):
        # Modern payload (namespace identity recorded) whose PID is live but
        # carries no process-start identity: PID reuse cannot be excluded.
        write_lock(
            self.bundle,
            lock_payload(host=HOSTNAME, process_start=None),
        )
        self.assertEqual(diagnose_lock(self.bundle).state, UNKNOWN)

    def test_unknown_malformed_payload(self):
        path = lock_path(self.bundle)
        path.write_text("not json {{{")
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNKNOWN)
        self.assertIn("unreadable", diagnosis.detail)

    def test_unknown_missing_pid(self):
        write_lock(self.bundle, {"kind": SERVING_KIND, "host": HOSTNAME, "command": "serve"})
        self.assertEqual(diagnose_lock(self.bundle).state, UNKNOWN)

    def test_diagnostics_never_mutate(self):
        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, host="otherhost"))
        stat_before = lock_path(self.bundle).stat()
        time.sleep(0.01)
        for _ in range(3):
            diagnose_lock(self.bundle)
        stat_after = lock_path(self.bundle).stat()
        self.assertEqual(lock_path(self.bundle).read_bytes(), raw)
        self.assertEqual((stat_before.st_mtime_ns, stat_before.st_ino),
                         (stat_after.st_mtime_ns, stat_after.st_ino))
        # ...and no coordination file or other artifact appears
        self.assertEqual(
            sorted(p.name for p in self.bundle.iterdir() if p.name.startswith(".")),
            [".haai-maintenance.lock"],
        )

    def test_check_lock_cli_and_json_consistency(self):
        result = run_cli("check-lock", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0)
        self.assertIn("state      : unlocked", result.stdout)

        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        human = run_cli("check-lock", "--bundle", str(self.bundle))
        machine = run_cli("check-lock", "--bundle", str(self.bundle), "--json")
        self.assertEqual(human.returncode, 0)
        self.assertEqual(machine.returncode, 0)
        self.assertIn("state      : stale", human.stdout)
        structured = json.loads(machine.stdout)
        self.assertEqual(structured["lock"]["state"], STALE)
        self.assertEqual(structured["lock"]["holder"]["kind"], SERVING_KIND)
        self.assertEqual(structured["lock"]["holder"]["pid"], 9999999)
        for field in ("detail", "recommended_action", "identity_verified", "age_seconds"):
            self.assertIn(field, structured["lock"])
        self.assertIn("stale", human.stdout.lower())
        self.assertIn("release-lock", human.stdout)
        self.assertIn("release-lock", structured["lock"]["recommended_action"])

    def test_status_integrates_diagnosis(self):
        report = status(self.bundle)
        self.assertEqual(report.lock_state, UNLOCKED)
        self.assertFalse(report.lock_held)

        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        report = status(self.bundle)
        self.assertEqual(report.lock_state, STALE)
        self.assertTrue(report.lock_held)
        self.assertEqual(report.lock_action, diagnose_lock(self.bundle).recommended_action)
        structured = report.to_dict()
        self.assertEqual(structured["lock"]["state"], STALE)
        self.assertEqual(structured["lock"]["holder"]["pid"], 9999999)

        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertIn("HELD — STALE", result.stdout)
        self.assertIn("release-lock", result.stdout)

        # An old lock is never hidden from status.
        write_lock(self.bundle, lock_payload(kind=MAINTENANCE_KIND, pid=9999999), age_seconds=2 * 3600)
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertIn("HELD — STALE", result.stdout)


class NoAutomaticRecoveryTests(unittest.TestCase):
    """RAG-LOCK-DESIGN §3.2: any existing lock blocks, regardless of anything."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def test_aged_maintenance_lock_blocks_all_operations(self):
        write_lock(self.bundle, lock_payload(kind=MAINTENANCE_KIND, host="oldhost"),
                   age_seconds=5 * 3600)
        with self.assertRaises(MaintenanceLockError):
            sync(self.bundle)
        for command in ("rebuild", "build"):
            result = run_cli(command, "--bundle", str(self.bundle), timeout=180)
            self.assertEqual(result.returncode, 1, result.stderr)
        result = run_cli("serve", "--bundle", str(self.bundle), timeout=180)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(lock_path(self.bundle).exists())

    def test_confirmed_dead_and_unknown_locks_block_everything(self):
        for label, payload in (
            ("stale-dead-pid", lock_payload(kind=SERVING_KIND, pid=9999999)),
            ("unknown-other-host", lock_payload(kind=SERVING_KIND, host="compute-7")),
            ("malformed", None),
        ):
            with self.subTest(label):
                path = lock_path(self.bundle)
                if payload is None:
                    path.write_text("{broken")
                else:
                    path.write_text(json.dumps(payload))
                with self.assertRaises(MaintenanceLockError):
                    sync(self.bundle)
                result = run_cli("serve", "--bundle", str(self.bundle), timeout=180)
                self.assertEqual(result.returncode, 1)
                self.assertTrue(path.exists())

    def test_normal_release_only_removes_own_lock(self):
        # An operation's normal exit must never remove a lock whose payload
        # is not its own (e.g. replaced by another holder in the meantime).
        from haai_rag.locks import _release

        foreign = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, host="otherhost"))
        our_payload = json.dumps(
            lock_payload(kind=MAINTENANCE_KIND, command="sync")
        ).encode("utf-8")
        _release(lock_path(self.bundle), our_payload)
        self.assertEqual(lock_path(self.bundle).read_bytes(), foreign)


class ReleaseLockTests(unittest.TestCase):
    """RAG-LOCK-DESIGN §5.2: explicit administrator recovery."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def _state_snapshot(self) -> dict:
        return {
            "manifest": (self.bundle / "manifest.json").read_bytes(),
            "docs": sorted(
                p.relative_to(self.bundle).as_posix()
                for p in (self.bundle / "docs").rglob("*")
            ),
            "storage_files": sorted(
                p.relative_to(self.bundle / "chroma_data").as_posix()
                for p in (self.bundle / "chroma_data").rglob("*")
            ),
            "config": (self.bundle / "config.yaml").read_bytes(),
        }

    def test_release_unlocked_is_a_no_op(self):
        result = run_cli("release-lock", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0)
        self.assertIn("nothing to release", result.stdout)

    def test_release_stale_requires_confirmation(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        # No --yes, no interactive answer (stdin closed) -> aborted, kept.
        result = run_cli("release-lock", "--bundle", str(self.bundle), stdin="")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(lock_path(self.bundle).exists())
        # Interactive 'y' releases.
        result = run_cli("release-lock", "--bundle", str(self.bundle), stdin="y\n")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_release_stale_leaves_knowledge_state_untouched(self):
        before = self._state_snapshot()
        write_lock(self.bundle, lock_payload(kind=MAINTENANCE_KIND, pid=9999999))
        result = run_cli(
            "release-lock", "--bundle", str(self.bundle), "--yes", timeout=180
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())
        self.assertEqual(self._state_snapshot(), before)
        self.assertIn("were not touched", result.stdout)
        self.assertIn("knowledge state:", result.stdout)
        # After recovery the bundle is usable again.
        report = sync(self.bundle)
        self.assertEqual((report.added, report.modified, report.deleted), ([], [], []))

    def test_release_unknown_requires_explicit_idle_assertion(self):
        write_lock(self.bundle, lock_payload(kind=SERVING_KIND, host="compute-node-7"))
        result = run_cli("release-lock", "--bundle", str(self.bundle), "--yes", stdin="")
        self.assertEqual(result.returncode, 1)
        self.assertIn("i-have-verified-idle", result.stdout)
        self.assertTrue(lock_path(self.bundle).exists())

        result = run_cli(
            "release-lock", "--bundle", str(self.bundle),
            "--yes", "--i-have-verified-idle", timeout=180,
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_release_refuses_changed_lock(self):
        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        # The lock is replaced after diagnosis (a new owner may have
        # acquired it): the release against the old bytes must be refused.
        write_lock(self.bundle, lock_payload(kind=MAINTENANCE_KIND, pid=1234, command="sync"))
        result = perform_lock_release(self.bundle, expected_raw=raw, authorized_state=STALE)
        self.assertEqual(result.outcome, REFUSED)
        self.assertIn("changed", result.detail)
        self.assertTrue(lock_path(self.bundle).exists())

    def test_release_cannot_remove_newly_acquired_lock(self):
        # A diagnosis is not an authorization token: after a legitimate
        # recovery, a new owner acquires the lock; replaying the old release
        # (stale expected bytes) must refuse instead of removing it.
        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        first = perform_lock_release(self.bundle, expected_raw=raw, authorized_state=STALE)
        self.assertEqual(first.outcome, RELEASED)

        with maintenance_lock(self.bundle, command="sync"):
            replay = perform_lock_release(self.bundle, expected_raw=raw, authorized_state=STALE)
            self.assertEqual(replay.outcome, REFUSED, replay.detail)
            self.assertTrue(lock_path(self.bundle).exists())
        self.assertFalse(lock_path(self.bundle).exists())

    def test_concurrent_release_attempts_cannot_both_remove(self):
        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        outcomes: list[str] = []
        barrier = threading.Barrier(2)

        def attempt():
            barrier.wait()
            outcomes.append(
                perform_lock_release(
                    self.bundle, expected_raw=raw, authorized_state=STALE
                ).outcome
            )

        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count(RELEASED), 1, outcomes)
        # The serialized loser is either refused outright or finds the lock
        # already gone — never a second removal.
        self.assertTrue(set(outcomes) & {REFUSED, ALREADY_RELEASED}, outcomes)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_release_after_concurrent_removal_reports_already_released(self):
        raw = write_lock(self.bundle, lock_payload(kind=SERVING_KIND, pid=9999999))
        first = perform_lock_release(self.bundle, expected_raw=raw, authorized_state=STALE)
        self.assertEqual(first.outcome, RELEASED)
        second = perform_lock_release(self.bundle, expected_raw=raw, authorized_state=STALE)
        self.assertEqual(second.outcome, ALREADY_RELEASED)

    def test_release_active_lock_refused_even_with_all_flags(self):
        with maintenance_lock(self.bundle, command="sync"):
            result = run_cli(
                "release-lock", "--bundle", str(self.bundle),
                "--yes", "--i-have-verified-idle", timeout=180,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("live", result.stderr)
            self.assertTrue(lock_path(self.bundle).exists())


class LiveServiceLockTests(unittest.TestCase):
    """Design §2.2/§6: the live MCP service, its lock and its reporting."""

    @classmethod
    def _start_server(cls, bundle: Path, port: int):
        server = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(bundle),
             "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise AssertionError(server.stdout.read())
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    return server
            except OSError:
                time.sleep(0.3)
        raise AssertionError("server did not become ready")

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("cluster_alpha")
        build(cls.bundle)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.server = cls._start_server(cls.bundle, cls.port)

    @classmethod
    def tearDownClass(cls):
        if cls.server.poll() is None:
            cls.server.terminate()
            cls.server.communicate(timeout=30)

    def test_live_service_diagnosed_active_and_blocks_maintenance(self):
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, ACTIVE)
        self.assertEqual(diagnosis.kind, SERVING_KIND)
        self.assertEqual(diagnosis.pid, self.server.pid)
        self.assertTrue(diagnosis.identity_verified)

        # CLI confirms and refuses release of the live owner.
        result = run_cli("check-lock", "--bundle", str(self.bundle))
        self.assertIn("state      : active", result.stdout)
        release = run_cli(
            "release-lock", "--bundle", str(self.bundle),
            "--yes", "--i-have-verified-idle", timeout=180,
        )
        self.assertEqual(release.returncode, 1)
        self.assertTrue(lock_path(self.bundle).exists())

        # Maintenance is excluded while the service is live.
        for command in ("sync", "rebuild", "adopt", "build"):
            result = run_cli(command, "--bundle", str(self.bundle), timeout=180)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("check-lock", result.stderr)

        # Retrieval keeps working throughout.
        search = run_cli("search", "--bundle", str(self.bundle), "GPU nodes", timeout=180)
        self.assertEqual(search.returncode, 0)

    def test_graceful_shutdown_releases_and_restart_works(self):
        # Runs before test_live_service_* alphabetically: stop the class
        # server, verify the release, restart it, and hand it back to the
        # class so the remaining test runs against a live service again.
        self.server.terminate()
        output, _ = self.server.communicate(timeout=30)
        self.assertEqual(self.server.returncode, 0)
        self.assertIn("service stopped; serving lock released", output)
        self.assertIn("lock      : acquired", output)
        self.assertEqual(diagnose_lock(self.bundle).state, UNLOCKED)

        type(self).server = self._start_server(self.bundle, self.port)
        self.assertEqual(diagnose_lock(self.bundle).state, ACTIVE)
        search = run_cli("search", "--bundle", str(self.bundle), "walltime", timeout=180)
        self.assertEqual(search.returncode, 0)


class IndependentInstancesAndReportingTests(unittest.TestCase):
    """Design §2.1/§6: per-instance locks and lifecycle reporting."""

    def setUp(self):
        self.alpha = copy_fixture("cluster_alpha")
        self.beta = copy_fixture("cluster_beta")
        build(self.alpha)
        build(self.beta)

    def test_locks_are_independent(self):
        with serving_lock(self.alpha):
            with serving_lock(self.beta):
                self.assertEqual(diagnose_lock(self.alpha).state, ACTIVE)
                self.assertEqual(diagnose_lock(self.beta).state, ACTIVE)
            sync(self.beta)
            with self.assertRaises(MaintenanceLockError):
                sync(self.alpha)
        sync(self.alpha)

    def test_release_on_one_instance_leaves_the_other(self):
        beta_raw = write_lock(self.beta, lock_payload(kind=SERVING_KIND, pid=9999999))
        write_lock(self.alpha, lock_payload(kind=SERVING_KIND, pid=9999999))
        result = run_cli("release-lock", "--bundle", str(self.alpha), "--yes", timeout=180)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.alpha).exists())
        self.assertEqual(lock_path(self.beta).read_bytes(), beta_raw)

    def test_maintenance_reports_lock_lifecycle(self):
        result = run_cli("sync", "--bundle", str(self.alpha), timeout=180)
        self.assertEqual(result.returncode, 0)
        self.assertIn("lock              : acquired and released normally", result.stdout)
        result = run_cli("rebuild", "--bundle", str(self.alpha), timeout=180)
        self.assertEqual(result.returncode, 0)
        self.assertIn("acquired and released normally", result.stdout)

    def test_lock_conflict_messages_guide_the_administrator(self):
        write_lock(self.beta, lock_payload(kind=SERVING_KIND, pid=9999999))
        result = run_cli("sync", "--bundle", str(self.beta), timeout=180)
        self.assertEqual(result.returncode, 1)
        self.assertIn("error:", result.stderr)
        self.assertIn("check-lock", result.stderr)
        self.assertIn("release-lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_lock_tools_are_never_mcp_tools(self):
        # The MCP tool surface stays exactly retrieve_docs: lock inspection
        # and recovery are administrator-side only.
        from haai_rag.config import load_config as _load
        from haai_rag.retrieve import Retriever
        from haai_rag.serve import build_mcp_server

        server = build_mcp_server(_load(self.alpha), Retriever(self.alpha))
        tool_names = sorted(server._tool_manager._tools)
        self.assertEqual(tool_names, ["retrieve_docs"])


if __name__ == "__main__":
    unittest.main()
