"""Per-instance bundle lock: atomic acquisition and normal release.

RAG-LOCK-DESIGN.md (19 December 2026) governs this module. Every protected
operation — the MCP service (`serve`) and the mutating commands
(`build`/`sync`/`rebuild`/`adopt`) — automatically acquires one exclusive
per-bundle lock file (``O_CREAT|O_EXCL``: concurrent attempts can never both
succeed, and there is no check/acquire race) and holds it for the whole
operation or service lifetime, releasing **only its own lock** (verified
byte-for-byte) on normal completion, graceful shutdown or handled failure.

There is deliberately **no expiry and no automatic stale-lock recovery**: the
existence of a lock blocks conflicting acquisition regardless of its age,
content, owner or diagnostic state — regardless of whether the holder is
known alive, provably dead or indeterminate. A leftover lock from a hard
crash stays in place until an administrator recovers it explicitly with
``haai-rag release-lock`` (see :mod:`haai_rag.lockdiag` for the read-only
diagnosis that informs that decision). Prefer temporary unavailability to
unsafe database access.

Separate bundles lock separate files, so independent RAG instances never
interact. The lock is a cooperative HAAI mechanism, not a physical restriction
on arbitrary programs accessing the storage backend.
"""

from __future__ import annotations

import json
import os
import socket
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .errors import MaintenanceLockError

LOCK_FILENAME = ".haai-maintenance.lock"

MAINTENANCE_KIND = "maintenance"
SERVING_KIND = "serving"


def lock_path(bundle_dir: str | Path) -> Path:
    return Path(bundle_dir) / LOCK_FILENAME


def current_pid_ns() -> int | None:
    """Inode number of this process's PID namespace (``/proc/self/ns/pid``),
    or None when unavailable. Lock payloads record it so diagnostics can
    prove that a recorded PID refers to *this* process namespace: hostnames
    alone are insufficient because containers and pod incarnations share a
    hostname while having distinct PID namespaces."""

    try:
        return os.stat("/proc/self/ns/pid").st_ino
    except OSError:
        return None


def current_boot_id() -> str | None:
    """Kernel boot identity (``/proc/sys/kernel/random/boot_id``), or None
    when unavailable. Recorded alongside the PID namespace so a host reboot
    (which recycles PIDs and namespace inode numbers) can never make an old
    lock's identity look verifiable again."""

    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        return None


def process_start_ticks(pid: int) -> int | None:
    """Linux process start time (clock ticks since boot), or None when it
    cannot be read. A (pid, start-time) pair uniquely identifies a process
    within one PID namespace/boot and defeats PID reuse; it is recorded in
    lock payloads so diagnostics can reliably identify the original owner."""

    try:
        data = Path(f"/proc/{pid}/stat").read_bytes()
        # Fields after the comm entry in parentheses restart at 'state';
        # 'starttime' is field 22 overall, i.e. index 19 after the ')'.
        return int(data[data.rindex(b")") + 2 :].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _self_start_ticks() -> int | None:
    return process_start_ticks(os.getpid())


def read_lock(bundle_dir: str | Path) -> dict[str, Any] | None:
    """Best-effort read of the bundle's current lock holder, or None when no
    lock file exists. Never treats a lock as absent because of age — for the
    structured diagnostic state (active/stale/unknown) use
    :func:`haai_rag.lockdiag.diagnose_lock`."""

    try:
        payload = json.loads(lock_path(bundle_dir).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError):
        return {"host": "unknown", "pid": None, "started": None, "command": "?"}
    return payload if isinstance(payload, dict) else {
        "host": "unknown", "pid": None, "started": None, "command": "?"
    }


def is_locked(bundle_dir: str | Path) -> bool:
    """Whether a lock file exists (any owner, any state, any age)."""

    return lock_path(bundle_dir).exists()


def _write_lock(path: Path, command: str, kind: str) -> bytes:
    payload = json.dumps(
        {
            "kind": kind,
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "pid_ns": current_pid_ns(),
            "boot_id": current_boot_id(),
            "process_start": _self_start_ticks(),
            "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "command": command,
        }
    ).encode("utf-8")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    return payload


def _read_holder(path: Path) -> dict[str, Any] | None:
    """Best-effort read of the current lock holder for conflict messages."""

    holder = read_lock(path.parent)
    if holder is None:
        return None
    if "kind" not in holder and "command" not in holder:
        return {"host": "unknown", "pid": None, "started": None, "command": "?",
                "note": "unreadable payload"}
    return holder


def _guidance(path: Path) -> str:
    return (
        f"diagnose the lock with 'haai-rag check-lock --bundle {path.parent}' "
        f"and, only if the owner is confirmed gone, recover explicitly with "
        f"'haai-rag release-lock --bundle {path.parent}'"
    )


def _conflict_error(path: Path, holder: dict[str, Any] | None, kind: str) -> MaintenanceLockError:
    holder = holder or {}
    bundle = path.parent
    other_kind = holder.get("kind") or MAINTENANCE_KIND
    recorded = (
        f"kind={other_kind}, host={holder.get('host')}, pid={holder.get('pid')}, "
        f"started={holder.get('started')}, command={holder.get('command')}"
    )
    if other_kind == SERVING_KIND and kind == MAINTENANCE_KIND:
        lead = (
            f"the live MCP service holds this instance (or a leftover lock "
            f"from a crashed service does) — stop the service first; if it "
            f"crashed, {_guidance(path)}"
        )
    elif other_kind == SERVING_KIND and kind == SERVING_KIND:
        lead = (
            f"another MCP service already serves {bundle} (or a leftover lock "
            f"claims it) — stop the running service first; if it crashed, "
            f"{_guidance(path)}"
        )
    elif kind == SERVING_KIND:
        lead = (
            f"maintenance is in progress on {bundle} (or a leftover lock "
            f"blocks it) — wait for it to finish; if it crashed, "
            f"{_guidance(path)}"
        )
    else:
        lead = (
            f"maintenance already in progress on {bundle} (lock {path}, "
            f"holder: {recorded}); if this is a leftover from a crashed "
            f"operation, {_guidance(path)}"
        )
    return MaintenanceLockError(
        f"cannot acquire the bundle lock {path} for {kind} (holder: {recorded}); "
        f"{lead}"
    )


def _acquire(path: Path, command: str, kind: str) -> bytes:
    """Atomically create the lock file; raise with actionable guidance when
    any lock exists (regardless of age, content or owner state)."""

    try:
        return _write_lock(path, command, kind)
    except FileExistsError:
        holder = _read_holder(path)
        raise _conflict_error(path, holder, kind) from None


def _release(path: Path, payload: bytes) -> None:
    """Remove the lock only if it is still ours (never another holder's)."""

    try:
        if path.read_bytes() == payload:
            path.unlink()
    except OSError:
        pass


@contextmanager
def maintenance_lock(
    bundle_dir: str | Path,
    *,
    command: str = "maintenance",
) -> Iterator[dict[str, Any]]:
    """Acquire the bundle's lock for one mutating operation.

    Atomic (``O_CREAT|O_EXCL``); refuses with actionable guidance when any
    lock exists — no expiry, no automatic stale-lock breaking, no
    liveness-based takeover. Released automatically on completion or handled
    failure, removing only this operation's own lock.
    """

    path = lock_path(bundle_dir)
    payload = _acquire(path, command, MAINTENANCE_KIND)
    try:
        yield {
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "command": command,
            "kind": MAINTENANCE_KIND,
        }
    finally:
        _release(path, payload)


@contextmanager
def serving_lock(
    bundle_dir: str | Path,
    *,
    command: str = "serve",
) -> Iterator[dict[str, Any]]:
    """Acquire the bundle's lock as the live MCP service (RAG-05).

    Held for the whole service lifetime; concurrent same-bundle serving and
    every mutating command are refused while it exists (both directions, one
    atomic mechanism). Released on graceful stop and on handled
    startup/runtime failures; a hard crash deliberately leaves the lock in
    place for explicit administrator recovery — nothing here ever removes a
    lock automatically.
    """

    path = lock_path(bundle_dir)
    payload = _acquire(path, command, SERVING_KIND)
    try:
        yield {
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "command": command,
            "kind": SERVING_KIND,
        }
    finally:
        _release(path, payload)
