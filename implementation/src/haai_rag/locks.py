"""Per-instance maintenance lock (RAG-DESIGN.md §8.2, RAG-03 task O4).

All mutating operations (build/sync/rebuild) hold an exclusive lock file
inside the bundle while they run, preventing overlapping maintenance on the
same instance. Separate bundles lock separate files, so instances are
isolated. The lock is deliberately lockfile-based (O_CREAT|O_EXCL) rather
than flock: maintenance may run on the login pod or inside a Slurm job on a
compute node, and PID namespaces differ between those hosts, so a recorded
holder identity plus a staleness threshold is the portable coordination
mechanism for the PoC.

RAG-05's server must call :func:`is_locked` (or hold the lock context) to
enforce stop-before-maintenance and to refuse serving during maintenance.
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


def lock_path(bundle_dir: str | Path) -> Path:
    return Path(bundle_dir) / LOCK_FILENAME


def read_lock(bundle_dir: str | Path) -> dict[str, Any] | None:
    """Return the recorded holder of a live lock, or None if not locked.

    A lock whose file is older than ``stale_after`` is treated as stale
    (abandoned by a crashed job) and reported as not locking the instance.
    """

    path = lock_path(bundle_dir)
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return None
    if age > STALE_AFTER_SECONDS:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"host": "unknown", "pid": None, "started": None, "command": "?"}


def is_locked(bundle_dir: str | Path) -> bool:
    """Whether a live maintenance lock holds this instance (RAG-05 boundary)."""

    return read_lock(bundle_dir) is not None


def _write_lock(path: Path, command: str) -> bytes:
    payload = json.dumps(
        {
            "host": socket.gethostname(),
            "pid": os.getpid(),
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


@contextmanager
def maintenance_lock(
    bundle_dir: str | Path,
    *,
    command: str = "maintenance",
    stale_after: float = STALE_AFTER_SECONDS,
) -> Iterator[dict[str, Any]]:
    """Acquire the bundle's maintenance lock for the duration of the block.

    Raises MaintenanceLockError (a HaaiRagError) if a fresh lock from another
    operation holds the instance. Stale locks (older than ``stale_after``,
    e.g. left by a killed job) are broken with a recorded warning.
    """

    bundle = Path(bundle_dir)
    path = lock_path(bundle)
    broken_stale = False
    payload: bytes | None = None
    for attempt in range(2):
        try:
            payload = _write_lock(path, command)
            break
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
                holder = path.read_text(encoding="utf-8")
            except OSError:
                age = 0.0
                holder = "?"
            if age <= stale_after:
                raise MaintenanceLockError(
                    f"maintenance already in progress on {bundle} "
                    f"(lock {path}, holder: {holder}); if no maintenance is "
                    f"actually running, remove the stale lock file manually"
                ) from None
            try:
                path.unlink()
                broken_stale = True
            except OSError as exc:
                raise MaintenanceLockError(
                    f"cannot break stale maintenance lock {path}: {exc}"
                ) from exc
    if payload is None:  # pragma: no cover - second attempt exhausted
        raise MaintenanceLockError(f"could not acquire maintenance lock {path}")
    try:
        yield {
            "host": socket.gethostname(),
            "pid": os.getpid(),
            "command": command,
            "broke_stale_lock": broken_stale,
        }
    finally:
        try:
            if path.read_bytes() == payload:
                path.unlink()
        except OSError:
            pass
