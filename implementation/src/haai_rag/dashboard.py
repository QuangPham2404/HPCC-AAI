"""Read-only administrator dashboard for one HAAI RAG instance (RAG-06).

Strictly an observability layer over the existing backend
(RAG-DASHBOARD-DESIGN.md): the dashboard observes, the CLI controls, the
existing backend enforces. This module never mutates knowledge state,
never acquires or releases the bundle lock, never opens the vector database,
never hashes documents, never instantiates the embedding function and never
issues retrieval queries. All observations reuse the existing backend
functions and structured diagnostic results directly:

- lock state: :func:`haai_rag.lockdiag.diagnose_lock` (the same structured
  diagnosis the CLI ``check-lock``/``status`` commands use);
- configuration: :func:`haai_rag.config.load_config` (the same validation);
- manifest: :func:`haai_rag.manifest.load_manifest` (same schema checks);
- ownership: :func:`haai_rag.ownership.describe_ownership` /
  :func:`haai_rag.ownership.inspect_marker`;
- indexing compatibility: :func:`haai_rag.maintenance.compare_compatibility`
  (the same rules sync/status/serve apply);
- document discovery: :func:`haai_rag.ingest.discover_documents` (path-level
  only — no content reads, no hashing);
- interrupted-rebuild evidence: the same staging-manifest marker the serving
  readiness check uses (``manifest.json.rebuild-tmp``);
- MCP reachability: a bounded, loopback-only protocol check that initializes
  a client session and discovers the advertised tools, then disconnects
  cleanly — it never calls ``retrieve_docs``. The responder must identify
  as this instance (``haai-rag:<name>`` advertising exactly
  ``retrieve_docs``) before availability is reported as verified; cached
  endpoint observations are marked stale when the serving owner stops,
  changes or becomes unverifiable, and an unreachable *configured* endpoint
  is never presented as a verified service failure (the actual endpoint of
  a CLI-overridden process is not observable).

Failure handling (project-lead review follow-up): every observation step is
contained — a failed diagnostic is recorded (bounded diagnostics list),
explicitly represented as failed/unknown and retried; it never terminates
the monitoring worker and never contributes to a successful health verdict.
During verified active maintenance, transitional file states (the rebuild
staging manifest, a swapped-away storage directory, a not-yet-committed
manifest, in-flight indexing changes) are reported as transitional/deferred
rather than integrity alerts, and are re-evaluated when maintenance
completes; interruption evidence that outlives its operation remains
critical.

Observation scheduling (RAG-DASHBOARD-DESIGN.md §4): lock/owner polling
every 5 s; MCP reachability every 15 s while serving is expected; config and
manifest reload on startup, on file-metadata change (checked every 30 s) and
on explicit refresh; document-path inventory on first Knowledge Base view,
manifest/config change or explicit refresh, cached in between. All state
lives in one process-local cache shared across requests and browser
sessions; a single observation worker performs coalesced, bounded work and
monitoring stops with the dashboard process. Index consistency is **not**
verified here — full database validation stays an administrator CLI
operation on an appropriately idle bundle.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import (
    CONFIG_FILENAME,
    MANIFEST_FILENAME,
    Config,
    load_config,
)
from .errors import ConfigError, HaaiRagError, IngestError
from .ingest import discover_documents
from .lockdiag import diagnose_lock
from .locks import MAINTENANCE_KIND, lock_path
from .maintenance import compare_compatibility
from .manifest import load_manifest
from .ownership import describe_ownership, inspect_marker
from .serve import SERVICE_NAME_PREFIX

STAGING_MANIFEST_SUFFIX = ".rebuild-tmp"

LOCK_POLL_SECONDS = 5.0
PROBE_INTERVAL_SECONDS = 15.0
METADATA_POLL_SECONDS = 30.0
# Failed inventory observations are retried on the metadata-poll cadence:
# bounded (at most one retry attempt per interval), coalesced with the
# normal scheduler and no more frequent than the cheapest scheduled check.
INVENTORY_RETRY_SECONDS = METADATA_POLL_SECONDS
STARTUP_GRACE_SECONDS = 20.0
PROBE_HTTP_TIMEOUT_SECONDS = 3.0
PROBE_TOTAL_TIMEOUT_SECONDS = 6.0
REFRESH_WAIT_SECONDS = 10.0
REFRESH_MIN_INTERVAL_SECONDS = 2.0
WORKER_TICK_SECONDS = 0.5

LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2, "ok": 3, "unknown": 4}

CONSISTENCY_NOTE = (
    "Not verified by the dashboard — run 'haai-rag status' with the service "
    "stopped and the bundle idle for a full manifest↔index consistency check."
)

PENDING_CHANGES_NOTE = (
    "Pending changes compare supported document paths against the manifest. "
    "Same-name file replacements (modified content) are NOT detected by the "
    "dashboard; run 'haai-rag sync' to reconcile by content hash."
)

ENDPOINT_OVERRIDE_NOTE = (
    "'haai-rag serve --host/--port' CLI overrides apply per invocation and "
    "are not observable by the dashboard; the configured endpoint may differ "
    "from the endpoint actually served."
)

CONFIG_NOTE = (
    "Effective configured values, not verified active server settings. "
    "Service settings apply after an explicit service restart; CLI overrides "
    "for a running process are not observable."
)


def _utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(
        timespec="seconds"
    )


def _effective_url(host: str, port: int, endpoint: str) -> str:
    scheme_host = host if ":" not in host else f"[{host}]"
    return f"http://{scheme_host}:{port}{endpoint}"


async def probe_mcp_endpoint(url: str) -> dict[str, Any]:
    """Bounded, read-only MCP protocol connectivity check.

    Initializes a client session against ``url``, discovers the advertised
    tools and disconnects cleanly. Never calls a tool (no retrieval, no
    embedding), never sends credentials and never probes a non-loopback
    target (the caller enforces the loopback restriction).
    """

    import anyio
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    result: dict[str, Any] = {"ok": False, "detail": ""}
    try:
        with anyio.fail_after(PROBE_TOTAL_TIMEOUT_SECONDS):
            async with streamablehttp_client(
                url, timeout=PROBE_HTTP_TIMEOUT_SECONDS
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    tools = await session.list_tools()
                    result = {
                        "ok": True,
                        "detail": "protocol check succeeded",
                        "server_name": init.serverInfo.name,
                        "tools": sorted(t.name for t in tools.tools),
                    }
    except TimeoutError:
        result["detail"] = (
            f"no response within {PROBE_TOTAL_TIMEOUT_SECONDS:.0f}s (bounded timeout)"
        )
    except Exception as exc:  # any transport/protocol failure is an observation
        result["detail"] = f"{type(exc).__name__}: {exc}"
    return result


class DashboardObserver:
    """Process-local observation engine for one bundle.

    A single worker thread performs all scheduled observations (coalesced by
    construction — no overlapping duplicate checks); every sub-observation
    replaces its section of a shared, JSON-ready snapshot guarded by a lock.
    Clocks are injectable so tests can drive deterministic schedules, and
    the MCP probe implementation is injectable so tests never need a real
    network service unless they choose to start one.
    """

    def __init__(
        self,
        bundle_dir: str | Path,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        probe: Callable[[str], Any] | None = None,
    ) -> None:
        self.bundle_dir = Path(bundle_dir).resolve()
        self._clock = clock
        self._wall = wall
        self._probe = probe or probe_mcp_endpoint

        self._state_lock = threading.Lock()
        self._observe_lock = threading.Lock()
        self._cond = threading.Condition(threading.Lock())
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None

        self._refresh_requested = False
        self._cycle = 0
        self._cycle_clock = -1e12
        self._explicit_refresh_cycle = 0
        self._explicit_refresh_clock = -1e12
        self._last_cycle_wall: float | None = None
        self._probe_owner_signature: tuple[Any, ...] | None = None
        self._failures: deque[dict[str, Any]] = deque(maxlen=5)
        self._last_inventory_attempt = -1e12

        self._last_lock_check = -1e12
        self._last_probe = -1e12
        self._last_metadata_check = -1e12
        self._lock_signature: tuple[Any, ...] | None = None

        self._config: Config | None = None
        self._config_error: str | None = None
        self._config_sig: tuple[Any, ...] | None = None
        self._manifest_sig: tuple[Any, ...] | None = None
        self._inventory_manifest_sig: tuple[Any, ...] | None = None
        self._inventory_config_sig: tuple[Any, ...] | None = None
        self._inventory_started = False

        self._state: dict[str, Any] = {
            "instance": {
                "bundle_dir": str(self.bundle_dir),
                "name": self.bundle_dir.name,
                "config_path": None,
            },
            "config": self._section(status="unknown", detail="not yet observed"),
            "lock": self._section(
                status="unknown", detail="not yet observed"
            ),
            "mcp": {
                "configured_endpoint": None,
                "probing_enabled": False,
                "expected": False,
                "status": "not_probed",
                "detail": "not yet observed",
                "server_name": None,
                "tools": None,
                "instance_verified": False,
                "stale_reason": None,
                "last_attempt_at": None,
                "last_success_at": None,
                "consecutive_failures": 0,
                "observed_at": None,
            },
            "manifest": self._section(status="unknown", detail="not yet observed"),
            "ownership": self._section(status="unknown", detail="not yet observed"),
            "interrupted_maintenance": self._section(
                status="unknown", detail="not yet observed"
            ),
            "compatibility": self._section(status="unknown", detail="not yet observed"),
            "inventory": {
                "status": "pending",
                "detail": "not yet requested",
                "documents_dir": None,
                "pending_added": [],
                "pending_deleted": [],
                "documents": [],
                "composition": {},
                "unsupported_seen": [],
                "ignored_hidden": [],
                "supported_formats": [],
                "observed_at": None,
                "stale": False,
                "stale_reason": None,
            },
            "consistency": {"status": "not_verified", "detail": CONSISTENCY_NOTE},
        }

    # ------------------------------------------------------------- lifecycle

    @staticmethod
    def _section(**fields: Any) -> dict[str, Any]:
        return fields

    def start(self) -> None:
        if self._worker is not None:
            return
        self._worker = threading.Thread(
            target=self._worker_loop, name="haai-dashboard-observer", daemon=True
        )
        self._worker.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()
        worker = self._worker
        if worker is not None:
            worker.join(timeout=timeout)
        self._worker = None

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:  # the monitoring worker must survive
                self._record_failure("observer", exc)
            self._stop_event.wait(WORKER_TICK_SECONDS)

    def _guarded(self, section: str, step: Callable[[], Any]) -> Any:
        """Run one observation step; contain any unexpected failure.

        A failed observation is recorded (bounded diagnostics list), its
        affected sections are explicitly marked failed — preserving and
        labelling their last-known values — and the monitoring continues.
        A failed observation is never reported as a successful check and
        never terminates the worker."""

        try:
            return step()
        except Exception as exc:
            self._record_failure(section, exc)
            self._mark_step_failed(section, exc)
            return None

    _STEP_SECTIONS = {
        "metadata": (
            "config",
            "manifest",
            "ownership",
            "compatibility",
            "interrupted_maintenance",
        ),
        "mcp": ("mcp",),
        "inventory": ("inventory",),
    }

    def _mark_step_failed(self, section: str, exc: Exception) -> None:
        """Overlay an explicit failed status on the sections owned by a step
        whose observation raised unexpectedly (F3.2).

        Previously published values are preserved and labelled last-known
        (``last_known: true``) so the interface never presents stale
        successful data as current. The lock step already publishes a
        complete failed section through ``_record_failure``; the tick-level
        ``observer`` guard only records diagnostics (its failures are in
        scheduling bookkeeping, not observations)."""

        if section == "lock" or section not in self._STEP_SECTIONS:
            return
        observed_at = _utc(self._wall())
        for key in self._STEP_SECTIONS[section]:
            with self._state_lock:
                previous = dict(self._state[key])
            previous["status"] = "failed"
            previous["detail"] = (
                f"observation failed unexpectedly "
                f"({type(exc).__name__}: {exc}); last-known values are "
                f"preserved but may be outdated — retried automatically"
            )
            previous["observed_at"] = observed_at
            previous["last_known"] = True
            if key == "mcp":
                previous["instance_verified"] = False
            self._publish(key, previous)
        if section == "metadata":
            # Reset the change signatures so the next metadata poll (or any
            # lock transition) re-reads everything and recovers
            # automatically without waiting for the files to change.
            self._config_sig = None
            self._manifest_sig = None

    def _record_failure(self, section: str, exc: Exception) -> None:
        self._failures.append(
            {
                "at": _utc(self._wall()),
                "section": section,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
        if section == "lock":
            self._publish(
                "lock",
                self._section(
                    state="unknown",
                    status="failed",
                    path=str(lock_path(self.bundle_dir)),
                    detail=(
                        f"the lock diagnosis failed unexpectedly "
                        f"({type(exc).__name__}: {exc}); it is retried on the "
                        f"next observation cycle — no lock-state conclusion "
                        f"can be drawn from this failure"
                    ),
                    recommended_action=(
                        "if this persists, inspect the bundle lock manually "
                        "with 'haai-rag check-lock --bundle <bundle>'"
                    ),
                    observed_at=_utc(self._wall()),
                ),
            )

    # ------------------------------------------------------------ scheduling

    def tick(self) -> None:
        """Run every observation whose nominal schedule is due (coalesced).

        Serialized by ``_observe_lock``: concurrent ticks (worker thread,
        explicit refresh, first inventory request) never overlap, so at most
        one observation of each kind runs at a time. Each step is contained:
        an unexpected failure is recorded and monitoring continues.
        """

        with self._observe_lock:
            now = self._clock()
            refresh = self._refresh_requested
            if not refresh:
                if (
                    now - self._last_lock_check < LOCK_POLL_SECONDS
                    and now - self._last_metadata_check < METADATA_POLL_SECONDS
                    and not self._probe_due(now)
                    and not self._inventory_retry_due(now)
                ):
                    return
            self._refresh_requested = False
            if refresh:
                self._last_lock_check = -1e12
                self._last_metadata_check = -1e12
                self._last_probe = -1e12

            lock_changed = bool(
                self._guarded("lock", lambda: self._observe_lock_state(now))
            )
            if refresh or now - self._last_metadata_check >= METADATA_POLL_SECONDS:
                self._last_metadata_check = now
                state_changed = bool(
                    self._guarded(
                        "metadata", lambda: self._observe_metadata(now, force=refresh)
                    )
                )
            else:
                state_changed = False
            if lock_changed and not refresh:
                # Re-evaluate manifest-derived state right after a lock
                # transition (e.g. maintenance completed) even when the
                # metadata poll is not due yet.
                state_changed = bool(
                    self._guarded(
                        "metadata", lambda: self._observe_metadata(now, force=True)
                    )
                ) or state_changed
            if self._probe_due(now):
                self._guarded("mcp", lambda: self._observe_probe(now))
            if (
                refresh
                or state_changed
                or self._inventory_needs_observation()
                or self._inventory_retry_due(now)
            ):
                self._guarded("inventory", lambda: self._observe_inventory(now))
            with self._cond:
                self._cycle += 1
                self._cycle_clock = now
                self._last_cycle_wall = self._wall()
                if refresh:
                    self._explicit_refresh_cycle = self._cycle
                    self._explicit_refresh_clock = now
                self._cond.notify_all()

    def _inventory_needs_observation(self) -> bool:
        """The first Knowledge Base view still lacks an inventory."""

        with self._state_lock:
            inventory = self._state["inventory"]
        return self._inventory_started and inventory["status"] == "pending"

    def _inventory_retry_due(self, now: float) -> bool:
        """A failed inventory observation is retried automatically on a
        bounded interval (F3.1): at most one attempt per
        ``INVENTORY_RETRY_SECONDS``, coalesced with the normal scheduler —
        no periodic re-scanning while the inventory is healthy."""

        with self._state_lock:
            inventory = self._state["inventory"]
        return (
            inventory["status"] == "failed"
            and now - self._last_inventory_attempt >= INVENTORY_RETRY_SECONDS
        )

    def _probe_due(self, now: float) -> bool:
        if now - self._last_probe < PROBE_INTERVAL_SECONDS:
            return False
        lock = self._state["lock"]
        holder = lock.get("holder") or {}
        return (
            lock.get("state") != "unlocked"
            and holder.get("kind") == "serving"
        )

    def request_refresh(self, timeout: float = REFRESH_WAIT_SECONDS) -> dict[str, Any]:
        """Observation-only refresh: request a full observation cycle and
        wait (bounded by real time, independent of the scheduling clock)
        for its completion. Coalesced/rate-limited: requests arriving within
        ``REFRESH_MIN_INTERVAL_SECONDS`` of the last completed cycle reuse
        it instead of piling on new work."""

        with self._cond:
            if (
                self._explicit_refresh_cycle > 0
                and self._cycle == self._explicit_refresh_cycle
                and self._clock() - self._explicit_refresh_clock
                < REFRESH_MIN_INTERVAL_SECONDS
            ):
                return {"refreshed": True, "coalesced": True, "cycle": self._cycle}
            target = self._cycle + 1
            self._refresh_requested = True
            self._cond.notify_all()
            deadline = time.monotonic() + timeout
            while self._cycle < target and not self._stop_event.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(remaining)
            return {
                "refreshed": self._cycle >= target,
                "coalesced": False,
                "cycle": self._cycle,
            }

    # ----------------------------------------------------------- observation

    def _stat_signature(self, path: Path) -> tuple[Any, ...] | None:
        try:
            stat = path.stat()
            return (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except OSError:
            return None

    def _observe_lock_state(self, now: float) -> bool:
        try:
            diagnosis = diagnose_lock(self.bundle_dir)
        except Exception as exc:  # a failed diagnostic is not a successful check
            self._last_lock_check = now
            self._record_failure("lock", exc)
            signature = ("error",)
            changed = self._lock_signature != signature
            self._lock_signature = signature
            self._publish_mcp_expected(False)
            self._refresh_mcp_validity()
            return changed

        payload = diagnosis.to_dict()
        payload["status"] = diagnosis.state
        payload["observed_at"] = _utc(self._wall())
        signature = (
            diagnosis.state,
            diagnosis.kind,
            diagnosis.pid,
            diagnosis.process_start,
        )
        changed = signature != self._lock_signature
        self._lock_signature = signature
        self._publish("lock", payload)
        self._last_lock_check = now
        self._publish_mcp_expected(
            diagnosis.state != "unlocked" and diagnosis.kind == "serving"
        )
        self._refresh_mcp_validity()
        return changed

    def _serving_owner_signature(self) -> tuple[Any, ...] | None:
        """Identity of the currently *verified-active* serving owner, or None.

        Only an actively held serving lock (same-host, namespace/boot- and
        process-start-verified liveness) identifies the process whose
        endpoint the last probe observed. A stale, unknown, absent or
        non-serving lock cannot attribute a cached endpoint observation."""

        with self._state_lock:
            lock = self._state["lock"]
        if lock.get("state") != "active":
            return None
        holder = lock.get("holder") or {}
        if holder.get("kind") != "serving":
            return None
        return (
            holder.get("host"),
            holder.get("pid"),
            holder.get("process_start"),
            holder.get("started"),
        )

    def _refresh_mcp_validity(self) -> None:
        """Invalidate cached endpoint observations when they can no longer be
        attributed to the current serving owner (F2).

        A successful or failed probe result belongs to the serving owner it
        was taken under. When that owner stops, is replaced, or becomes
        unverifiable, the observation is marked stale (kept, clearly
        labelled, never presented as current) until the next bounded probe
        re-establishes it."""

        current = self._serving_owner_signature()
        with self._state_lock:
            mcp = self._state["mcp"]
            if mcp["status"] not in (
                "reachable",
                "unresponsive",
                "unverified_responder",
                "failed",
            ):
                return
            if current == self._probe_owner_signature:
                return
            if current is None:
                reason = (
                    "no serving lock is actively held (the service stopped, "
                    "or its owner can no longer be verified)"
                )
            else:
                reason = "the serving owner changed since the last endpoint probe"
            mcp["status"] = "stale"
            mcp["instance_verified"] = False
            mcp["stale_reason"] = reason
            mcp["detail"] = (
                f"endpoint observation stale: {reason}; last attempt "
                f"{mcp['last_attempt_at'] or '—'}. The next scheduled probe "
                f"re-establishes it; a stale observation is not evidence of "
                f"service health or failure."
            )
            mcp["observed_at"] = _utc(self._wall())

    def _publish_mcp_expected(self, expected: bool) -> None:
        with self._state_lock:
            self._state["mcp"]["expected"] = expected

    def _observe_metadata(self, now: float, *, force: bool) -> bool:
        """Config/manifest/ownership/interrupted-maintenance observation.

        Cheap metadata (stat) is checked; files are re-read only when their
        metadata changed (or on explicit refresh). Returns whether the
        configuration or manifest changed, so the caller invalidates the
        path inventory and manifest-derived state.
        """

        config_path = self.bundle_dir / CONFIG_FILENAME
        config_sig = self._stat_signature(config_path)
        with self._state_lock:
            previous_config_status = self._state["config"].get("status")
        config_changed = (
            force
            or config_sig != self._config_sig
            # retry automatically after a failed (non-verdict) observation
            or previous_config_status == "failed"
        )
        if config_changed:
            config_status = "ok"
            config_detail: str | None = None
            try:
                config = load_config(self.bundle_dir)
                self._config = config
                self._config_error = None
                self._config_sig = config_sig
            except ConfigError as exc:
                self._config = None
                self._config_error = str(exc)
                self._config_sig = config_sig
                config_status = "invalid"
                config_detail = str(exc)
            except Exception as exc:  # unexpected loader failure: contained
                self._config = None
                self._config_error = None
                self._config_sig = None  # retry on the next observation
                config_status = "failed"
                config_detail = (
                    f"the configuration could not be loaded "
                    f"({type(exc).__name__}: {exc}); the observation is "
                    f"retried automatically — this is not a validation verdict"
                )
                self._record_failure("config", exc)
            else:
                if self._config is None:  # defensive; cannot normally happen
                    config_status = "invalid"
                    config_detail = self._config_error
            self._publish(
                "config",
                self._section(
                    status=config_status,
                    detail=config_detail,
                    observed_at=_utc(self._wall()),
                ),
            )
            self._publish_config_instance()

        manifest_path = self._manifest_path()
        manifest_sig = self._stat_signature(manifest_path)
        manifest_changed = force or manifest_sig != self._manifest_sig
        if manifest_changed or config_changed:
            self._manifest_sig = manifest_sig
            self._observe_manifest()
        self._observe_ownership()
        self._observe_interrupted_maintenance()
        return manifest_changed or config_changed

    def _manifest_path(self) -> Path:
        if self._config is not None:
            return self._config.manifest_path
        return self.bundle_dir / MANIFEST_FILENAME

    def _storage_dir(self) -> Path | None:
        return self._config.storage_directory if self._config is not None else None

    def _documents_dir(self) -> Path | None:
        return self._config.documents_directory if self._config is not None else None

    def _observe_manifest(self) -> None:
        path = self._manifest_path()
        observed_at = _utc(self._wall())
        maintenance = self._maintenance_state()
        if not path.exists():
            if maintenance["active"]:
                # A build/rebuild legitimately has no committed manifest
                # while it runs; a mid-maintenance "missing manifest" is not
                # evidence of a broken state (F1).
                self._publish(
                    "manifest",
                    self._section(
                        status="transitional",
                        detail=(
                            "no manifest is currently present while verified "
                            "maintenance is actively running — observation "
                            "deferred; re-evaluated when maintenance completes"
                        ),
                        documents=None,
                        chunks=None,
                        created_at=None,
                        updated_at=None,
                        indexing=None,
                        instance_id=None,
                        transitional=True,
                        observed_at=observed_at,
                    ),
                )
                self._publish(
                    "compatibility",
                    self._section(
                        status="deferred",
                        detail=(
                            "indexing compatibility is re-evaluated after the "
                            "active maintenance completes"
                        ),
                        observed_at=observed_at,
                    ),
                )
                return
            storage = self._storage_dir()
            if storage is not None and storage.exists():
                detail = (
                    f"no manifest at {path.name} but the configured storage "
                    f"directory exists — partially initialized state; inspect "
                    f"the bundle and run 'haai-rag rebuild' (or 'build' for a "
                    f"fresh bundle)"
                )
            else:
                detail = "not initialized (no manifest; ordinary state for a new bundle)"
            self._publish(
                "manifest",
                self._section(
                    status="missing",
                    detail=detail,
                    documents=None,
                    chunks=None,
                    created_at=None,
                    updated_at=None,
                    indexing=None,
                    instance_id=None,
                    transitional=False,
                    observed_at=observed_at,
                ),
            )
            self._publish(
                "compatibility",
                self._section(
                    status="not_initialized",
                    detail="no manifest; run 'haai-rag build'",
                    observed_at=observed_at,
                ),
            )
            return
        try:
            manifest = load_manifest(path)
        except HaaiRagError as exc:
            self._publish(
                "manifest",
                self._section(
                    status="unreadable",
                    detail=f"manifest unreadable/invalid: {exc}",
                    documents=None,
                    chunks=None,
                    created_at=None,
                    updated_at=None,
                    indexing=None,
                    instance_id=None,
                    transitional=False,
                    observed_at=observed_at,
                ),
            )
            self._publish(
                "compatibility",
                self._section(
                    status="unknown",
                    detail="cannot evaluate: the manifest is unreadable",
                    observed_at=observed_at,
                ),
            )
            return
        except Exception as exc:  # unexpected failure: contained, retried
            self._manifest_sig = None  # retry on the next observation
            self._record_failure("manifest", exc)
            self._publish(
                "manifest",
                self._section(
                    status="failed",
                    detail=(
                        f"the manifest could not be read "
                        f"({type(exc).__name__}: {exc}); the observation is "
                        f"retried automatically — this is not a validation "
                        f"verdict"
                    ),
                    documents=None,
                    chunks=None,
                    created_at=None,
                    updated_at=None,
                    indexing=None,
                    instance_id=None,
                    transitional=False,
                    observed_at=observed_at,
                ),
            )
            self._publish(
                "compatibility",
                self._section(
                    status="unknown",
                    detail="cannot evaluate: the manifest observation failed",
                    observed_at=observed_at,
                ),
            )
            return

        transitional = bool(maintenance["active"])
        documents = manifest["documents"]
        self._publish(
            "manifest",
            self._section(
                status="ok",
                detail=(
                    "observed during active maintenance — may be a transitional snapshot"
                    if transitional
                    else "readable"
                ),
                documents=len(documents),
                chunks=sum(entry["num_chunks"] for entry in documents.values()),
                created_at=manifest.get("created_at"),
                updated_at=manifest.get("updated_at"),
                indexing=manifest.get("indexing"),
                instance_id=manifest.get("instance_id"),
                transitional=transitional,
                manifest_derived=True,
                observed_at=observed_at,
            ),
        )

        if self._config is not None:
            compatibility, detail = compare_compatibility(self._config, manifest)
            if transitional:
                # The running maintenance is typically applying exactly this
                # change; alerting on it mid-operation is a false positive
                # (F1). Re-evaluated when maintenance completes.
                compatibility = "deferred"
                detail = (
                    "indexing compatibility is re-evaluated after the active "
                    "maintenance completes"
                )
            self._publish(
                "compatibility",
                self._section(
                    status=compatibility,
                    detail=detail,
                    observed_at=observed_at,
                ),
            )
        else:
            self._publish(
                "compatibility",
                self._section(
                    status="unknown",
                    detail="cannot evaluate: the RAG configuration is invalid",
                    observed_at=observed_at,
                ),
            )

    def _observe_ownership(self) -> None:
        observed_at = _utc(self._wall())
        storage = self._storage_dir()
        if storage is None:
            self._publish(
                "ownership",
                self._section(
                    status="unknown",
                    detail="storage directory unknown: RAG configuration invalid",
                    instance_id=None,
                    observed_at=observed_at,
                ),
            )
            return
        if not storage.exists() or not (storage / "chroma.sqlite3").exists():
            if self._maintenance_state()["active"]:
                # The rebuild swap sequence legitimately renames the storage
                # directory; a mid-maintenance absence is not evidence of a
                # broken state (F1).
                self._publish(
                    "ownership",
                    self._section(
                        status="transitional",
                        detail=(
                            "storage is not presently readable while verified "
                            "maintenance is actively running (the rebuild swap "
                            "sequence may be in progress) — observation "
                            "deferred; re-evaluated when maintenance completes"
                        ),
                        instance_id=None,
                        observed_at=observed_at,
                    ),
                )
                return
            if not storage.exists():
                self._publish(
                    "ownership",
                    self._section(
                        status="no_storage",
                        detail="storage directory does not exist (not initialized)",
                        instance_id=None,
                        observed_at=observed_at,
                    ),
                )
                return
            self._publish(
                "ownership",
                self._section(
                    status="not_a_database",
                    detail=(
                        f"storage {storage.name} exists but contains no readable "
                        f"database (no chroma.sqlite3)"
                    ),
                    instance_id=None,
                    observed_at=observed_at,
                ),
            )
            return
        manifest = self._state.get("manifest", {})
        if manifest.get("status") != "ok":
            self._publish(
                "ownership",
                self._section(
                    status="unknown",
                    detail=(
                        "storage exists but ownership cannot be verified: "
                        "no readable manifest to compare the ownership marker "
                        "against"
                    ),
                    instance_id=None,
                    observed_at=observed_at,
                ),
            )
            return
        expected = manifest.get("instance_id")
        status = describe_ownership(storage, expected)
        marker_status, marker_id = inspect_marker(storage)
        detail = {
            "verified": "storage marker matches the manifest instance id",
            "legacy": "no ownership marker (pre-tracking database) — verify with 'haai-rag status', then 'haai-rag adopt'",
            "missing_marker": "no ownership marker while the manifest records an instance id — verify with 'haai-rag status', then 'haai-rag adopt'",
            "foreign": "ownership marker belongs to a different RAG instance — never operate on it from this bundle",
            "invalid_marker": "ownership marker present but unreadable — inspect manually",
        }.get(status)
        self._publish(
            "ownership",
            self._section(
                status=status,
                detail=detail,
                instance_id=marker_id if marker_status == "present" else None,
                observed_at=observed_at,
            ),
        )

    def _observe_interrupted_maintenance(self) -> None:
        """Interrupted-maintenance evidence, distinguished from an actively
        running rebuild (F1).

        The staging manifest (``manifest.json.rebuild-tmp``) exists for the
        whole duration of a *normal* rebuild — while verified maintenance is
        actively running a rebuild, it is part of that operation, not
        interruption evidence. Only a staging manifest that outlives its
        operation (no active maintenance, or a confirmed-dead maintenance
        owner) is genuine evidence. Anything in between (an unverifiable
        maintenance owner, or a different active operation) is labelled
        suspected/unverified, never a critical alert.
        """

        observed_at = _utc(self._wall())
        staging = self._manifest_path().with_name(
            self._manifest_path().name + STAGING_MANIFEST_SUFFIX
        )
        if not staging.exists():
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="no_evidence",
                    detail=(
                        "no interrupted-rebuild evidence (no staging manifest "
                        f"present). Note: a leftover maintenance lock alone is "
                        f"not proof of interruption (see the lock diagnosis); "
                        f"crashes outside the rebuild swap sequence are only "
                        f"detected by the next maintenance run"
                    ),
                    observed_at=observed_at,
                ),
            )
            return

        with self._state_lock:
            lock = self._state["lock"]
        holder = lock.get("holder") or {}
        kind = holder.get("kind")
        command = holder.get("command")
        state = lock.get("state")
        if lock.get("status") == "failed":
            # Lock diagnosis itself failed: maintenance ownership cannot be
            # established, so the staging manifest cannot be attributed. A
            # diagnostic failure is never evidence that maintenance has
            # stopped — the rebuild may still be running (F3.3).
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="unverified",
                    detail=(
                        "a staging manifest is present but the lock "
                        "diagnosis failed, so maintenance ownership cannot "
                        "be established — the rebuild may still be running; "
                        "suspected interrupted rebuild, re-evaluated when "
                        "lock diagnostics recover (if it persists, inspect "
                        "with 'haai-rag check-lock --bundle <bundle>')"
                    ),
                    observed_at=observed_at,
                ),
            )
            return
        if kind == MAINTENANCE_KIND and state == "active":
            if command == "rebuild":
                self._publish(
                    "interrupted_maintenance",
                    self._section(
                        status="in_progress",
                        detail=(
                            "a rebuild is verified to be actively running; the "
                            "staging manifest is part of its normal swap "
                            "sequence and is not interruption evidence — "
                            "re-evaluated when the rebuild completes"
                        ),
                        observed_at=observed_at,
                    ),
                )
                return
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="unverified",
                    detail=(
                        f"a staging manifest is present while another "
                        f"maintenance operation (command '{command}') is "
                        f"actively running — it cannot be attributed to the "
                        f"running operation; suspected leftover from an "
                        f"interrupted rebuild, re-checked after the "
                        f"maintenance completes"
                    ),
                    observed_at=observed_at,
                ),
            )
            return
        if kind == MAINTENANCE_KIND and state == "stale":
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="evidence",
                    detail=(
                        "interrupted rebuild detected: the maintenance lock's "
                        f"owner is confirmed gone and its staging manifest "
                        f"({staging.name}) was never committed — run "
                        f"'haai-rag rebuild --bundle <bundle>' to reconcile "
                        f"the state before serving"
                    ),
                    observed_at=observed_at,
                ),
            )
            return
        if kind == MAINTENANCE_KIND:
            # unknown owner: the operation may still be running on another
            # host/namespace; suspected interruption, labelled as such
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="unverified",
                    detail=(
                        "a staging manifest is present and a maintenance lock "
                        "is held, but its owner cannot be verified from here "
                        "— the rebuild may still be running (e.g. on another "
                        "host); suspected interrupted rebuild, verify the "
                        "owner (check-lock) and re-check afterwards"
                    ),
                    observed_at=observed_at,
                ),
            )
            return
        if kind is None and state != "unlocked":
            # A lock exists (or has not been observed yet) but even its kind
            # cannot be determined (e.g. a malformed payload): maintenance
            # ownership cannot be established, so the staging manifest stays
            # suspected. Only a verified absence of any lock (unlocked)
            # makes the leftover marker genuine evidence below.
            self._publish(
                "interrupted_maintenance",
                self._section(
                    status="unverified",
                    detail=(
                        "a staging manifest is present and a lock exists "
                        "whose kind cannot be determined — maintenance "
                        "ownership cannot be established; suspected "
                        "interrupted rebuild, verify with 'haai-rag "
                        "check-lock --bundle <bundle>' and re-check afterwards"
                    ),
                    observed_at=observed_at,
                ),
            )
            return
        self._publish(
            "interrupted_maintenance",
            self._section(
                status="evidence",
                detail=(
                    f"interrupted rebuild detected: leftover {staging.name} "
                    f"(uncommitted rebuild swap marker) with no maintenance "
                    f"running — the next rebuild reconciles it; do not start "
                    f"the service before recovery"
                ),
                observed_at=observed_at,
            ),
        )

    def _observe_probe(self, now: float) -> None:
        observed_at = _utc(self._wall())
        self._last_probe = now
        config = self._config
        if config is None:
            with self._state_lock:
                self._state["mcp"].update(
                    {
                        "configured_endpoint": None,
                        "probing_enabled": False,
                        "status": "not_probed",
                        "detail": "configured endpoint unknown: RAG configuration invalid",
                        "observed_at": observed_at,
                    }
                )
            return
        url = _effective_url(
            config.service_host, config.service_port, config.service_endpoint
        )
        with self._state_lock:
            self._state["mcp"]["configured_endpoint"] = url
        if config.service_host not in LOOPBACK_HOSTS:
            with self._state_lock:
                self._state["mcp"].update(
                    {
                        "probing_enabled": False,
                        "status": "disabled",
                        "detail": (
                            "configured endpoint is not loopback; dashboard "
                            "probes are restricted to loopback targets"
                        ),
                        "observed_at": observed_at,
                    }
                )
            return
        with self._state_lock:
            self._state["mcp"]["probing_enabled"] = True
            self._state["mcp"]["last_attempt_at"] = observed_at

        # The probe result is only attributable to the serving owner that is
        # verified-active right now (F2).
        owner_signature = self._serving_owner_signature()

        import inspect

        try:
            if inspect.iscoroutinefunction(self._probe):
                import anyio

                result = anyio.run(self._probe, url)
            else:
                result = self._probe(url)
        except Exception as exc:
            result = {"ok": False, "detail": f"probe failed: {type(exc).__name__}: {exc}"}

        self._probe_owner_signature = owner_signature
        with self._state_lock:
            mcp = self._state["mcp"]
            if result.get("ok"):
                expected_name = f"{SERVICE_NAME_PREFIX}:{config.name}"
                tools = list(result.get("tools") or [])
                responder = result.get("server_name")
                if responder == expected_name and tools == ["retrieve_docs"]:
                    if owner_signature is not None:
                        mcp.update(
                            {
                                "status": "reachable",
                                "detail": (
                                    f"protocol check succeeded; the endpoint "
                                    f"responds and identifies as this instance "
                                    f"(server '{responder}' advertising "
                                    f"{tools}) under the verified-active "
                                    f"serving owner"
                                ),
                                "server_name": responder,
                                "tools": tools,
                                "instance_verified": True,
                                "stale_reason": None,
                                "last_success_at": observed_at,
                                "consecutive_failures": 0,
                                "observed_at": observed_at,
                            }
                        )
                    else:
                        # Endpoint reachability is not verified availability:
                        # without a verified-active serving owner, a matching
                        # responder cannot be attributed to this instance's
                        # live service (F2). Subsequent probes cannot restore
                        # verified availability while the owner remains
                        # unverifiable.
                        mcp.update(
                            {
                                "status": "reachable",
                                "detail": (
                                    f"the configured endpoint responds and "
                                    f"identifies as this instance (server "
                                    f"'{responder}' advertising {tools}), but "
                                    f"instance availability is NOT verified: "
                                    f"the serving lock's owner cannot be "
                                    f"verified from here"
                                ),
                                "server_name": responder,
                                "tools": tools,
                                "instance_verified": False,
                                "stale_reason": None,
                                "last_success_at": observed_at,
                                "consecutive_failures": 0,
                                "observed_at": observed_at,
                            }
                        )
                else:
                    # Something answers, but it is not verifiably THIS
                    # instance: never presented as verified availability (F2).
                    mcp.update(
                        {
                            "status": "unverified_responder",
                            "detail": (
                                f"a service responds at the configured "
                                f"endpoint but does not identify as this "
                                f"instance (expected '{expected_name}' "
                                f"advertising ['retrieve_docs']; found "
                                f"'{responder}' advertising {tools}) — the "
                                f"configured endpoint may be occupied by an "
                                f"unrelated service; verify the actual "
                                f"endpoint"
                            ),
                            "server_name": responder,
                            "tools": tools,
                            "instance_verified": False,
                            "stale_reason": None,
                            "consecutive_failures": 0,
                            "observed_at": observed_at,
                        }
                    )
            else:
                failures = mcp["consecutive_failures"] + 1
                mcp.update(
                    {
                        "status": "unresponsive",
                        "detail": (
                            f"configured endpoint unresponsive: "
                            f"{result.get('detail')}. Note: this is the "
                            f"configured endpoint only — the actual endpoint "
                            f"of the serving process is not observable by "
                            f"the dashboard"
                        ),
                        "server_name": None,
                        "tools": None,
                        "instance_verified": False,
                        "stale_reason": None,
                        "consecutive_failures": failures,
                        "observed_at": observed_at,
                    }
                )

    def _maintenance_state(self) -> dict[str, Any]:
        """Verified-active maintenance, with the recorded command.

        ``active`` is True only for a maintenance-kind lock whose owner is
        verified active (same host, PID namespace/boot identity and process
        start) — the one situation in which transitional file states (a
        staging manifest, a swapped-away storage directory) are expected
        rather than evidence of a problem."""

        with self._state_lock:
            lock = self._state["lock"]
        holder = lock.get("holder") or {}
        active = (
            lock.get("state") == "active" and holder.get("kind") == MAINTENANCE_KIND
        )
        return {
            "active": active,
            "command": holder.get("command") if active else None,
        }

    def _maintenance_active(self) -> bool:
        return self._maintenance_state()["active"]

    def _observe_inventory(self, now: float) -> None:
        """Path-level inventory: discovered supported paths vs the manifest.

        No content reads, no hashing, no database access. Deferred (kept as
        a stale last-valid snapshot) while maintenance is actively running.
        Failed observations are retried on the bounded interval above.
        """

        self._last_inventory_attempt = now
        observed_at = _utc(self._wall())
        if self._maintenance_active():
            with self._state_lock:
                inventory = self._state["inventory"]
                if inventory["status"] == "ok":
                    inventory["stale"] = True
                    inventory["stale_reason"] = (
                        "deferred: maintenance is in progress; last valid "
                        "observation shown"
                    )
                else:
                    inventory["status"] = "deferred"
                    inventory["detail"] = "maintenance in progress; observation deferred"
            return

        config = self._config
        manifest_section = self._state.get("manifest", {})
        if config is None:
            self._publish_inventory_unavailable(
                "unavailable: RAG configuration is invalid — fix config.yaml "
                "and refresh",
                observed_at,
            )
            return
        if manifest_section.get("status") != "ok":
            status = manifest_section.get("status")
            if status == "missing":
                detail = "not initialized: no manifest to compare against"
                self._publish_inventory_unavailable(detail, observed_at, "not_initialized")
            elif status == "transitional":
                detail = (
                    "deferred: maintenance is in progress and the manifest is "
                    "in transition — re-evaluated when maintenance completes"
                )
                self._publish_inventory_unavailable(detail, observed_at, "deferred")
            elif status == "failed":
                detail = "unavailable: the manifest observation failed — retried automatically"
                self._publish_inventory_unavailable(detail, observed_at, "failed")
            else:
                detail = "unavailable: the manifest is unreadable — inventory cannot be compared"
                self._publish_inventory_unavailable(detail, observed_at)
            return

        try:
            manifest = load_manifest(self._manifest_path())
        except Exception as exc:
            self._publish_inventory_unavailable(
                f"failed: the manifest could not be read for the inventory "
                f"({type(exc).__name__}: {exc}); retried automatically",
                observed_at,
                "failed",
            )
            return
        documents_dir = config.documents_directory
        try:
            discovery = discover_documents(config)
        except IngestError as exc:
            self._publish_inventory_unavailable(
                f"unavailable: {exc}",
                observed_at,
            )
            return
        except Exception as exc:  # unexpected failure: contained, retried
            self._publish_inventory_unavailable(
                f"failed: the document discovery raised "
                f"{type(exc).__name__}: {exc}; retried automatically — this "
                f"is not an empty or synchronized corpus",
                observed_at,
                "failed",
            )
            return

        supported_relpaths = {
            str(path.relative_to(documents_dir).as_posix())
            for path in discovery.supported
        }
        manifest_docs = manifest["documents"]
        pending_added = sorted(supported_relpaths - set(manifest_docs))
        pending_deleted = sorted(set(manifest_docs) - supported_relpaths)

        documents: list[dict[str, Any]] = []
        composition: dict[str, dict[str, int]] = {}
        for relpath in sorted(set(manifest_docs) | supported_relpaths):
            entry = manifest_docs.get(relpath)
            on_disk = relpath in supported_relpaths
            if entry is not None and on_disk:
                status = "indexed"
            elif entry is None and on_disk:
                status = "added"
            else:
                status = "deleted"
            fmt = Path(relpath).suffix.lower().lstrip(".") or "other"
            documents.append(
                {
                    "relpath": relpath,
                    "format": fmt,
                    "status": status,
                    "num_chunks": entry["num_chunks"] if entry else 0,
                    "chunk_ids": list(entry["chunk_ids"]) if entry else [],
                    "indexed_at": entry["indexed_at"] if entry else None,
                    "in_manifest": entry is not None,
                    "on_disk": on_disk,
                }
            )
            if entry is not None:
                bucket = composition.setdefault(fmt, {"documents": 0, "chunks": 0})
                bucket["documents"] += 1
                bucket["chunks"] += entry["num_chunks"]

        self._inventory_manifest_sig = self._manifest_sig
        self._inventory_config_sig = self._config_sig
        self._publish(
            "inventory",
            {
                "status": "ok",
                "detail": "path-level comparison against the manifest (no content hashing)",
                "documents_dir": str(documents_dir),
                "pending_added": pending_added,
                "pending_deleted": pending_deleted,
                "documents": documents,
                "composition": composition,
                "unsupported_seen": list(discovery.unsupported),
                "ignored_hidden": list(discovery.ignored_hidden),
                "supported_formats": list(config.formats),
                "observed_at": observed_at,
                "stale": False,
                "stale_reason": None,
            },
        )

    def _publish_inventory_unavailable(
        self, detail: str, observed_at: str, status: str = "unavailable"
    ) -> None:
        self._publish(
            "inventory",
            {
                "status": status,
                "detail": detail,
                "documents_dir": (
                    str(self._documents_dir()) if self._documents_dir() else None
                ),
                "pending_added": [],
                "pending_deleted": [],
                "documents": [],
                "composition": {},
                "unsupported_seen": [],
                "ignored_hidden": [],
                "supported_formats": (
                    list(self._config.formats) if self._config else []
                ),
                "observed_at": observed_at,
                "stale": False,
                "stale_reason": None,
            },
        )

    def _publish_config_instance(self) -> None:
        with self._state_lock:
            instance = self._state["instance"]
            if self._config is not None:
                instance["name"] = self._config.name
                instance["config_path"] = (
                    str(self._config.config_path)
                    if self._config.config_path
                    else None
                )
            else:
                instance["name"] = self.bundle_dir.name
                instance["config_path"] = (
                    str(self.bundle_dir / CONFIG_FILENAME)
                    if (self.bundle_dir / CONFIG_FILENAME).exists()
                    else None
                )

    def _publish(self, key: str, section: dict[str, Any]) -> None:
        with self._state_lock:
            self._state[key] = section

    # --------------------------------------------------------------- serving

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return dict(self._state)

    def ensure_inventory(self) -> None:
        """Compute the path inventory on first Knowledge Base view (design
        §4): runs one coalesced inventory observation if none exists yet."""

        with self._state_lock:
            started = self._inventory_started
            self._inventory_started = True
        if self._cycle == 0:
            self.tick()
            return
        if not started and self._state["inventory"]["status"] == "pending":
            with self._observe_lock:
                if self._state["inventory"]["status"] == "pending":
                    try:
                        self._observe_inventory(self._clock())
                    except Exception as exc:
                        self._record_failure("inventory", exc)
                        self._publish_inventory_unavailable(
                            f"failed: {type(exc).__name__}: {exc}; retried "
                            f"automatically",
                            _utc(self._wall()),
                            "failed",
                        )

    def _mark_inventory_staleness(self, state: dict[str, Any]) -> None:
        state["inventory"] = dict(state["inventory"])
        inventory = state["inventory"]
        if inventory["status"] != "ok":
            return
        if self._maintenance_active():
            inventory["stale"] = True
            inventory["stale_reason"] = "maintenance in progress; last valid observation shown"
            return
        if (
            self._manifest_sig is not None
            and self._inventory_manifest_sig != self._manifest_sig
        ):
            inventory["stale"] = True
            inventory["stale_reason"] = "the manifest changed since this observation"
        elif (
            self._config_sig is not None
            and self._inventory_config_sig != self._config_sig
        ):
            inventory["stale"] = True
            inventory["stale_reason"] = "the configuration changed since this observation"

    def health_payload(self) -> dict[str, Any]:
        state = self.snapshot()
        self._mark_inventory_staleness(state)
        alerts = derive_alerts(state)
        failed_sections = sorted(
            key
            for key in (
                "lock",
                "config",
                "manifest",
                "ownership",
                "compatibility",
                "interrupted_maintenance",
                "inventory",
                "mcp",
            )
            if state[key].get("status") == "failed"
        )
        overall = _overall_status(alerts, failed_sections=failed_sections)
        mode = _operating_mode(state)
        generated_at = _utc(self._wall())
        lock = state["lock"]
        holder = lock.get("holder") or {}
        mcp = state["mcp"]
        active = [a for a in alerts if a["active"]]
        active.sort(key=lambda a: SEVERITY_ORDER.get(a["severity"], 9))
        return {
            "generated_at": generated_at,
            "instance": state["instance"],
            "overall": {
                "status": overall,
                "summary": _overall_summary(overall, active, failed_sections),
                "active_alerts": len(active),
                "last_checked": {
                    "lock": lock.get("observed_at"),
                    "mcp": mcp.get("observed_at"),
                    "manifest": state["manifest"].get("observed_at"),
                    "config": state["config"].get("observed_at"),
                },
            },
            "alerts": active,
            "all_alert_categories": alerts,
            "config": state["config"],
            "operational": {
                "mode": mode,
                "mcp": mcp,
                "database": _database_state(state),
            },
            "lock": lock,
            "process": {
                "host": holder.get("host"),
                "pid": holder.get("pid"),
                "kind": holder.get("kind"),
                "command": holder.get("command"),
                "started": holder.get("started"),
                "identity_verified": lock.get("identity_verified"),
                "pid_ns": holder.get("pid_ns"),
                "boot_id": holder.get("boot_id"),
                "process_start": holder.get("process_start"),
                "age_seconds": lock.get("age_seconds"),
                "configured_endpoint": mcp.get("configured_endpoint"),
                "endpoint_observed": mcp.get("status"),
                "endpoint_detail": mcp.get("detail"),
                "instance_verified": mcp.get("instance_verified"),
                "endpoint_note": ENDPOINT_OVERRIDE_NOTE,
            },
            "checks": _detailed_checks(state),
            "diagnostics": {
                "recent_failures": list(self._failures),
                "monitoring_active": bool(
                    self._worker is not None and self._worker.is_alive()
                ),
                "last_cycle_at": (
                    _utc(self._last_cycle_wall)
                    if self._last_cycle_wall is not None
                    else None
                ),
            },
            "manifest": state["manifest"],
            "ownership": state["ownership"],
            "compatibility": state["compatibility"],
            "interrupted_maintenance": state["interrupted_maintenance"],
            "consistency": state["consistency"],
            "inventory": state["inventory"],
        }

    def documents_payload(self) -> dict[str, Any]:
        self.ensure_inventory()
        state = self.snapshot()
        self._mark_inventory_staleness(state)
        return {
            "generated_at": _utc(self._wall()),
            "instance": state["instance"],
            "manifest": state["manifest"],
            "inventory": state["inventory"],
            "consistency": state["consistency"],
            "pending_changes_note": PENDING_CHANGES_NOTE,
        }

    def config_payload(self) -> dict[str, Any]:
        from .config import default_settings

        state = self.snapshot()
        defaults = default_settings()
        settings: list[dict[str, Any]] = []
        if self._config is not None:
            config = self._config
            bundle = config.bundle_dir
            effective = {
                "documents.directory": config.documents_directory,
                "documents.formats": list(config.formats),
                "storage.directory": config.storage_directory,
                "storage.backend": config.storage_backend,
                "ingestion.chunking.strategy": config.chunking_strategy,
                "ingestion.chunking.size": config.chunk_size,
                "ingestion.chunking.overlap": config.chunk_overlap,
                "ingestion.embedding.model": config.embedding_model,
                "ingestion.batch_size": config.batch_size,
                "retrieval.strategy": config.retrieval_strategy,
                "retrieval.top_k": config.top_k,
                "retrieval.distance_threshold": config.distance_threshold,
                "service.host": config.service_host,
                "service.port": config.service_port,
                "service.endpoint": config.service_endpoint,
                "dashboard.host": config.dashboard_host,
                "dashboard.port": config.dashboard_port,
            }
            for key, value in effective.items():
                default_value = defaults.get(key)
                is_dir = key.endswith(".directory")
                if is_dir and isinstance(value, Path):
                    try:
                        display = str(value.relative_to(bundle))
                    except ValueError:
                        display = str(value)
                    is_default = (
                        default_value is not None
                        and value == bundle / Path(default_value)
                    )
                else:
                    display = value
                    is_default = value == default_value
                default_display = default_value
                if is_dir and default_value is not None:
                    default_display = str(default_value)
                settings.append(
                    {
                        "key": key,
                        "value": display,
                        "is_default": is_default,
                        "default_value": default_display,
                    }
                )
        return {
            "generated_at": _utc(self._wall()),
            "instance": state["instance"],
            "config": state["config"],
            "settings": settings,
            "persisted_indexing": state["manifest"].get("indexing"),
            "notes": [CONFIG_NOTE, ENDPOINT_OVERRIDE_NOTE],
        }


def _database_state(state: dict[str, Any]) -> dict[str, Any]:
    manifest = state["manifest"]
    config_status = state["config"].get("status")
    if config_status == "failed":
        return {
            "initialized": "unknown",
            "detail": "cannot determine: the configuration observation failed",
        }
    if config_status != "ok":
        return {
            "initialized": "unknown",
            "detail": "cannot determine: RAG configuration invalid",
        }
    if manifest.get("status") == "transitional":
        return {
            "initialized": "unknown",
            "detail": (
                "manifest in transition during verified active maintenance — "
                "re-evaluated when maintenance completes"
            ),
        }
    if manifest.get("status") == "failed":
        return {
            "initialized": "unknown",
            "detail": "cannot determine: the manifest observation failed",
        }
    if manifest.get("status") == "missing":
        detail = manifest.get("detail") or ""
        if "partially initialized" in detail:
            return {"initialized": False, "detail": detail}
        return {"initialized": False, "detail": "not initialized (no manifest yet)"}
    if manifest.get("status") == "unreadable":
        return {"initialized": False, "detail": "manifest present but unreadable"}
    storage_missing = state["ownership"].get("status") in ("no_storage", "not_a_database")
    if storage_missing:
        return {
            "initialized": False,
            "detail": (
                "manifest present but the storage directory is missing or is "
                "not a database"
            ),
        }
    if state["ownership"].get("status") == "transitional":
        return {
            "initialized": "unknown",
            "detail": (
                "storage in transition during verified active maintenance — "
                "re-evaluated when maintenance completes"
            ),
        }
    return {
        "initialized": True,
        "detail": "manifest and storage present (manifest-derived)",
    }


def _operating_mode(state: dict[str, Any]) -> dict[str, Any]:
    lock = state["lock"]
    state_name = lock.get("state")
    holder = lock.get("holder") or {}
    kind = holder.get("kind")
    if state_name == "unlocked":
        return {
            "mode": "unlocked",
            "detail": "no bundle lock held — idle (not proof of readiness)",
        }
    if state_name is None or state_name == "unknown" and not kind:
        return {"mode": "unknown", "detail": "lock state not yet observed"}
    if kind == "serving":
        return {
            "mode": "serving",
            "detail": (
                f"serving lock held ({state_name}); an active lock is evidence "
                f"the service process holds the bundle — it is not evidence "
                f"that the MCP endpoint responds (see the endpoint observation)"
            ),
        }
    if kind == "maintenance":
        return {
            "mode": "maintenance",
            "detail": (
                f"maintenance lock held ({state_name}); verified maintenance is "
                f"normal — the service is intentionally stopped during maintenance"
            ),
        }
    return {
        "mode": "locked",
        "detail": f"lock held (kind unknown/legacy), state {state_name}",
    }


# --------------------------------------------------------------------- alerts

ALERT_CATEGORIES = {
    "E1": "Stale or unverifiable lock",
    "E2": "Expected MCP service unavailable",
    "E3": "Invalid configuration",
    "E4": "Invalid knowledge state",
    "E5": "Incompatible indexing configuration",
    "E6": "Pending document changes",
    "E7": "Interrupted maintenance",
}


def _alert(
    alert_id: str,
    severity: str,
    detail: str,
    action: str,
    **extra: Any,
) -> dict[str, Any]:
    payload = {
        "id": alert_id,
        "category": ALERT_CATEGORIES[alert_id],
        "severity": severity,
        "active": True,
        "detail": detail,
        "action": action,
    }
    payload.update(extra)
    return payload


def _inactive(alert_id: str, detail: str) -> dict[str, Any]:
    return {
        "id": alert_id,
        "category": ALERT_CATEGORIES[alert_id],
        "severity": "ok",
        "active": False,
        "detail": detail,
        "action": None,
    }


def derive_alerts(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Derive the (at most seven) alert categories from one snapshot.

    Pure function: alerts come from current observations only, unverified
    checks surface as info/unknown rather than fabricated errors, and
    expected conditions (uninitialized bundle, routine maintenance, a
    legitimately stopped service) never produce critical alerts.
    """

    alerts: list[dict[str, Any]] = []
    lock = state["lock"]
    lock_state = lock.get("state")
    holder = lock.get("holder") or {}

    # E1 — stale or unverifiable lock
    if lock_state in ("stale", "unknown"):
        alerts.append(
            _alert(
                "E1",
                "warning",
                (
                    f"the bundle lock is {lock_state}: {lock.get('detail')}. Its "
                    f"presence still blocks every conflicting operation "
                    f"(fail-closed, no expiry)."
                ),
                lock.get("recommended_action")
                or "run 'haai-rag check-lock --bundle <bundle>' and follow its guidance",
                evidence={"holder": holder, "age_seconds": lock.get("age_seconds")},
            )
        )
    else:
        label = (
            "no lock present"
            if lock_state == "unlocked"
            else f"lock held ({lock_state})"
        )
        alerts.append(_inactive("E1", label))

    # E2 — expected MCP service unavailable
    mcp = state["mcp"]
    serving_expected = (
        lock_state is not None
        and lock_state != "unlocked"
        and holder.get("kind") == "serving"
    )
    if serving_expected and lock_state == "stale":
        # The owner of the serving lock is *reliably confirmed gone*: the
        # expected MCP service is verifiably down (owner liveness), whatever
        # endpoint it was serving on.
        endpoint = mcp.get("configured_endpoint")
        alerts.append(
            _alert(
                "E2",
                "critical",
                (
                    f"the serving lock's owner is confirmed gone (stale) — the "
                    f"expected MCP service is down. Endpoint observation at "
                    f"the configured endpoint {endpoint or '(unknown)'}: "
                    f"{mcp.get('status')} ({mcp.get('detail') or '—'})."
                    f" {ENDPOINT_OVERRIDE_NOTE}"
                ),
                "recover the lock ('haai-rag release-lock' per check-lock "
                "guidance), validate the state, then restart the service",
                evidence={
                    "consecutive_failures": mcp.get("consecutive_failures", 0),
                    "endpoint_status": mcp.get("status"),
                },
            )
        )
    elif serving_expected and mcp.get("status") in (
        "unresponsive",
        "unverified_responder",
    ):
        # The serving owner is alive (or unverifiable) but this instance is
        # NOT verified available at its configured endpoint. The actual
        # endpoint of the running process is not observable (CLI overrides),
        # so an unreachable configured endpoint is never, by itself, a
        # verified service failure (F2).
        endpoint = mcp.get("configured_endpoint")
        failures = mcp.get("consecutive_failures", 0)
        age = lock.get("age_seconds") or 0
        startup = (
            " The service may still be starting"
            if lock_state == "active" and (age < STARTUP_GRACE_SECONDS or failures < 2)
            else ""
        )
        if mcp.get("status") == "unverified_responder":
            observation = (
                f"a service responds at the configured endpoint {endpoint} "
                f"but does not identify as this instance"
            )
        else:
            observation = (
                f"the configured endpoint {endpoint} is not responding "
                f"({failures} failed bounded probe(s))"
            )
        alerts.append(
            _alert(
                "E2",
                "warning",
                (
                    f"a serving lock is held (owner {lock_state}) but this "
                    f"instance is not verified available at its configured "
                    f"endpoint: {observation}.{startup} This is not a "
                    f"verified service failure: {ENDPOINT_OVERRIDE_NOTE} "
                    f"Verify the actual endpoint and process before "
                    f"concluding the service has failed."
                ),
                "verify the actual endpoint of the serving process (e.g. its "
                "startup output or process command line), inspect the "
                "service process and logs; follow the normal CLI lifecycle "
                "(stop/maintain/restart)",
                evidence={
                    "consecutive_failures": failures,
                    "endpoint_status": mcp.get("status"),
                    "instance_verified": mcp.get("instance_verified"),
                },
            )
        )
    elif serving_expected and mcp.get("status") == "reachable":
        if mcp.get("instance_verified"):
            alerts.append(
                _inactive(
                    "E2",
                    f"serving lock held and the configured endpoint responds "
                    f"and identifies as this instance under the "
                    f"verified-active serving owner (server "
                    f"'{mcp.get('server_name')}') — availability verified",
                )
            )
        else:
            alerts.append(
                _inactive(
                    "E2",
                    "the configured endpoint responds and identifies as this "
                    "instance, but instance availability is unverified: the "
                    "serving lock's owner cannot be verified from here (see "
                    "the process details)",
                )
            )
    elif serving_expected and mcp.get("status") == "stale":
        alerts.append(
            _inactive(
                "E2",
                f"endpoint observation is stale ({mcp.get('stale_reason')}); "
                f"the next scheduled probe re-establishes it",
            )
        )
    else:
        alerts.append(
            _inactive(
                "E2",
                "service not expected to be running"
                if not serving_expected
                else f"endpoint observation: {mcp.get('status')}",
            )
        )

    # E3 — invalid configuration
    config = state["config"]
    if config.get("status") == "invalid":
        alerts.append(
            _alert(
                "E3",
                "critical",
                f"the bundle configuration is invalid: {config.get('detail')}",
                "correct config.yaml (the same error is shown by 'haai-rag "
                "status --bundle <bundle>') and refresh",
            )
        )
    elif config.get("status") == "ok":
        alerts.append(_inactive("E3", "configuration loads and validates"))
    elif config.get("status") == "failed":
        alerts.append(
            _inactive(
                "E3",
                "configuration not verifiable: the observation failed "
                f"({config.get('detail')}); retried automatically",
            )
        )
    else:
        alerts.append(_inactive("E3", f"configuration not yet observed ({config.get('status')})"))

    # E4 — invalid knowledge state
    manifest = state["manifest"]
    ownership = state["ownership"]
    e4: dict[str, Any] | None = None
    if manifest.get("status") == "transitional":
        e4 = _inactive("E4", manifest.get("detail") or "deferred during active maintenance")
    elif manifest.get("status") == "failed":
        e4 = _inactive(
            "E4",
            "knowledge state not verifiable: the manifest observation failed "
            f"({manifest.get('detail')}); retried automatically",
        )
    elif manifest.get("status") == "unreadable":
        e4 = _alert(
            "E4",
            "critical",
            f"the indexing manifest exists but is unreadable: {manifest.get('detail')}",
            "inspect 'haai-rag status --bundle <bundle>'; follow the existing "
            "build/rebuild guidance before serving",
        )
    elif manifest.get("status") == "missing":
        detail = manifest.get("detail") or ""
        if "partially initialized" in detail:
            e4 = _alert(
                "E4",
                "warning",
                f"partially initialized state: {detail}",
                "inspect the bundle; run 'haai-rag rebuild --bundle <bundle>' "
                "(or 'build' for a fresh bundle)",
            )
        else:
            e4 = _inactive("E4", "not initialized (informational; run 'haai-rag build')")
    else:
        own_status = ownership.get("status")
        if own_status == "transitional":
            e4 = _inactive(
                "E4",
                ownership.get("detail") or "deferred during active maintenance",
            )
        elif own_status == "failed":
            e4 = _inactive(
                "E4",
                "ownership not verifiable: the ownership observation failed "
                f"({ownership.get('detail')}); last-known values are "
                f"labelled and the observation is retried automatically",
            )
        elif own_status in ("foreign", "invalid_marker", "not_a_database"):
            e4 = _alert(
                "E4",
                "critical",
                f"ownership/initialized state problem: {ownership.get('detail')}",
                "inspect 'haai-rag status --bundle <bundle>'; never serve or "
                "maintain state that is not verified as this instance's own",
            )
        elif own_status in ("legacy", "missing_marker"):
            e4 = _alert(
                "E4",
                "warning",
                f"ownership not established: {ownership.get('detail')}",
                "verify with 'haai-rag status', then run 'haai-rag adopt "
                "--bundle <bundle>'",
            )
        elif own_status == "no_storage":
            e4 = _alert(
                "E4",
                "warning",
                "the manifest is present but the storage directory is missing",
                "inspect 'haai-rag status --bundle <bundle>'; run 'haai-rag "
                "rebuild' to regenerate a consistent state",
            )
        else:
            e4 = _inactive("E4", "manifest readable, ownership verified")
    if e4 is not None:
        alerts.append(e4)
    else:
        alerts.append(_inactive("E4", "knowledge state not yet observed"))

    # E5 — incompatible indexing configuration
    compatibility = state["compatibility"]
    if compatibility.get("status") == "deferred":
        alerts.append(
            _inactive(
                "E5",
                "indexing compatibility is re-evaluated after the active "
                "maintenance completes",
            )
        )
    elif compatibility.get("status") == "rebuild_required":
        alerts.append(
            _alert(
                "E5",
                "warning",
                f"indexing configuration is incompatible: {compatibility.get('detail')}",
                "stop the service, run 'haai-rag rebuild --bundle <bundle>', "
                "validate with 'haai-rag status', then restart the service",
            )
        )
    elif compatibility.get("status") == "reindex_required":
        alerts.append(
            _alert(
                "E5",
                "warning",
                f"chunking settings changed since the index was built: "
                f"{compatibility.get('detail')}",
                "stop the service, run 'haai-rag sync --bundle <bundle>' (it "
                "reindexes all documents), validate, then restart",
            )
        )
    elif compatibility.get("status") == "ok":
        alerts.append(_inactive("E5", "indexing configuration compatible with the manifest"))
    elif compatibility.get("status") == "not_initialized":
        alerts.append(_inactive("E5", "not initialized"))
    else:
        alerts.append(
            _inactive("E5", f"cannot evaluate ({compatibility.get('detail')})")
        )

    # E6 — pending document changes
    inventory = state["inventory"]
    inv_status = inventory.get("status")
    added = inventory.get("pending_added") or []
    deleted = inventory.get("pending_deleted") or []
    if inv_status == "ok" and not inventory.get("stale"):
        if added or deleted:
            alerts.append(
                _alert(
                    "E6",
                    "warning",
                    (
                        f"{len(added)} added and {len(deleted)} deleted document "
                        f"path(s) are outstanding since the recorded indexing state "
                        f"({', '.join((added + deleted)[:5])}"
                        f"{'…' if len(added) + len(deleted) > 5 else ''}). "
                        f"{PENDING_CHANGES_NOTE}"
                    ),
                    "stop the service, run 'haai-rag sync --bundle <bundle>', "
                    "validate with 'haai-rag status', then restart the service",
                    evidence={"added": added, "deleted": deleted},
                )
            )
        else:
            alerts.append(
                _inactive(
                    "E6",
                    "no pending path changes (verified against the current "
                    "manifest; same-path replacements not tracked)",
                )
            )
    elif inv_status == "ok" and inventory.get("stale"):
        # Last-known result preserved and clearly labelled (F4): a stale
        # observation is never reported as a verified absence of changes.
        reason = inventory.get("stale_reason") or "outdated"
        observed_at = inventory.get("observed_at") or "—"
        if added or deleted:
            alerts.append(
                _alert(
                    "E6",
                    "warning",
                    (
                        f"last known (stale observation — {reason}): "
                        f"{len(added)} added and {len(deleted)} deleted "
                        f"document path(s) were outstanding as of {observed_at} "
                        f"({', '.join((added + deleted)[:5])}"
                        f"{'…' if len(added) + len(deleted) > 5 else ''}). "
                        f"The inventory will be re-verified when the "
                        f"observation can be refreshed. {PENDING_CHANGES_NOTE}"
                    ),
                    "once the observation can be refreshed, stop the service, "
                    "run 'haai-rag sync --bundle <bundle>', validate with "
                    "'haai-rag status', then restart the service",
                    evidence={
                        "added": added,
                        "deleted": deleted,
                        "stale": True,
                        "stale_reason": reason,
                    },
                )
            )
        else:
            alerts.append(
                _inactive(
                    "E6",
                    f"unverified: the inventory observation is stale ({reason}); "
                    f"last known at {observed_at}: no pending path changes. "
                    f"Verified counts return when the observation is refreshed.",
                )
            )
    elif inv_status == "deferred":
        alerts.append(
            _inactive(
                "E6",
                f"unverified: inventory deferred ({inventory.get('detail')}); "
                f"last-known results return when the observation is refreshed",
            )
        )
    elif inv_status == "failed":
        alerts.append(
            _inactive(
                "E6",
                f"unverified: the inventory observation failed "
                f"({inventory.get('detail')}); retried automatically",
            )
        )
    else:
        alerts.append(
            _inactive("E6", f"inventory {inv_status}: {inventory.get('detail')}")
        )

    # E7 — interrupted maintenance
    interrupted = state["interrupted_maintenance"]
    if interrupted.get("status") == "evidence":
        alerts.append(
            _alert(
                "E7",
                "critical",
                f"existing evidence of incomplete maintenance: {interrupted.get('detail')}",
                "validate/recover via the existing administrator procedure "
                "('haai-rag rebuild --bundle <bundle>') before serving",
            )
        )
    elif interrupted.get("status") == "in_progress":
        alerts.append(
            _inactive(
                "E7",
                "no interruption evidence: the staging manifest belongs to the "
                "verified active rebuild (re-evaluated when it completes)",
            )
        )
    elif interrupted.get("status") == "unverified":
        alerts.append(
            _inactive(
                "E7",
                f"suspected (unverified): {interrupted.get('detail')}",
            )
        )
    elif interrupted.get("status") == "no_evidence":
        alerts.append(_inactive("E7", "no interrupted-rebuild evidence"))
    elif interrupted.get("status") == "failed":
        alerts.append(
            _inactive(
                "E7",
                "interruption evidence not verifiable: the observation "
                f"failed ({interrupted.get('detail')}); retried automatically",
            )
        )
    else:
        alerts.append(_inactive("E7", f"not yet observed ({interrupted.get('status')})"))

    return alerts


def _overall_status(
    alerts: list[dict[str, Any]],
    *,
    failed_sections: list[str] | None = None,
) -> str:
    severities = [a["severity"] for a in alerts if a["active"]]
    if "critical" in severities:
        return "critical"
    if "warning" in severities:
        return "warning"
    if failed_sections or any(
        a["severity"] == "unknown" and a["active"] for a in alerts
    ):
        # An observation failed or is unverifiable: never report plain
        # "ok" health without valid evidence (F3).
        return "unknown"
    if "info" in severities:
        return "info"
    return "ok"


def _overall_summary(
    status: str,
    active: list[dict[str, Any]],
    failed_sections: list[str] | None = None,
) -> str:
    if status == "ok":
        return "No active alerts. Unverified items are listed in the checks below."
    if status == "unknown" and not active:
        return (
            "Monitoring degraded: "
            f"observation failure(s) in {', '.join(failed_sections or [])} — "
            "see the diagnostics; failed checks are retried automatically."
        )
    counts: dict[str, int] = {}
    for alert in active:
        counts[alert["severity"]] = counts.get(alert["severity"], 0) + 1
    parts = [
        f"{count} {severity}" for severity, count in sorted(counts.items())
    ]
    summary = f"Attention required: {', '.join(parts)} active alert(s)."
    if failed_sections:
        summary += (
            f" Additionally, observation failure(s) in "
            f"{', '.join(failed_sections)} (see diagnostics)."
        )
    return summary


def _detailed_checks(state: dict[str, Any]) -> list[dict[str, Any]]:
    lock = state["lock"]
    manifest = state["manifest"]
    ownership = state["ownership"]
    compatibility = state["compatibility"]
    interrupted = state["interrupted_maintenance"]
    mcp = state["mcp"]
    lock_state = lock.get("state")
    if lock.get("status") == "failed":
        lock_status, lock_detail = "failed", "lock diagnosis failed — no conclusion"
    else:
        lock_status_map = {
            "unlocked": ("ok", "free (unlocked) — not proof of readiness"),
            "active": ("ok", f"held by a live owner ({(lock.get('holder') or {}).get('kind')} kind)"),
            "stale": ("warning", "stale — owner confirmed gone; recovery required"),
            "unknown": ("warning", "owner/liveness not verifiable; fails closed"),
        }
        lock_status, lock_detail = lock_status_map.get(
            lock_state or "unknown", ("unknown", "not yet observed")
        )
    rows = [
        {
            "name": "Lock diagnosis",
            "status": lock_status,
            "detail": f"{lock_detail}. {lock.get('detail') or ''}".strip(),
            "observed_at": lock.get("observed_at"),
            "action": lock.get("recommended_action"),
        },
        {
            "name": "Manifest readability",
            "status": {
                "ok": "ok",
                "missing": "info",
                "unreadable": "critical",
                "transitional": "info",
                "failed": "failed",
            }.get(manifest.get("status"), "unknown"),
            "detail": manifest.get("detail"),
            "observed_at": manifest.get("observed_at"),
            "action": None,
        },
        {
            "name": "Ownership",
            "status": {
                "verified": "ok",
                "legacy": "warning",
                "missing_marker": "warning",
                "foreign": "critical",
                "invalid_marker": "critical",
                "not_a_database": "critical",
                "no_storage": "info",
                "transitional": "info",
                "unknown": "unknown",
            }.get(ownership.get("status"), "unknown"),
            "detail": ownership.get("detail"),
            "observed_at": ownership.get("observed_at"),
            "action": None,
        },
        {
            "name": "Configuration validity",
            "status": {
                "ok": "ok",
                "invalid": "critical",
                "failed": "failed",
            }.get(state["config"].get("status"), "unknown"),
            "detail": state["config"].get("detail") or "loads and validates",
            "observed_at": state["config"].get("observed_at"),
            "action": None,
        },
        {
            "name": "Indexing compatibility",
            "status": {
                "ok": "ok",
                "reindex_required": "warning",
                "rebuild_required": "warning",
                "not_initialized": "info",
                "deferred": "info",
            }.get(compatibility.get("status"), "unknown"),
            "detail": compatibility.get("detail"),
            "observed_at": compatibility.get("observed_at"),
            "action": None,
        },
        {
            "name": "Interrupted maintenance",
            "status": {
                "no_evidence": "ok",
                "evidence": "critical",
                "in_progress": "info",
                "unverified": "unknown",
            }.get(interrupted.get("status"), "unknown"),
            "detail": interrupted.get("detail"),
            "observed_at": interrupted.get("observed_at"),
            "action": None,
        },
        {
            "name": "Index consistency",
            "status": "not_verified",
            "detail": state["consistency"].get("detail"),
            "observed_at": None,
            "action": "run 'haai-rag status --bundle <bundle>' with the service "
            "stopped and the bundle idle",
        },
        {
            "name": "MCP endpoint",
            "status": {
                "reachable": "ok",
                "unresponsive": "warning",
                "unverified_responder": "warning",
                "stale": "unknown",
                "not_probed": "info",
                "disabled": "info",
            }.get(mcp.get("status"), "unknown"),
            "detail": mcp.get("detail"),
            "observed_at": mcp.get("observed_at"),
            "action": None,
        },
    ]
    return rows


# ------------------------------------------------------------------- app/CLI

ASSET_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


def _load_assets() -> dict[str, bytes]:
    from importlib.resources import files

    assets: dict[str, bytes] = {}
    package = files("haai_rag")
    for route, (filename, _media) in ASSET_FILES.items():
        assets[route] = (package / "dashboard_assets" / filename).read_bytes()
    return assets


def build_app(observer: DashboardObserver) -> Any:
    """Build the read-only Starlette app for one observer.

    Only instance-bound presentation endpoints exist; everything else is a
    404. There is deliberately no endpoint for arbitrary file reads, bundle
    switching, command execution, database or MCP administration.
    """

    from starlette.applications import Starlette
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse, Response
    from starlette.routing import Route

    assets = _load_assets()

    def asset_response(route: str) -> Response:
        filename, media = ASSET_FILES[route]
        return Response(assets[route], media_type=media)

    async def index(request: Any) -> Response:
        return asset_response("/")

    async def style(request: Any) -> Response:
        return asset_response("/style.css")

    async def script(request: Any) -> Response:
        return asset_response("/app.js")

    async def health(request: Any) -> Response:
        return JSONResponse(await run_in_threadpool(observer.health_payload))

    async def documents(request: Any) -> Response:
        return JSONResponse(await run_in_threadpool(observer.documents_payload))

    async def config(request: Any) -> Response:
        return JSONResponse(await run_in_threadpool(observer.config_payload))

    async def refresh(request: Any) -> Response:
        result = await run_in_threadpool(observer.request_refresh)
        payload = dict(result)
        payload["generated_at"] = _utc(observer._wall())
        return JSONResponse(payload)

    async def not_found(request: Any, exc: Any = None) -> Response:
        return JSONResponse({"error": "not found"}, status_code=404)

    routes = [
        Route("/", index),
        Route("/index.html", index),
        Route("/style.css", style),
        Route("/app.js", script),
        Route("/api/health", health, methods=["GET"]),
        Route("/api/documents", documents, methods=["GET"]),
        Route("/api/config", config, methods=["GET"]),
        Route("/api/refresh", refresh, methods=["POST"]),
    ]

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: Any):
        observer.start()
        try:
            yield
        finally:
            observer.stop()

    from starlette.exceptions import HTTPException

    async def http_exception_handler(request: Any, exc: HTTPException) -> Response:
        return JSONResponse({"error": "not found"}, status_code=exc.status_code)

    return Starlette(
        routes=routes,
        lifespan=lifespan,
        exception_handlers={HTTPException: http_exception_handler},
    )


def _dashboard_settings_degraded(bundle: Path, config_error: ConfigError) -> tuple[str, int]:
    """Resolve only the dashboard section when the RAG configuration is
    invalid (the running dashboard reports the RAG error as alert E3). A
    broken ``dashboard`` section itself means the dashboard cannot resolve
    its own settings and startup is refused with corrective guidance; the
    RAG sections' errors are surfaced as E3 instead."""

    import yaml

    config_path = bundle / CONFIG_FILENAME
    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(
            f"dashboard cannot start: the configuration file {config_path} is "
            f"unreadable ({exc}) and no dashboard settings can be resolved; "
            f"fix the configuration first (full error: {config_error})"
        ) from exc
    section = {} if data is None else data.get("dashboard")
    if section is None:
        section = {}
    if not isinstance(section, dict):
        raise ConfigError(
            f"dashboard cannot start: the 'dashboard' section of {config_path} "
            f"must be a mapping; fix the configuration first (full error: "
            f"{config_error})"
        )
    unknown = sorted(set(section) - {"host", "port"})
    if unknown:
        raise ConfigError(
            f"dashboard cannot start: unknown dashboard key(s) {unknown} in "
            f"{config_path}; allowed keys: ['host', 'port'] (full error: "
            f"{config_error})"
        )
    host = section.get("host", "127.0.0.1")
    if host not in LOOPBACK_HOSTS:
        raise ConfigError(
            f"dashboard cannot start: 'dashboard.host' must be a loopback "
            f"address {list(LOOPBACK_HOSTS)} (the dashboard has no "
            f"authentication; loopback only), got {host!r} (full error: "
            f"{config_error})"
        )
    port = section.get("port", 8500)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError(
            f"dashboard cannot start: 'dashboard.port' must be an integer "
            f"between 1 and 65535, got {port!r} (full error: {config_error})"
        )
    return host, port


def resolve_dashboard_settings(
    bundle_dir: str | Path, *, port: int | None = None
) -> tuple[str, int, ConfigError | None]:
    """Resolve the dashboard bind settings for one launch.

    ``port`` (CLI ``--port``) overrides the configured value for this
    invocation only. Returns ``(host, port, config_error)`` where
    ``config_error`` carries the RAG-configuration error to surface as E3
    when the configuration is otherwise invalid.
    """

    bundle = Path(bundle_dir)
    if not bundle.exists():
        raise ConfigError(f"bundle directory not found: {bundle}")
    if not bundle.is_dir():
        raise ConfigError(f"bundle path is not a directory: {bundle}")
    try:
        config = load_config(bundle)
        return config.dashboard_host, (port if port is not None else config.dashboard_port), None
    except ConfigError as exc:
        host, configured_port = _dashboard_settings_degraded(bundle, exc)
        return host, (port if port is not None else configured_port), exc


def run_dashboard(bundle_dir: str | Path, *, port: int | None = None) -> None:
    """Run the read-only dashboard for one bundle until shutdown.

    An independent foreground process: it never acquires the bundle lock,
    never mutates knowledge state, and Ctrl-C/SIGTERM stops only the
    dashboard and its observations. Bind failures (port in use, invalid
    bind) raise HaaiRagError with corrective guidance.
    """

    host, effective_port, config_error = resolve_dashboard_settings(bundle_dir, port=port)
    if port is not None and not 1 <= port <= 65535:
        raise ConfigError(f"invalid dashboard port {port!r}; must be between 1 and 65535")
    observer = DashboardObserver(bundle_dir)
    app = build_app(observer)

    bundle_display = observer.snapshot()["instance"]["bundle_dir"]
    instance = observer.snapshot()["instance"]
    lines = [
        f"haai-rag dashboard: read-only administrator view for {instance['name']}",
        f"  bundle    : {bundle_display}",
        f"  endpoint  : http://{host if ':' not in host else '[' + host + ']'}:{effective_port}/",
        "  mode      : observation only — no controls, no database access, no locks",
    ]
    if config_error is not None:
        lines.append(
            f"  note      : the RAG configuration is currently invalid ({config_error}); "
            "the dashboard will show it as alert E3"
        )
    lines.append("  stop      : Ctrl-C or SIGTERM (stops only the dashboard)")
    for line in lines:
        print(line, flush=True)

    _run_uvicorn(app, host, effective_port)


def _run_uvicorn(app: Any, host: str, port: int) -> None:
    import signal

    import anyio
    import uvicorn

    async def _serve() -> None:
        config = uvicorn.Config(app, host=host, port=port, log_level="warning")
        server = uvicorn.Server(config)
        await server.serve()
        if not server.started:
            raise HaaiRagError(
                f"the dashboard could not bind {host}:{port} — the port is "
                f"already in use or binding was denied; choose another port "
                f"(dashboard.port or --port) and try again"
            )

    def _term_to_interrupt(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    previous_term_handler = None
    try:
        previous_term_handler = signal.signal(signal.SIGTERM, _term_to_interrupt)
        anyio.run(_serve)
    except SystemExit:
        raise HaaiRagError(
            f"the dashboard could not bind {host}:{port} — the port is "
            f"already in use or binding was denied; choose another port "
            f"(dashboard.port or --port) and try again"
        ) from None
    finally:
        if previous_term_handler is not None:
            signal.signal(signal.SIGTERM, previous_term_handler)
