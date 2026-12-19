"""Read-only lock diagnostics and administrator-controlled recovery for HAAI
RAG instances (RAG-LOCK-DESIGN.md §4–§5).

``diagnose_lock`` is the reusable, strictly read-only diagnostic interface,
independent of the CLI presentation and any future administrator dashboard:
it inspects a bundle's lock file and returns a structured report without
mutating the lock, database, manifest or configuration. The CLI
(``haai-rag check-lock``, ``status``) and a future dashboard consume this
same function; there is no duplicated lock-state decision logic.

``perform_lock_release`` implements the explicit administrator recovery
operation behind ``haai-rag release-lock`` — the only sanctioned way to
remove a lock that its owner did not release. It never removes a lock whose
owner is demonstrably active, refuses when the inspected lock changed since
diagnosis, and serializes competing recovery attempts so a newly acquired
lock can never be removed by accident.

Diagnostic states:

- ``unlocked`` — no lock file at inspection time. Reports that normal atomic
  acquisition is available; it is not a reservation and not proof of database
  readiness.
- ``active`` — the recorded original owner can be *reliably* confirmed to be
  running: same host, the recorded PID exists, and the recorded process-start
  identity matches (distinguishing the original process from a PID reuser).
- ``stale`` — the original owner can be *reliably* confirmed to no longer be
  running: same host and the recorded PID does not exist at all, or exists
  but carries a different process-start identity (PID reuse). The lock stays
  in place until explicit administrator recovery (``haai-rag release-lock``).
- ``unknown`` — owner identity or liveness cannot be established reliably
  (different host/PID namespace, missing or ambiguous metadata, unreadable
  payload, permission failure inspecting the process). Fails closed: the
  lock stays in place and the administrator must investigate.

Age is never evidence of death: an arbitrarily old lock with a live owner is
``active``, and acquisition is refused for *any* existing lock regardless of
its age, content or diagnostic state. Diagnostics are a snapshot, not an
authorization token — the state can change after inspection.
"""

from __future__ import annotations

import json
import os
import socket
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .errors import HaaiRagError
from .locks import LOCK_FILENAME, lock_path, process_start_ticks

UNLOCKED = "unlocked"
ACTIVE = "active"
STALE = "stale"
UNKNOWN = "unknown"

RELEASE_COORDINATION_FILENAME = LOCK_FILENAME + ".release-tmp"


@dataclass(frozen=True)
class LockDiagnosis:
    """Structured, read-only snapshot of one bundle's lock."""

    state: str
    path: str
    kind: str | None = None
    command: str | None = None
    host: str | None = None
    pid: int | None = None
    process_start: int | None = None
    started: str | None = None
    age_seconds: float | None = None
    identity_verified: bool = False
    detail: str = ""
    recommended_action: str = ""
    holder: dict[str, Any] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "path": self.path,
            "holder": {
                "kind": self.kind,
                "command": self.command,
                "host": self.host,
                "pid": self.pid,
                "process_start": self.process_start,
                "started": self.started,
            },
            "age_seconds": (
                round(self.age_seconds, 1) if self.age_seconds is not None else None
            ),
            "identity_verified": self.identity_verified,
            "detail": self.detail,
            "recommended_action": self.recommended_action,
        }


def _proc_access(pid: int) -> str:
    """Why ``/proc/<pid>`` cannot be inspected: ``missing``, ``denied`` or
    ``ok``. A missing process reliably proves the recorded owner is not
    running; a permission failure does not prove anything."""

    try:
        Path(f"/proc/{pid}/stat").read_bytes()
        return "ok"
    except FileNotFoundError:
        return "missing"
    except PermissionError:
        return "denied"
    except OSError:
        return "denied"


def _classify_holder(holder: dict[str, Any]) -> tuple[str, bool, str]:
    """Classify a parsed lock payload: (state, identity_verified, detail).

    Liveness inspection is only meaningful when the payload was recorded on
    this host: PID namespaces differ between the login pod, compute nodes
    and previous pod incarnations, so a /proc check against another host's
    PID would be meaningless. Anything ambiguous produces UNKNOWN.
    """

    host = holder.get("host")
    if not isinstance(host, str) or not host:
        return (UNKNOWN, False, "the lock payload records no host")
    if host != socket.gethostname():
        return (
            UNKNOWN,
            False,
            f"the lock was acquired on host '{host}'; owner liveness cannot be "
            f"verified from '{socket.gethostname()}' (PID namespaces differ "
            f"between hosts)",
        )
    pid = holder.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return (UNKNOWN, False, "the lock payload records no usable PID")
    access = _proc_access(pid)
    if access == "denied":
        return (
            UNKNOWN,
            False,
            f"permission denied while inspecting process {pid} on this host",
        )
    if access == "missing":
        return (
            STALE,
            False,
            f"the recorded owner (PID {pid}) is not running on host '{host}'",
        )
    recorded_start = holder.get("process_start")
    if not isinstance(recorded_start, int):
        return (
            UNKNOWN,
            False,
            f"PID {pid} is running on host '{host}' but the lock payload "
            f"predates identity recording (no process-start identity), so the "
            f"original owner cannot be distinguished from PID reuse",
        )
    current_start = process_start_ticks(pid)
    if current_start is None:
        return (
            UNKNOWN,
            False,
            f"process {pid} exists but its identity could not be read",
        )
    if current_start == recorded_start:
        return (
            ACTIVE,
            True,
            f"the recorded owner (PID {pid}, matching process-start identity) "
            f"is running on host '{host}'",
        )
    return (
        STALE,
        False,
        f"PID {pid} on host '{host}' was reused by a different process; the "
        f"original owner is no longer running",
    )


def _recommendation(state: str, holder: dict[str, Any] | None) -> str:
    kind = (holder or {}).get("kind")
    if state == UNLOCKED:
        return (
            "no lock present; serving and maintenance may acquire the bundle "
            "lock atomically (this is not proof that the knowledge state is "
            "ready — check 'haai-rag status')"
        )
    if state == ACTIVE:
        return (
            "the lock belongs to a live owner; do not remove it — stop the "
            f"{'MCP service (Ctrl-C/SIGTERM on haai-rag serve)' if kind == 'serving' else 'running maintenance operation'} "
            "first and let it release its own lock"
        )
    if state == STALE:
        return (
            "the owner is confirmed no longer running; recover explicitly "
            "with 'haai-rag release-lock --bundle <bundle>' after verifying "
            "no other process uses the bundle, then validate the knowledge "
            "state with 'haai-rag status'"
        )
    return (
        "owner liveness cannot be verified from this host; independently "
        "establish on the recorded host (or via the job system) that no "
        "process is serving or maintaining this bundle, then recover with "
        "'haai-rag release-lock --bundle <bundle> --i-have-verified-idle'"
    )


def diagnose_lock(bundle_dir: str | Path) -> LockDiagnosis:
    """Inspect one bundle's lock and return a structured diagnosis.

    Strictly read-only: never creates, modifies or removes the lock file,
    and never touches the database, manifest or configuration. Never
    instantiates the embedding model.
    """

    path = lock_path(bundle_dir)
    try:
        stat = path.stat()
    except FileNotFoundError:
        return LockDiagnosis(
            state=UNLOCKED,
            path=str(path),
            detail="no lock file present",
            recommended_action=_recommendation(UNLOCKED, None),
        )
    except OSError as exc:
        return LockDiagnosis(
            state=UNKNOWN,
            path=str(path),
            detail=f"the lock file cannot be inspected: {exc}",
            recommended_action=_recommendation(UNKNOWN, None),
        )
    age = time.time() - stat.st_mtime
    try:
        raw = path.read_bytes()
        holder = json.loads(raw.decode("utf-8"))
        if not isinstance(holder, dict):
            raise ValueError("payload is not a JSON object")
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return LockDiagnosis(
            state=UNKNOWN,
            path=str(path),
            age_seconds=age,
            detail=(
                f"the lock file exists but its payload is unreadable/malformed "
                f"({exc}); its presence still blocks conflicting operations"
            ),
            recommended_action=_recommendation(UNKNOWN, None),
        )

    kind = holder.get("kind") if isinstance(holder.get("kind"), str) else None
    state, identity_verified, detail = _classify_holder(holder)
    return LockDiagnosis(
        state=state,
        path=str(path),
        kind=kind,
        command=holder.get("command") if isinstance(holder.get("command"), str) else None,
        host=holder.get("host") if isinstance(holder.get("host"), str) else None,
        pid=holder.get("pid") if isinstance(holder.get("pid"), int) else None,
        process_start=(
            holder.get("process_start")
            if isinstance(holder.get("process_start"), int)
            else None
        ),
        started=holder.get("started") if isinstance(holder.get("started"), str) else None,
        age_seconds=age,
        identity_verified=identity_verified,
        detail=detail,
        recommended_action=_recommendation(state, holder),
        holder=holder,
    )


RELEASED = "released"
ALREADY_RELEASED = "already-released"
REFUSED = "refused"


@dataclass(frozen=True)
class ReleaseResult:
    """Outcome of one administrator-controlled release attempt."""

    outcome: str
    detail: str
    diagnosis: LockDiagnosis | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "detail": self.detail,
            "diagnosis": self.diagnosis.to_dict() if self.diagnosis else None,
        }


def _coordination_path(bundle_dir: str | Path) -> Path:
    return lock_path(bundle_dir).with_name(RELEASE_COORDINATION_FILENAME)


@contextmanager
def _release_exclusion(bundle_dir: str | Path) -> Iterator[Path]:
    """Serialize competing release attempts around the critical recheck and
    unlink, so two recoveries can never both pass the identity recheck and
    one of them remove a lock the other just released-and-replaced. Held
    only for the microsecond-scale critical section; a crashed release-lock
    that somehow leaves it behind is reported with its path (it is a
    release-procedure artifact, not the protected bundle lock)."""

    coord = _coordination_path(bundle_dir)
    fd = os.open(coord, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    try:
        os.write(
            fd,
            json.dumps(
                {
                    "host": socket.gethostname(),
                    "pid": os.getpid(),
                    "purpose": "release-lock",
                    "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            ).encode("utf-8"),
        )
    finally:
        os.close(fd)
    try:
        yield coord
    finally:
        try:
            coord.unlink()
        except OSError:
            pass


def perform_lock_release(
    bundle_dir: str | Path, *, expected_raw: bytes
) -> ReleaseResult:
    """Execute the confirmed administrator recovery (RAG-LOCK-DESIGN §5.2).

    ``expected_raw`` are the exact lock-file bytes shown to and confirmed by
    the administrator at diagnosis time. The procedure, under the release
    exclusion:

    1. Re-diagnose the lock. An owner that is demonstrably active at this
       moment is a hard refusal; a lock that disappeared meanwhile is
       reported as already released.
    2. Re-read the lock bytes and require them to be byte-identical to
       ``expected_raw``. A lock acquired after the diagnosis differs in PID,
       process-start identity or acquisition time, so a newly acquired lock
       can never be removed by this operation; byte-identical re-acquisition
       would require the original (dead) process itself.
    3. Remove only that verified lock file. Nothing else — database,
       documents, manifest, configuration — is touched.

    The caller (CLI) owns confirmation policy and knowledge-state validation;
    this function performs only the synchronized, identity-checked removal.
    """

    path = lock_path(bundle_dir)
    try:
        with _release_exclusion(bundle_dir):
            current = diagnose_lock(bundle_dir)
            if current.state == UNLOCKED:
                return ReleaseResult(
                    outcome=ALREADY_RELEASED,
                    detail=(
                        "the lock is no longer present — another recovery may "
                        "have completed, or the owner released it; nothing to "
                        "do"
                    ),
                    diagnosis=current,
                )
            if current.state == ACTIVE:
                return ReleaseResult(
                    outcome=REFUSED,
                    detail=(
                        f"refused: the lock's owner is live right now "
                        f"({current.detail}); never release an active "
                        f"owner's lock — stop the owner and let it release "
                        f"its own lock"
                    ),
                    diagnosis=current,
                )
            try:
                raw = path.read_bytes()
            except FileNotFoundError:
                return ReleaseResult(
                    outcome=ALREADY_RELEASED,
                    detail="the lock disappeared during recovery; nothing to do",
                    diagnosis=current,
                )
            except OSError as exc:
                raise HaaiRagError(
                    f"cannot read the lock file {path} for removal: {exc}"
                ) from exc
            if raw != expected_raw:
                return ReleaseResult(
                    outcome=REFUSED,
                    detail=(
                        "refused: the lock changed since it was diagnosed — "
                        "a new owner may have acquired it; run "
                        "'haai-rag check-lock' again and repeat the recovery "
                        "against the current lock"
                    ),
                    diagnosis=current,
                )
            try:
                path.unlink()
            except OSError as exc:
                raise HaaiRagError(
                    f"cannot remove the lock file {path}: {exc}"
                ) from exc
            replaced = diagnose_lock(bundle_dir)
            detail = (
                f"removed the {current.state} lock {path} (owner: kind="
                f"{current.kind}, command={current.command}, host="
                f"{current.host}, pid={current.pid}, started="
                f"{current.started}); the database, documents, manifest and "
                f"configuration were not touched"
            )
            if replaced.state != UNLOCKED:
                detail += (
                    f"; note: a new lock appeared immediately after recovery "
                    f"(kind={replaced.kind}, pid={replaced.pid}) and was left "
                    f"in place"
                )
            return ReleaseResult(
                outcome=RELEASED, detail=detail, diagnosis=current
            )
    except FileExistsError:
        return ReleaseResult(
            outcome=REFUSED,
            detail=(
                f"refused: another release-lock operation is currently "
                f"running for this bundle (coordination file "
                f"{_coordination_path(bundle_dir)}); wait for it to finish, "
                f"then re-run 'haai-rag check-lock'. If a previous "
                f"release-lock crashed, verify no release is running and "
                f"remove only that coordination file manually"
            ),
        )
