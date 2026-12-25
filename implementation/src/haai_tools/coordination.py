"""Process-independent admission, execution lifetime and maintenance locks
(TOOLS-DESIGN.md §6.2).

Files in the instance's ``.haai-tools/`` directory:

- ``state.lock`` — protects the registry and ``executions.json``. Held only
  for one read or one small write, never while a tool runs or drains.
- ``maintenance.lock`` — serializes administrator mutations. Released while a
  withdrawal waits, so other tools can still be maintained.
- ``service.lock`` — held by the one process that may execute this bundle's
  tools, so its limits cannot be multiplied. Its text only describes the holder.
- ``executions.json`` — the executions admitted right now. Records exist only
  between admission and verified completion; there is no call history.

**Linearization point.** Admission reads the registry and records the
execution under the exclusive state lock; withdrawal marks the tool
``withdrawing`` under the same lock. Each admission therefore either precedes
the closed gate, and is waited for, or is refused.

**Lifetime.** A released lock does not prove that processes stopped. A record
disappears only when its owner released it after cleanup, or when the owner is
provably dead *and* no process of that execution exists. Both can be checked
only on the owner's own host (same boot and PID namespace); elsewhere the
record is *unknown* and keeps the tool closed.

Locks are native ``flock`` locks: the kernel releases them with their holder,
so there is no stale lock, no expiry and nothing to delete by hand. They are
cooperative, not a sandbox. State files are found by name through ``open`` on
every use, because NFS directory listings and negative lookups may be stale on
another host.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .config import Config
from .errors import LockError, StateError, UnavailableError
from .files import atomic_write
from .process import (
    HostIdentity, current_host, is_alive, is_scratch, new_scratch, remove_scratch, start_time, stop_processes,
    tool_processes,
)
from .registry import PUBLISHED, WITHDRAWING, load_json_state, read_registry, require_safe

COORDINATION_FILES = ("state.lock", "maintenance.lock", "service.lock", "executions.json")
_POLL_SECONDS = 0.05
_MAX_STATE_BYTES = 1024 * 1024
_MAX_EXECUTIONS = 256
_EXPIRY_ALLOWANCE_SECONDS = 5.0
_START_ALLOWANCE_SECONDS = 2.0
_ID = re.compile(r"[0-9a-f]{32}")

ACTIVE = "active"  # the owner is alive
ORPHANED = "orphaned"  # the owner died, tool processes still run
IDLE = "idle"  # the owner died and no tool process exists
UNKNOWN = "unknown"  # owned by another host; cannot be verified here


def _lock_file(config: Config, filename: str) -> int:
    directory = config.coordination_dir
    require_safe(config, directory)
    directory.mkdir(exist_ok=True)
    path = directory / filename
    require_safe(config, path, file=True)
    try:
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    except OSError as exc:
        raise LockError(f"cannot open the coordination file {filename}: {exc.strerror}") from exc


@contextmanager
def _locked(config: Config, filename: str, operation: int, purpose: str) -> Iterator[None]:
    fd = _lock_file(config, filename)
    try:
        deadline = time.monotonic() + config.lock_wait_seconds
        while True:
            try:
                fcntl.flock(fd, operation | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockError(
                        f"another operation holds the {purpose} lock of this library; nothing was changed — "
                        f"retry later (waited limits.lock_wait_seconds = {config.lock_wait_seconds:g})"
                    ) from None
                time.sleep(_POLL_SECONDS)
        yield
    finally:
        os.close(fd)  # closing the only descriptor releases the lock


def state_lock(config: Config, *, shared: bool = False):
    return _locked(config, "state.lock", fcntl.LOCK_SH if shared else fcntl.LOCK_EX, "state")


def maintenance_lock(config: Config):
    return _locked(config, "maintenance.lock", fcntl.LOCK_EX, "maintenance")


@contextmanager
def observation_lock(config: Config) -> Iterator[None]:
    """Shared state lock that creates nothing in a never-maintained bundle."""

    if os.path.lexists(config.coordination_dir):
        with state_lock(config, shared=True):
            yield
    else:
        yield


@contextmanager
def service_guard(config: Config, details: dict[str, Any]) -> Iterator[None]:
    """Hold the bundle's exclusive right to execute tools."""

    fd = _lock_file(config, "service.lock")
    try:
        # A concurrent status probe holds the lock for an instant.
        for attempt in range(20):
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(_POLL_SECONDS)
        else:
            holder = service_holder(config) or {}
            raise LockError(
                f"another service already executes the tools of this library "
                f"(host {holder.get('hostname', 'unknown')}, PID {holder.get('pid', 'unknown')}); stop it first"
            )
        text = json.dumps({"hostname": current_host().hostname, "pid": os.getpid(), **details}).encode()
        os.ftruncate(fd, 0)
        os.pwrite(fd, text, 0)
        try:
            yield
        finally:
            os.ftruncate(fd, 0)
    finally:
        os.close(fd)


def service_holder(config: Config) -> dict[str, Any] | None:
    """Description of the process that holds the service lock right now, from
    any host; None when nobody does."""

    path = config.coordination_dir / "service.lock"
    require_safe(config, path, file=True)
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return None
        except BlockingIOError:
            pass
        try:
            data = json.loads(os.pread(fd, 4096, 0))
        except ValueError:
            data = None
        return data if isinstance(data, dict) else {}
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Execution:
    """One admitted, not yet verifiably finished execution."""

    id: str
    tool: str
    revision: str
    host: HostIdentity
    owner: tuple[int, int]
    expires_at: float  # CLOCK_BOOTTIME of the owner's host
    scratch: str
    process: tuple[int, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "revision": self.revision,
            "host": self.host.to_dict(),
            "owner": list(self.owner),
            "expires_at": self.expires_at,
            "scratch": self.scratch,
            "process": list(self.process) if self.process else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Execution":
        def identity(value: Any) -> tuple[int, int]:
            pid, started = value
            if type(pid) is not int or type(started) is not int or pid <= 0:
                raise ValueError("invalid process identity")
            return pid, started

        texts = [data["id"], data["tool"], data["revision"], *data["host"].values()]
        if not all(isinstance(item, str) for item in texts) or not _ID.fullmatch(data["id"]):
            raise ValueError("invalid field")
        if not is_scratch(data["scratch"], data["id"]):
            raise ValueError("invalid scratch location")
        process = data["process"]
        return cls(
            id=data["id"],
            tool=data["tool"],
            revision=data["revision"],
            host=HostIdentity(**data["host"]),
            owner=identity(data["owner"]),
            expires_at=float(data["expires_at"]),
            scratch=data["scratch"],
            process=None if process is None else identity(process),
        )

    @property
    def expired(self) -> bool:
        return time.clock_gettime(time.CLOCK_BOOTTIME) > self.expires_at


def _executions_path(config: Config) -> Path:
    return config.coordination_dir / "executions.json"


def read_executions(config: Config, *, create: bool = False) -> dict[str, Execution]:
    """Current records; the caller holds the state lock. Decisions must pass
    ``create``: opening with O_CREAT asks the file server, while a plain
    lookup may hit another host's stale "does not exist"."""

    path = _executions_path(config)
    require_safe(config, path, file=True)
    if create:
        os.close(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644))
    try:
        if os.stat(path).st_size == 0:
            return {}
        data = load_json_state(path, "the execution state", _MAX_STATE_BYTES)
        records = [Execution.from_dict(item) for item in data["executions"]]
    except FileNotFoundError:
        return {}
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise StateError(f"the execution state is malformed: {exc}") from exc
    return {record.id: record for record in records}


def _write_executions(config: Config, executions: dict[str, Execution]) -> None:
    data = {"version": 1, "executions": [record.to_dict() for record in executions.values()]}
    atomic_write(_executions_path(config), (json.dumps(data, indent=2) + "\n").encode())


def _discard(config: Config, ids: set[str]) -> None:
    with state_lock(config):
        executions = read_executions(config, create=True)
        if ids & set(executions):
            _write_executions(config, {key: item for key, item in executions.items() if key not in ids})


def owner_alive(record: Execution) -> bool:
    return record.host.verifiable_from(current_host()) and is_alive(*record.owner)


def classify(record: Execution) -> str:
    """State of one record as far as it can be proven from this host."""

    if not record.host.verifiable_from(current_host()):
        return UNKNOWN
    if is_alive(*record.owner):
        return ACTIVE
    # Two scans, so that a process being forked meanwhile is found. If the owner
    # died before it recorded the child, that child may still be loading its
    # program (slow on a network filesystem) and not show the marker yet.
    for pause in (0.0, 0.1 if record.process else _START_ALLOWANCE_SECONDS):
        time.sleep(pause)
        if tool_processes(record.id, record.process):
            return ORPHANED
    return IDLE


def reconcile(config: Config, tool: str | None = None) -> list[tuple[Execution, str]]:
    """Classify the records of one tool (or all), drop those proven idle and
    enforce the expired deadline of orphans, whose supervisor is gone.
    Returns what remains. Must be called without holding the state lock."""

    with state_lock(config, shared=True):
        records = [item for item in read_executions(config, create=True).values() if tool in (None, item.tool)]
    states = [(record, classify(record)) for record in records]
    for index, (record, state) in enumerate(states):
        if state == ORPHANED and record.expired:
            if stop_processes(record.id, record.process, config.cleanup_grace_seconds, ask_first=False):
                states[index] = (record, IDLE)
    idle = {record.id: record for record, state in states if state == IDLE}
    if idle:
        _discard(config, set(idle))
        for record in idle.values():
            remove_scratch(record.scratch)
    return [(record, state) for record, state in states if state != IDLE]


def assume_idle(config: Config, tool: str, hostname: str) -> int:
    """Drop the records of ``tool`` owned by ``hostname`` that cannot be
    verified from here, on the administrator's explicit word that nothing of
    them runs any more. Records verifiable here are never affected, and a
    service that still holds its lock contradicts the administrator."""

    holder = service_holder(config)
    if holder is not None and holder.get("hostname") == hostname:
        raise StateError(f"the service of this library is still running on {hostname!r}; nothing was dropped")
    with state_lock(config, shared=True):
        records = read_executions(config, create=True).values()
    ids = {
        record.id
        for record in records
        if record.tool == tool and record.host.hostname == hostname and not record.host.verifiable_from(current_host())
    }
    if ids:
        _discard(config, ids)
    return len(ids)


@dataclass
class Admission:
    """An admitted call: ``revision`` stays in place until :meth:`release`."""

    config: Config
    execution: Execution
    released: bool = False

    @property
    def revision(self) -> str:
        return self.execution.revision

    def record_process(self, pid: int) -> None:
        """Record the direct child, so its session is known after a crash."""

        started = start_time(pid)
        if started is None:
            return  # already exited; descendants still carry the marker
        with state_lock(self.config):
            executions = read_executions(self.config, create=True)
            record = executions.get(self.execution.id)
            if record is None:
                raise StateError("the execution record disappeared")
            self.execution = Execution(**{**record.__dict__, "process": (pid, started)})
            executions[record.id] = self.execution
            _write_executions(self.config, executions)

    def release(self) -> None:
        """Forget the execution. Call only after its processes are gone."""

        if not self.released:
            _discard(self.config, {self.execution.id})
            self.released = True


def admit(config: Config, tool: str) -> Admission:
    """Atomically admit one call of a published package and pin its revision.
    Verification of the pinned snapshot follows, before anything is launched."""

    with state_lock(config):
        registry = read_registry(config)
        entry = registry.get(tool) if registry else None
        if entry is None or entry.state != PUBLISHED:
            reason = "is being withdrawn" if entry is not None and entry.state == WITHDRAWING else "is not published"
            raise UnavailableError(f"the tool {reason}")
        executions = read_executions(config, create=True)
        if any(record.tool == tool and not owner_alive(record) for record in executions.values()):
            raise UnavailableError("a previous execution of the tool is not verifiably finished")
        if len(executions) >= _MAX_EXECUTIONS:
            raise UnavailableError("too many unfinished executions are recorded")
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        owner = os.getpid()
        execution_id = secrets.token_hex(16)
        record = Execution(
            id=execution_id,
            tool=tool,
            revision=str(entry.revision),
            host=current_host(),
            owner=(owner, start_time(owner) or 0),
            expires_at=now + config.max_timeout_seconds + config.cleanup_grace_seconds + _EXPIRY_ALLOWANCE_SECONDS,
            scratch=new_scratch(execution_id),
        )
        executions[record.id] = record
        _write_executions(config, executions)
    return Admission(config, record)
