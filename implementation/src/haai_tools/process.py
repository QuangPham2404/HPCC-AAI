"""Identity and lifetime of tool processes, from ``/proc`` only.

Every tool process is started in its own session with a marker variable naming
its execution. Descendants inherit both, so they are found after the direct
child has exited, after a descendant changed its session, and after the
service itself died. A process that deliberately leaves the session *and*
clears its environment escapes this; reviewed tools must not do that.
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import tempfile
import time
from dataclasses import asdict, dataclass
from functools import lru_cache

MARKER = "HAAI_TOOLS_EXECUTION"


@dataclass(frozen=True)
class HostIdentity:
    """Where process identifiers are meaningful: one boot of one kernel and
    one PID namespace. The host name is informative only."""

    hostname: str
    boot_id: str
    pid_namespace: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    def verifiable_from(self, other: "HostIdentity") -> bool:
        return (self.boot_id, self.pid_namespace) == (other.boot_id, other.pid_namespace)


@lru_cache(maxsize=1)
def current_host() -> HostIdentity:
    with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as handle:
        boot_id = handle.read().strip()
    return HostIdentity(socket.gethostname(), boot_id, os.readlink("/proc/self/ns/pid"))


def _stat(pid: int) -> tuple[int, int] | None:
    """(session, start time) of a live process; None when gone or a zombie."""

    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            fields = handle.read().rpartition(b")")[2].split()
    except (FileNotFoundError, ProcessLookupError):
        return None
    if fields[0] in (b"Z", b"X"):
        return None
    return int(fields[3]), int(fields[19])


def start_time(pid: int) -> int | None:
    """Kernel start time of a live process, which makes a PID unique within
    one boot; None when it is gone or a zombie."""

    found = _stat(pid)
    return found[1] if found else None


def is_alive(pid: int, started: int) -> bool:
    return start_time(pid) == started


def _belongs(pid: int, marker: bytes, session: int | None) -> bool:
    found = _stat(pid)
    if found is None:
        return False
    if session is not None and found[0] == session:
        return True
    try:
        with open(f"/proc/{pid}/environ", "rb") as handle:
            return marker in b"\0" + handle.read()
    except OSError:
        return False


def tool_processes(execution_id: str, session: tuple[int, int] | None = None) -> list[int]:
    """Live processes of one execution. ``session`` is the (pid, start time)
    of the direct child, 0 if it exited before that was known; it is ignored
    once its PID was reused."""

    leader = None
    if session is not None:
        leader = session[0] if start_time(session[0]) in (None, session[1]) else None
    marker = f"\0{MARKER}={execution_id}\0".encode()
    own = os.getpid()
    return [
        int(entry)
        for entry in os.listdir("/proc")
        if entry.isdigit() and int(entry) != own and _belongs(int(entry), marker, leader)
    ]


def signal_processes(execution_id: str, session: tuple[int, int] | None, signum: int = signal.SIGKILL) -> int:
    """Signal every live process of one execution; returns how many. The
    membership is checked again through a pidfd, so a reused PID is never hit."""

    marker = f"\0{MARKER}={execution_id}\0".encode()
    count = 0
    for pid in tool_processes(execution_id, session):
        try:
            handle = os.pidfd_open(pid)
        except OSError:
            continue
        try:
            leader = session[0] if session and start_time(session[0]) in (None, session[1]) else None
            if _belongs(pid, marker, leader):
                signal.pidfd_send_signal(handle, signum)
                count += 1
        except OSError:
            pass
        finally:
            os.close(handle)
    return count


def stop_processes(execution_id: str, session: tuple[int, int] | None, grace: float, *, ask_first: bool) -> bool:
    """End every process of one execution: SIGTERM first if ``ask_first``,
    then SIGKILL, each with a bounded wait. True when none is left."""

    for signum in (signal.SIGTERM, signal.SIGKILL) if ask_first else (signal.SIGKILL,):
        deadline = time.monotonic() + grace
        while True:
            if not tool_processes(execution_id, session):
                return True
            if time.monotonic() >= deadline:
                break
            # Repeated, because a process may fork while it is being signalled.
            signal_processes(execution_id, session, signum)
            time.sleep(0.02)
    return False


def new_scratch(execution_id: str) -> str:
    """Path of the private working directory of one execution, on its host."""

    return os.path.join(tempfile.gettempdir(), f"haai-tools-{execution_id}")


def is_scratch(path: object, execution_id: str) -> bool:
    """Whether a recorded path may be deleted as scratch of this execution."""

    return isinstance(path, str) and os.path.isabs(path) and os.path.basename(path) == f"haai-tools-{execution_id}"


def remove_scratch(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)  # refuses a symlink
