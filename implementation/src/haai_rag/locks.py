"""Per-instance maintenance lock (RAG-DESIGN.md §8.2, RAG-03 task O4, RAG-05 O3).

All mutating operations (build/sync/rebuild/adopt) hold an exclusive lock file
inside the bundle while they run, preventing overlapping maintenance on the
same instance. RAG-05's MCP server holds the **same** lock file for its whole
service lifetime with ``kind: "serving"``, so the live service and maintenance
are mutually exclusive in both directions through one atomic mechanism
(``O_CREAT|O_EXCL`` — there is no check/acquire race, and concurrent acquire
attempts cannot overlap). Separate bundles lock separate files, so instances
are isolated.

The lock is deliberately lockfile-based rather than flock: maintenance and
serving may run on the login pod or inside Slurm jobs on compute nodes, and
PID namespaces differ between those hosts. Staleness policy differs by holder
kind:

- ``maintenance`` holders (and pre-RAG-05 payloads without a ``kind``) keep
  the original one-hour staleness threshold: maintenance runs are bounded, so
  an hour-old lock is a leftover from a killed job and is broken with a
  warning.
- ``serving`` holders are long-lived by design and are **never evicted because
  of age**. A serving lock can only be broken when its holder is provably not
  running any more (same host and the recorded PID no longer exists, or was
  reused by a different process — see :func:`holder_liveness`). Where
  liveness cannot be proven (different host, unreadable payload, legacy
  payload), operations fail closed with manual-recovery instructions.

Manual crash recovery (documented procedure): verify no process is serving the
bundle (``ps``/job queue on the recorded host), then remove the lock file
``<bundle>/.haai-maintenance.lock`` by hand.
"""

from __future__ import annotations

import json
import os
import socket
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .errors import MaintenanceLockError

LOCK_FILENAME = ".haai-maintenance.lock"
STALE_AFTER_SECONDS = 3600

MAINTENANCE_KIND = "maintenance"
SERVING_KIND = "serving"


def lock_path(bundle_dir: str | Path) -> Path:
    return Path(bundle_dir) / LOCK_FILENAME


def _proc_start_ticks(pid: int) -> int | None:
    """Linux process start time (clock ticks since boot) for liveness checks,
    or None when it cannot be read. Comparing start times defeats PID reuse:
    a recycled PID shows a different start time than the recorded holder."""

    try:
        data = Path(f"/proc/{pid}/stat").read_bytes()
        # Fields after the comm entry in parentheses restart at 'state';
        # 'starttime' is field 22 overall, i.e. index 19 after the ')'.
        return int(data[data.rindex(b")") + 2 :].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _self_start_ticks() -> int | None:
    return _proc_start_ticks(os.getpid())


def holder_liveness(holder: dict[str, Any] | None) -> str:
    """Classify whether a recorded lock holder is still running.

    Returns ``"alive"``, ``"dead"`` or ``"unknown"``. Only ``"dead"`` is ever
    a basis for breaking a serving lock, and only when the holder was recorded
    on this host (PID namespaces differ across hosts, so a /proc check against
    another host's PID would be meaningless).
    """

    if not isinstance(holder, dict):
        return "unknown"
    if holder.get("host") != socket.gethostname():
        return "unknown"
    pid = holder.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        return "unknown"
    current = _proc_start_ticks(pid)
    if current is None:
        return "dead"
    recorded = holder.get("process_start")
    if not isinstance(recorded, int):
        # PID exists on this host but the payload predates start-time
        # recording: identity cannot be confirmed.
        return "unknown"
    return "alive" if current == recorded else "dead"


def read_lock(bundle_dir: str | Path) -> dict[str, Any] | None:
    """Return the recorded holder of a live lock, or None if not locked.

    Serving locks are always live regardless of age (a long-running service
    must never be evicted because of age). Maintenance locks older than
    ``STALE_AFTER_SECONDS`` are treated as stale leftovers and reported as not
    locking the instance.
    """

    path = lock_path(bundle_dir)
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        payload = {"host": "unknown", "pid": None, "started": None, "command": "?"}
    if payload.get("kind") != SERVING_KIND and age > STALE_AFTER_SECONDS:
        return None
    return payload


def is_locked(bundle_dir: str | Path) -> bool:
    """Whether a live lock (maintenance or serving) holds this instance."""

    return read_lock(bundle_dir) is not None


def _write_lock(path: Path, command: str, kind: str) -> bytes:
    payload = json.dumps(
        {
            "kind": kind,
            "host": socket.gethostname(),
            "pid": os.getpid(),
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


def _read_holder(path: Path) -> tuple[dict[str, Any] | None, float]:
    """Best-effort read of the current lock file: (holder, age)."""

    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return None, 0.0
    try:
        return json.loads(path.read_text(encoding="utf-8")), age
    except (OSError, json.JSONDecodeError):
        return {"host": "unknown", "pid": None, "started": None, "command": "?"}, age


def _manual_recovery_hint(path: Path) -> str:
    return (
        f"if you have verified that no process is serving or maintaining this "
        f"bundle, recover manually by removing the lock file: rm {path}"
    )


def _conflict_message(
    path: Path, holder: dict[str, Any] | None, kind: str
) -> str:
    holder_desc = holder if isinstance(holder, dict) else {}
    bundle = path.parent
    other_kind = holder_desc.get("kind") or MAINTENANCE_KIND
    recorded = (
        f"kind={other_kind}, host={holder_desc.get('host')}, "
        f"pid={holder_desc.get('pid')}, started={holder_desc.get('started')}, "
        f"command={holder_desc.get('command')}"
    )
    if other_kind == SERVING_KIND and kind == MAINTENANCE_KIND:
        action = (
            f"the live MCP service holds this instance — stop it first "
            f"(Ctrl-C or SIGTERM on the 'haai-rag serve' process)"
        )
    elif other_kind == SERVING_KIND and kind == SERVING_KIND:
        action = (
            f"another MCP service already serves {bundle} — stop it first "
            f"(Ctrl-C or SIGTERM) before starting a new one"
        )
    elif kind == SERVING_KIND:
        action = (
            f"maintenance is in progress on {bundle} — wait for it to "
            f"finish, then start the service again"
        )
    else:
        return (
            f"maintenance already in progress on {bundle} "
            f"(lock {path}, holder: {holder}); if no maintenance is "
            f"actually running, remove the stale lock file manually"
        )
    return (
        f"cannot acquire the bundle lock {path} for {kind} (holder: {recorded}); "
        f"{action}; {_manual_recovery_hint(path)}"
    )


@contextmanager
def maintenance_lock(
    bundle_dir: str | Path,
    *,
    command: str = "maintenance",
    stale_after: float = STALE_AFTER_SECONDS,
) -> Iterator[dict[str, Any]]:
    """Acquire the bundle's maintenance lock for the duration of the block.

    Raises MaintenanceLockError (a HaaiRagError) if a fresh maintenance lock
    from another operation holds the instance, or if the live MCP service
    holds it (serving locks are never broken because of age). Stale
    maintenance locks (older than ``stale_after``, e.g. left by a killed job)
    are broken with a recorded warning. A serving lock whose holder is
    provably dead (same host, recorded PID gone or reused) is likewise broken
    with a warning; otherwise serving holders fail closed.
    """

    bundle = Path(bundle_dir)
    path = lock_path(bundle)
    broken_stale = False
    payload: bytes | None = None
    for _attempt in range(2):
        try:
            payload = _write_lock(path, command, MAINTENANCE_KIND)
            break
        except FileExistsError:
            holder, age = _read_holder(path)
            if holder is None:
                continue
            holder_kind = holder.get("kind") or MAINTENANCE_KIND
            if holder_kind == SERVING_KIND:
                liveness = holder_liveness(holder)
                if liveness == "dead":
                    _break(path, holder)
                    broken_stale = True
                    continue
                raise MaintenanceLockError(_conflict_message(path, holder, "maintenance")) from None
            if age <= stale_after:
                raise MaintenanceLockError(_conflict_message(path, holder, "maintenance")) from None
            _break(path, holder)
            broken_stale = True
    if payload is None:  # pragma: no cover - second attempt exhausted
        raise MaintenanceLockError(f"could not acquire maintenance lock {path}")
    try:
        yield {
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "command": command,
            "kind": MAINTENANCE_KIND,
            "broke_stale_lock": broken_stale,
        }
    finally:
        _release(path, payload)


@contextmanager
def serving_lock(
    bundle_dir: str | Path,
    *,
    command: str = "serve",
) -> Iterator[dict[str, Any]]:
    """Acquire the bundle lock as the live MCP service (RAG-05 O3).

    The lock is acquired atomically (``O_CREAT|O_EXCL``), eliminating the
    check/acquire race, and held for the whole service lifetime: concurrent
    same-bundle serving and every mutating command (build/sync/rebuild/adopt)
    are refused while it is held, in both directions. Serving locks are never
    broken because of age; only a provably-dead holder (same host, PID gone or
    reused) or a stale maintenance leftover (older than one hour) is broken,
    with a warning. The lock is released on normal exit, on failure and on
    startup errors; a hard crash (SIGKILL, host loss) leaves the lock in place
    for manual or provably-dead recovery.
    """

    bundle = Path(bundle_dir)
    path = lock_path(bundle)
    broken_stale = False
    payload: bytes | None = None
    for _attempt in range(2):
        try:
            payload = _write_lock(path, command, SERVING_KIND)
            break
        except FileExistsError:
            holder, age = _read_holder(path)
            if holder is None:
                continue
            holder_kind = holder.get("kind") or MAINTENANCE_KIND
            if holder_kind == SERVING_KIND:
                if holder_liveness(holder) == "dead":
                    _break(path, holder)
                    broken_stale = True
                    continue
                raise MaintenanceLockError(_conflict_message(path, holder, "serving")) from None
            if age > STALE_AFTER_SECONDS:
                _break(path, holder)
                broken_stale = True
                continue
            raise MaintenanceLockError(_conflict_message(path, holder, "serving")) from None
    if payload is None:  # pragma: no cover - second attempt exhausted
        raise MaintenanceLockError(f"could not acquire serving lock {path}")
    try:
        yield {
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "command": command,
            "kind": SERVING_KIND,
            "broke_stale_lock": broken_stale,
        }
    finally:
        _release(path, payload)


def _break(path: Path, holder: dict[str, Any] | None) -> None:
    try:
        path.unlink()
    except OSError as exc:
        raise MaintenanceLockError(
            f"cannot break stale maintenance lock {path}: {exc}"
        ) from exc


def _release(path: Path, payload: bytes) -> None:
    """Remove the lock only if it is still ours (never another holder's)."""

    try:
        if path.read_bytes() == payload:
            path.unlink()
    except OSError:
        pass
