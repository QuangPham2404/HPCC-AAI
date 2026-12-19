"""RAG-05 lock-management safety follow-up tests.

Deterministic regression coverage for the two safety corrections:

1. Administrator confirmation is bound to the exact lock snapshot that was
   inspected and displayed: the snapshot (bytes + diagnosis) is taken before
   any confirmation, and a lock that changes while the confirmation is
   pending — or between confirmation and removal — is refused. Recovery
   authorization is revalidated immediately before removal (a Stale-authorized
   release does not remove a lock that now diagnoses as Unknown).
2. Process identity verification records and checks the PID namespace and
   boot identity alongside hostname, PID and process start time: same
   hostname with a different PID namespace (recreated pod, another
   container), a changed boot identity (node reboot), legacy payloads with
   insufficient metadata and PID reuse all classify conservatively.

The release-lock tests exercise the actual CLI execution path (subprocesses,
including an interactive confirmation with the lock swapped while the prompt
is pending), not only the underlying recovery function.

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
    read_lock_snapshot,
)
from haai_rag.locks import (
    current_boot_id,
    current_pid_ns,
    lock_path,
    process_start_ticks,
    SERVING_KIND,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOSTNAME = socket.gethostname()
PYTHON = sys.executable


def copy_fixture(name: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix="rag05safe-")) / name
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


def lock_payload(
    kind: str = SERVING_KIND,
    host: str | None = None,
    pid: int = 9999999,
    process_start: int | None = 1,
    pid_ns: int | None = None,
    boot_id: str | None = None,
    include_identity: bool = True,
    command: str = "serve",
) -> dict:
    payload = {
        "kind": kind,
        "host": host if host is not None else HOSTNAME,
        "pid": pid,
        "process_start": process_start,
        "started": "2026-12-19T00:00:00+00:00",
        "command": command,
    }
    if include_identity:
        payload["pid_ns"] = pid_ns if pid_ns is not None else current_pid_ns()
        payload["boot_id"] = boot_id if boot_id is not None else current_boot_id()
    return payload


def write_lock(bundle: Path, payload: dict) -> bytes:
    path = lock_path(bundle)
    path.write_text(json.dumps(payload))
    return path.read_bytes()


class SnapshotBindingTests(unittest.TestCase):
    """Confirmation is bound to the inspected snapshot; changes are refused."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def test_snapshot_diagnosis_matches_returned_bytes(self):
        raw = write_lock(self.bundle, lock_payload())
        snapshot_raw, diagnosis = read_lock_snapshot(self.bundle)
        self.assertEqual(snapshot_raw, raw)
        self.assertEqual(diagnosis.state, STALE)
        self.assertEqual(diagnosis.pid, 9999999)

    def test_release_refuses_lock_replaced_during_pending_confirmation(self):
        # Actual CLI path: the diagnosis is displayed and the process waits
        # at the interactive prompt; the lock is swapped before the
        # administrator answers; the confirmed 'y' must not release the
        # replacement lock.
        original = write_lock(self.bundle, lock_payload())
        replacement = json.dumps(
            lock_payload(pid=4242, command="sync", kind="maintenance")
        )
        process = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "release-lock", "--bundle", str(self.bundle)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(3.0)  # diagnosis displayed; waiting at the prompt
            self.assertIsNone(process.poll(), "release-lock exited before input")
            lock_path(self.bundle).write_text(replacement)
            out, err = process.communicate(input="y\n", timeout=120)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        self.assertEqual(process.returncode, 1)
        self.assertIn("changed since the administrator confirmed", err)
        self.assertEqual(lock_path(self.bundle).read_text(), replacement)
        self.assertNotEqual(lock_path(self.bundle).read_text(), original)

    def test_release_refuses_lock_removed_and_reacquired_during_confirmation(self):
        # Same CLI path, but the displayed lock is replaced by a payload
        # with a *different owner identity* (new namespace, pid, start).
        write_lock(self.bundle, lock_payload())
        replacement = json.dumps(
            lock_payload(
                pid=os.getpid(),
                process_start=process_start_ticks(os.getpid()),
                pid_ns=current_pid_ns(),
                boot_id=current_boot_id(),
            )
        )
        process = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "release-lock", "--bundle", str(self.bundle)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(3.0)
            self.assertIsNone(process.poll())
            lock_path(self.bundle).write_text(replacement)
            out, err = process.communicate(input="y\n", timeout=120)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        self.assertEqual(process.returncode, 1)
        self.assertIn("refused", err)
        self.assertEqual(lock_path(self.bundle).read_text(), replacement)

    def test_release_reports_lock_vanished_during_confirmation(self):
        # The displayed lock is released by its (recovered) owner while the
        # prompt is pending and nothing is reacquired: nothing to remove.
        write_lock(self.bundle, lock_payload())
        process = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "release-lock", "--bundle", str(self.bundle)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(3.0)
            self.assertIsNone(process.poll())
            lock_path(self.bundle).unlink()
            out, err = process.communicate(input="y\n", timeout=120)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        self.assertEqual(process.returncode, 0)
        self.assertIn("no longer present", out)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_state_revalidation_refuses_stale_authorized_unknown_now(self):
        # Identical bytes, but the current diagnosis no longer matches the
        # authorized one: a recovery confirmed for a Stale lock must refuse
        # when the same lock now diagnoses as Unknown (e.g. its namespace
        # identity stopped matching — pod recreation).
        raw = write_lock(self.bundle, lock_payload(pid_ns=current_pid_ns() + 5))
        self.assertEqual(read_lock_snapshot(self.bundle)[1].state, UNKNOWN)
        result = perform_lock_release(
            self.bundle, expected_raw=raw, authorized_state=STALE
        )
        self.assertEqual(result.outcome, REFUSED)
        self.assertIn("renewed verification", result.detail)
        self.assertTrue(lock_path(self.bundle).exists())

    def test_state_revalidation_allows_unknown_authorized_stale_now(self):
        # The verification requirement decreased (Unknown -> Stale for the
        # same bytes): the administrator's stronger verification still
        # authorizes the release.
        raw = write_lock(self.bundle, lock_payload())
        self.assertEqual(read_lock_snapshot(self.bundle)[1].state, STALE)
        result = perform_lock_release(
            self.bundle, expected_raw=raw, authorized_state=UNKNOWN
        )
        self.assertEqual(result.outcome, RELEASED)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_invalid_authorization_is_refused(self):
        raw = write_lock(self.bundle, lock_payload())
        for authorized in (ACTIVE, UNLOCKED, "bogus"):
            with self.subTest(authorized):
                result = perform_lock_release(
                    self.bundle, expected_raw=raw, authorized_state=authorized
                )
                self.assertEqual(result.outcome, REFUSED)
                self.assertTrue(lock_path(self.bundle).exists())
        lock_path(self.bundle).unlink()

    def test_concurrent_recovery_cannot_remove_newly_acquired_lock(self):
        # Two recoveries confirmed against the same snapshot race with a
        # third party that legitimately removes the stale lock and acquires
        # a new one through the real acquisition path (unlink + O_EXCL):
        # the replacement lock must survive every recovery attempt.
        import os as _os

        raw = write_lock(self.bundle, lock_payload())
        new_payload = json.dumps(lock_payload(pid=777, command="serve")).encode()
        outcomes: list[str] = []
        released_pids: list = []
        start = threading.Barrier(3)

        def recover():
            start.wait()
            result = perform_lock_release(
                self.bundle, expected_raw=raw, authorized_state=STALE
            )
            outcomes.append(result.outcome)
            if result.outcome == RELEASED:
                released_pids.append(result.diagnosis.pid)

        def interfere():
            start.wait()
            # legitimate sequence: old lock gone -> new owner acquires
            time.sleep(0.02)
            try:
                lock_path(self.bundle).unlink()
            except FileNotFoundError:
                pass
            fd = _os.open(
                lock_path(self.bundle), _os.O_CREAT | _os.O_EXCL | _os.O_WRONLY, 0o644
            )
            _os.write(fd, new_payload)
            _os.close(fd)

        threads = [threading.Thread(target=recover) for _ in range(2)]
        threads.append(threading.Thread(target=interfere))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # Any removal that happened was of the ORIGINAL stale lock (pid
        # 9999999) — never of the newly acquired one.
        self.assertTrue(set(released_pids) <= {9999999}, released_pids)
        self.assertTrue(set(outcomes) <= {RELEASED, REFUSED, ALREADY_RELEASED})
        self.assertLessEqual(outcomes.count(RELEASED), 1)
        # The newly acquired lock survives.
        self.assertEqual(lock_path(self.bundle).read_bytes(), new_payload)


class ProcessIdentityTests(unittest.TestCase):
    """PID-namespace and boot identity verification (design §4)."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def test_lock_payloads_record_namespace_and_boot_identity(self):
        from haai_rag.locks import maintenance_lock

        with maintenance_lock(self.bundle, command="sync"):
            raw, diagnosis = read_lock_snapshot(self.bundle)
            self.assertEqual(diagnosis.state, ACTIVE)
            self.assertEqual(diagnosis.pid_ns, current_pid_ns())
            self.assertEqual(diagnosis.boot_id, current_boot_id())
            holder = json.loads(raw.decode("utf-8"))
            self.assertIn("pid_ns", holder)
            self.assertIn("boot_id", holder)
            self.assertIn("process_start", holder)

    def test_same_hostname_different_pid_namespace_is_unknown(self):
        # A recreated pod or another container: identical hostname, distinct
        # PID namespace. The recorded PID being absent (or present) in this
        # namespace proves nothing about the original owner.
        write_lock(self.bundle, lock_payload(pid_ns=current_pid_ns() + 12345))
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNKNOWN)
        self.assertIn("different PID namespace", diagnosis.detail)
        self.assertFalse(diagnosis.identity_verified)

    def test_dead_pid_in_foreign_namespace_is_never_stale(self):
        # The recorded PID does not exist here, but the lock was taken in a
        # different PID namespace: absence in this namespace is not evidence
        # that the owner died.
        write_lock(
            self.bundle, lock_payload(pid=9999999, pid_ns=current_pid_ns() + 7)
        )
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNKNOWN)
        self.assertNotEqual(diagnosis.state, STALE)

    def test_changed_boot_identity_is_unknown(self):
        # Node reboot: PIDs and namespace inode numbers are recycled; the
        # recorded identity cannot be trusted even if it collides.
        write_lock(
            self.bundle,
            lock_payload(boot_id="00000000-0000-0000-0000-000000000000"),
        )
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, UNKNOWN)
        self.assertIn("rebooted", diagnosis.detail)

    def test_pid_reuse_with_matching_namespace_is_stale(self):
        # Same namespace and boot, PID exists but belongs to a different
        # process (start-time mismatch): the original owner is gone.
        write_lock(
            self.bundle,
            lock_payload(
                pid=os.getpid(),
                process_start=(process_start_ticks(os.getpid()) or 0) + 999,
            ),
        )
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, STALE)
        self.assertIn("reused", diagnosis.detail)

    def test_missing_identity_metadata_is_unknown(self):
        cases = {
            # no namespace/boot identity at all (legacy payload)
            "no-namespace-identity": dict(include_identity=False),
            # live PID but no process-start identity: PID reuse cannot be excluded
            "no-process-start": dict(pid=os.getpid(), process_start=None),
            "no-pid": dict(pid=None),
        }
        for label, kwargs in cases.items():
            with self.subTest(label):
                payload = lock_payload(**kwargs)
                if label == "no-pid":
                    payload.pop("pid")
                write_lock(self.bundle, payload)
                diagnosis = diagnose_lock(self.bundle)
                self.assertEqual(
                    diagnosis.state,
                    UNKNOWN,
                    f"{label} must fail closed (got {diagnosis.state})",
                )

    def test_active_requires_full_identity_match(self):
        write_lock(
            self.bundle,
            lock_payload(
                pid=os.getpid(),
                process_start=process_start_ticks(os.getpid()),
            ),
        )
        diagnosis = diagnose_lock(self.bundle)
        self.assertEqual(diagnosis.state, ACTIVE)
        self.assertTrue(diagnosis.identity_verified)

    def test_check_lock_json_includes_identity_fields(self):
        write_lock(self.bundle, lock_payload())
        result = run_cli("check-lock", "--bundle", str(self.bundle), "--json")
        self.assertEqual(result.returncode, 0)
        structured = json.loads(result.stdout)
        holder = structured["lock"]["holder"]
        self.assertEqual(structured["lock"]["state"], STALE)
        for field in ("pid_ns", "boot_id", "process_start", "host", "pid"):
            self.assertIn(field, holder)
        self.assertEqual(holder["pid_ns"], current_pid_ns())

    def test_check_lock_human_output_shows_namespace(self):
        write_lock(self.bundle, lock_payload())
        result = run_cli("check-lock", "--bundle", str(self.bundle))
        self.assertIn("namespace  : pid-ns", result.stdout)
        # legacy payload shows the missing-identity notice instead
        write_lock(self.bundle, lock_payload(include_identity=False))
        result = run_cli("check-lock", "--bundle", str(self.bundle))
        self.assertIn("namespace  : not recorded", result.stdout)


class ReleaseAuthorizationTests(unittest.TestCase):
    """Refusal of active/insufficiently verified locks; valid recovery."""

    def setUp(self):
        self.bundle = copy_fixture("cluster_alpha")
        build(self.bundle)

    def test_live_server_lock_refused_by_cli_with_all_flags(self):
        port_holder = socket.socket()
        port_holder.bind(("127.0.0.1", 0))
        port = port_holder.getsockname()[1]
        port_holder.close()
        server = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(self.bundle),
             "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise AssertionError(server.stdout.read())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        break
                except OSError:
                    time.sleep(0.3)
            self.assertEqual(diagnose_lock(self.bundle).state, ACTIVE)
            result = run_cli(
                "release-lock", "--bundle", str(self.bundle),
                "--yes", "--i-have-verified-idle", timeout=180,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("live", result.stderr)
            self.assertTrue(lock_path(self.bundle).exists())
        finally:
            if server.poll() is None:
                server.terminate()
                server.communicate(timeout=30)

    def test_unknown_lock_requires_explicit_idle_assertion_via_cli(self):
        write_lock(self.bundle, lock_payload(host="compute-node-7"))
        self.assertEqual(diagnose_lock(self.bundle).state, UNKNOWN)
        refused = run_cli(
            "release-lock", "--bundle", str(self.bundle), "--yes", stdin=""
        )
        self.assertEqual(refused.returncode, 1)
        self.assertTrue(lock_path(self.bundle).exists())
        recovered = run_cli(
            "release-lock", "--bundle", str(self.bundle),
            "--yes", "--i-have-verified-idle", timeout=180,
        )
        self.assertEqual(recovered.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())

    def test_stale_lock_recovered_via_cli(self):
        before = {
            "manifest": (self.bundle / "manifest.json").read_bytes(),
            "docs": sorted(
                p.name for p in (self.bundle / "docs").rglob("*")
            ),
        }
        write_lock(self.bundle, lock_payload())
        result = run_cli(
            "release-lock", "--bundle", str(self.bundle), "--yes", timeout=180
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())
        self.assertIn("removed the stale lock", result.stdout)
        self.assertIn("were not touched", result.stdout)
        self.assertEqual(
            (self.bundle / "manifest.json").read_bytes(), before["manifest"]
        )
        self.assertEqual(
            sorted(p.name for p in (self.bundle / "docs").rglob("*")),
            before["docs"],
        )

    def test_interactive_confirmation_still_works_when_unchanged(self):
        write_lock(self.bundle, lock_payload())
        result = run_cli(
            "release-lock", "--bundle", str(self.bundle), stdin="y\n", timeout=180
        )
        self.assertEqual(result.returncode, 0)
        self.assertFalse(lock_path(self.bundle).exists())


class LiveServiceRegressionTests(unittest.TestCase):
    """The MCP service lifecycle continues to work with the patches."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = copy_fixture("cluster_alpha")
        build(cls.bundle)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        cls.server = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(cls.bundle),
             "--port", str(cls.port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if cls.server.poll() is not None:
                raise AssertionError(cls.server.stdout.read())
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.3)

    @classmethod
    def tearDownClass(cls):
        if cls.server.poll() is None:
            cls.server.terminate()
            cls.server.communicate(timeout=30)

    def test_service_lock_reported_active_and_maintenance_excluded(self):
        raw, diagnosis = read_lock_snapshot(self.bundle)
        self.assertEqual(diagnosis.state, ACTIVE)
        self.assertEqual(diagnosis.kind, SERVING_KIND)
        self.assertEqual(diagnosis.pid, self.server.pid)
        self.assertEqual(diagnosis.pid_ns, current_pid_ns())
        result = run_cli("sync", "--bundle", str(self.bundle), timeout=180)
        self.assertEqual(result.returncode, 1)
        self.assertIn("check-lock", result.stderr)

    def test_graceful_shutdown_and_restart(self):
        # Runs before test_service_* alphabetically: stop the class server,
        # verify the release, restart it and hand it back to the class so
        # the remaining test runs against a live service again.
        self.server.terminate()
        output, _ = self.server.communicate(timeout=30)
        self.assertEqual(self.server.returncode, 0)
        self.assertIn("service stopped; serving lock released", output)
        self.assertEqual(diagnose_lock(self.bundle).state, UNLOCKED)

        restarted = subprocess.Popen(
            [PYTHON, "-m", "haai_rag", "serve", "--bundle", str(self.bundle),
             "--port", str(self.port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if restarted.poll() is not None:
                raise AssertionError(restarted.stdout.read())
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.3)
        type(self).server = restarted
        self.assertEqual(diagnose_lock(self.bundle).state, ACTIVE)
        search = run_cli(
            "search", "--bundle", str(self.bundle), "walltime", timeout=180
        )
        self.assertEqual(search.returncode, 0)


if __name__ == "__main__":
    unittest.main()
