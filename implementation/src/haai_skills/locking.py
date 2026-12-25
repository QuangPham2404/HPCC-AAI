"""Per-instance maintenance coordination (SKILLS-DESIGN.md §7.2).

Unlike the RAG service-lifetime lock, the Skills Library must allow
individual publication maintenance while its read-only server is running.
Coordination is therefore short-lived and kind-aware on one stable
per-instance file (``.haai-skills.lock`` in the bundle root):

- Mutating CLI operations (``refresh``, ``publish``, ``unpublish``) hold an
  **exclusive** lock for the duration of the operation.
- Read-only core access (the MCP server, ``status``) holds a **shared** lock
  for the duration of one observation, so a reader always sees a complete
  registry entry together with a complete snapshot, and a retirement never
  deletes a snapshot a reader is still reading.

The primitive is native ``fcntl.flock()`` on the lock file, verified on the
actual test filesystem (local ext4 and the PRACE NFS-backed home). Locks are
cooperative between HAAI processes, not a security sandbox or a multi-host
distributed lock. Acquisition waits in a bounded loop and then fails with an
actionable error; a normal exit, a handled failure or process death releases
the kernel-held lock automatically, so no lock file is ever "stale" and no
age-based eviction exists. The lock file itself must never be deleted: a new
file would be a different inode and would not coordinate with holders of the
old one.
"""

from __future__ import annotations

import errno
import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import Config
from .errors import LockError

_POLL_INTERVAL = 0.05


def _open_lock_file(path: Path) -> int:
    if path.parent.is_symlink():
        raise LockError("the bundle directory was replaced by a symlink; restore it or restart with the new location")
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    except OSError as exc:
        raise LockError(f"cannot open the maintenance lock file {path}: {exc}") from exc
    return fd


def _try_flock(fd: int, operation: int) -> bool:
    try:
        fcntl.flock(fd, operation | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
            return False
        raise
    return True


@contextmanager
def _flock(config: Config, operation: int, wait_seconds: float, purpose: str) -> Iterator[None]:
    path = config.lock_path
    fd = _open_lock_file(path)
    deadline = time.monotonic() + wait_seconds
    try:
        while True:
            if _try_flock(fd, operation):
                break
            if time.monotonic() >= deadline:
                raise LockError(
                    f"cannot acquire the {purpose} lock on {path} within {wait_seconds:g}s: "
                    f"another maintenance operation or reader holds this library; wait for it "
                    f"to finish and retry (limits.lock_wait_seconds / limits.read_wait_seconds "
                    f"bound the wait)"
                )
            time.sleep(_POLL_INTERVAL)
        try:
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        os.close(fd)


@contextmanager
def maintenance_lock(config: Config, *, operation: str = "maintenance") -> Iterator[None]:
    """Hold the instance's exclusive lock for one mutating operation."""

    with _flock(config, fcntl.LOCK_EX, config.lock_wait_seconds, operation):
        yield


@contextmanager
def read_lock(config: Config) -> Iterator[None]:
    """Hold the instance's shared lock for one read-only observation."""

    with _flock(config, fcntl.LOCK_SH, config.read_wait_seconds, "read"):
        yield


def lock_is_free(config: Config) -> bool:
    """Non-blocking probe used by ``status``: True when no other process
    holds any lock. Says nothing about who holds it when False."""

    path = config.lock_path
    if not path.exists():
        return True
    fd = _open_lock_file(path)
    try:
        if not _try_flock(fd, fcntl.LOCK_EX):
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        return True
    finally:
        os.close(fd)
