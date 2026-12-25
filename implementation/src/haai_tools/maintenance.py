"""Administrator mutations: refresh, publish and unpublish (TOOLS-DESIGN.md §6).

- **publish** validates the source, copies it to a private staging directory,
  validates exactly that copy, moves it to ``<published>/<package>/<revision>``
  and activates it by replacing the registry. An active tool is never
  replaced: it must be withdrawn first.
- **unpublish** closes admission, waits without holding a lock until every
  admitted execution is verifiably finished, records the withdrawal and only
  then deletes the snapshot. If that wait fails or the command is interrupted
  the tool stays ``withdrawing`` — closed, with its snapshot intact — and the
  same command continues later.
- **refresh** records validation evidence, regenerates the catalogue and
  removes provably owned leftovers. It never publishes or withdraws.

Nothing here executes package content. The catalogue is derived: a failure to
write it is reported, but does not change the publication outcome.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .catalogue import render_catalogue
from .config import Config
from .coordination import COORDINATION_FILES, assume_idle, maintenance_lock, read_executions, reconcile, state_lock
from .errors import DrainError, HaaiToolsError, PublicationError, StateError
from .files import atomic_write
from .manifest import ToolDefinition
from .observation import observe
from .package import PackageReport, validate_package
from .registry import (
    PUBLISHED, UNPUBLISHED, WITHDRAWING, Registry, ToolState, read_registry, require_safe, utc_now, write_registry,
)
from .snapshot import (
    UNSAFE, SnapshotCheck, copy_package, inspect_snapshot, is_owned_snapshot, retire, snapshot_path, staging_path,
)

_DRAIN_POLL_SECONDS = 0.2


@dataclass
class MaintenanceReport:
    """Actual outcome of one mutation. ``problems`` are parts that failed
    although the reported outcome stands."""

    name: str | None = None
    changed: bool = False
    revision: str | None = None
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    details: dict[str, list[str]] = field(default_factory=dict)


def _require_safe_layout(config: Config) -> None:
    require_safe(config, config.published_dir)
    require_safe(config, config.registry_path, file=True)
    require_safe(config, config.catalogue_path, file=True)
    for filename in COORDINATION_FILES:
        require_safe(config, config.coordination_dir / filename, file=True)


def _remove_if_empty(directory: Path) -> None:
    try:
        directory.rmdir()
    except OSError:
        pass


def _update_catalogue(config: Config, report: MaintenanceReport) -> None:
    try:
        require_safe(config, config.catalogue_path, file=True)
        atomic_write(config.catalogue_path, render_catalogue(observe(config), config).encode("utf-8"))
    except (OSError, HaaiToolsError) as exc:
        report.problems.append(f"the catalogue could not be regenerated ({exc}); run refresh")


def _validation_record(package: PackageReport) -> dict[str, Any]:
    return {"checksum": package.checksum, "ok": package.valid, "errors": len(package.errors), "checked_at": utc_now()}


def _metadata_record(definition: ToolDefinition) -> dict[str, Any]:
    return {"description": definition.description, "runtime": definition.runtime}


def _active_check(config: Config, registry: Registry | None, name: str) -> tuple[ToolState | None, SnapshotCheck | None]:
    """Entry and snapshot check of ``name``; refuses unsafe state before
    anything is touched."""

    require_safe(config, config.published_dir / name)
    entry = registry.get(name) if registry else None
    if entry is None or not entry.is_active:
        return entry, None
    check = inspect_snapshot(config, entry)
    if check.state == UNSAFE:
        raise StateError(
            f"unsafe publication state of {name!r}: {check.detail}; nothing was changed — inspect the registry "
            f"and the published directory, or restore the registry from a backup"
        )
    return entry, check


def refresh(config: Config) -> MaintenanceReport:
    report = MaintenanceReport()
    with maintenance_lock(config):
        _require_safe_layout(config)
        reconcile(config)
        view = observe(config)
        if view.registry_error:
            raise StateError(f"cannot refresh: {view.registry_error}")
        if view.in_state(UNSAFE):
            raise StateError(f"cannot refresh: unsafe publication state of {sorted(view.in_state(UNSAFE))}; nothing was changed")
        registry = view.registry or Registry()
        for package in view.scan.packages:
            entry = registry.get(package.name) or ToolState(package.name)
            entry.validation = _validation_record(package)
            if not entry.is_active:
                entry.metadata = _metadata_record(package.definition) if package.definition else None
            registry.put(entry)
        for name, entry in list(registry.tools.items()):
            if view.scan.by_name(name) is None and not entry.is_active:
                del registry.tools[name]
                report.details.setdefault("removed", []).append(name)
        with state_lock(config):
            write_registry(config, registry)
        for rel in [*view.orphan_staging, *view.orphan_snapshots]:
            path = config.bundle_dir / rel
            try:
                require_safe(config, path)
                if path.parent == config.published_dir:
                    path.rmdir()
                else:
                    retire(path)
                    _remove_if_empty(path.parent)
                report.details.setdefault("retired", []).append(rel)
            except (OSError, StateError) as exc:
                report.problems.append(f"could not remove {rel}: {exc}")
        _update_catalogue(config, report)
        for state in ("modified", "invalid", "missing"):
            names = [name for name in view.names() if view.source_state(name) == state]
            if names:
                report.details[f"published, source {state}"] = names
        invalid = [item.name for item in view.scan.packages if not item.valid]
        report.details.update({key: value for key, value in {"invalid": invalid, "unexpected": view.unexpected}.items() if value})
        report.changed = True
    return report


def publish(config: Config, name: str) -> MaintenanceReport:
    report = MaintenanceReport(name)
    with maintenance_lock(config):
        _require_safe_layout(config)
        registry = read_registry(config)
        entry, check = _active_check(config, registry, name)
        registry = registry or Registry()
        if entry is not None and entry.state == WITHDRAWING:
            raise PublicationError(f"{name!r} is being withdrawn; complete it first with 'haai-tools unpublish {name}'")
        require_safe(config, config.source_dir)
        source = validate_package(config.source_dir / name, config)
        if check is not None:
            if not check.ok:
                raise PublicationError(
                    f"the active snapshot of {name!r} is {check.state} ({check.detail}); "
                    f"withdraw it first with 'haai-tools unpublish {name}', then publish the reviewed source"
                )
            if source.checksum != check.path.name:
                raise PublicationError(
                    f"{name!r} is published at another revision, which stays active; "
                    f"withdraw it first with 'haai-tools unpublish {name}', then publish the reviewed source"
                )
            report.revision = check.path.name
            report.notes.append("already published at this revision; content verified, nothing changed")
            return report
        if not source.valid:
            raise PublicationError(
                f"the source package {name!r} is invalid ({len(source.errors)} error(s)); run 'haai-tools validate' for details"
            )
        revision, definition = _place_snapshot(config, name)
        registry.put(
            ToolState(
                name=name,
                state=PUBLISHED,
                revision=revision,
                checksum=revision,
                snapshot=config.relative(snapshot_path(config, name, revision)),
                published_at=utc_now(),
                validation=_validation_record(source),
                metadata=_metadata_record(definition),
            )
        )
        try:
            with state_lock(config):
                write_registry(config, registry)
        except (OSError, HaaiToolsError) as exc:
            raise PublicationError(
                f"the registry could not be written ({exc}); {name!r} was not published. "
                f"Its unreferenced snapshot is reused by the next publish or removed by refresh"
            ) from exc
        report.changed, report.revision = True, revision
        _update_catalogue(config, report)
    return report


def _place_snapshot(config: Config, name: str) -> tuple[str, ToolDefinition]:
    """Stage, validate exactly the staged copy and move it to its canonical
    location. Returns (revision, approved definition)."""

    tool_dir = config.published_dir / name
    tool_dir.mkdir(parents=True, exist_ok=True)
    require_safe(config, tool_dir)
    staged = staging_path(tool_dir)
    try:
        copy_package(config.source_dir / name, staged, config)
        copy = validate_package(staged, config, name=name)
        if not copy.valid or copy.checksum is None or copy.definition is None:
            raise PublicationError(f"the staged copy of {name!r} is invalid; the source changed during publication — retry")
        final = snapshot_path(config, name, copy.checksum)
        problem = config.location_problem(final)
        if problem:
            raise PublicationError(f"cannot publish {name!r}: {problem}; nothing was changed there — inspect it manually")
        if final.exists():
            if not is_owned_snapshot(config, final):
                raise PublicationError(
                    f"{config.relative(final)} exists and is not a verified snapshot; nothing was changed there — "
                    f"inspect it manually"
                )
            retire(staged)  # verified leftover of an interrupted operation: reuse it
        else:
            staged.rename(final)
        return copy.checksum, copy.definition
    except BaseException:
        if staged.exists():
            retire(staged)
        _remove_if_empty(tool_dir)
        raise


def unpublish(config: Config, name: str, *, assume_idle_host: str | None = None) -> MaintenanceReport:
    report = MaintenanceReport(name)
    with maintenance_lock(config):
        _require_safe_layout(config)
        entry, _ = _active_check(config, read_registry(config), name)
        if entry is None or not entry.is_active:
            report.notes.append("not published; nothing to do")
            return report
        report.revision = entry.revision
        if entry.state == WITHDRAWING:
            report.notes.append(f"continued the withdrawal started {entry.withdrawing_since}")
        else:
            with state_lock(config):  # from here on no call is admitted
                registry = read_registry(config)
                entry = registry.tools[name]
                entry.state, entry.withdrawing_since = WITHDRAWING, utc_now()
                registry.put(entry)
                write_registry(config, registry)
            _update_catalogue(config, report)
            report.problems.clear()  # regenerated below; only the final result matters

    if assume_idle_host is not None:
        count = assume_idle(config, name, assume_idle_host)
        report.notes.append(f"dropped {count} unverifiable execution(s) of host {assume_idle_host!r} as confirmed by the administrator")
    _drain(config, name)

    with maintenance_lock(config):
        _require_safe_layout(config)
        with state_lock(config):
            registry = read_registry(config)
            entry = registry.get(name) if registry else None
            if entry is None or entry.state != WITHDRAWING or entry.revision != report.revision:
                report.notes.append("another command completed this withdrawal")
                return report
            if any(item.tool == name for item in read_executions(config, create=True).values()):
                raise DrainError(f"an execution of {name!r} is still recorded; it stays closed — run the command again")
            registry.put(ToolState(name=name, state=UNPUBLISHED, unpublished_at=utc_now(),
                                   validation=entry.validation, metadata=entry.metadata))
            write_registry(config, registry)
        report.changed = True
        snapshot = snapshot_path(config, name, str(report.revision))  # validated above
        try:
            require_safe(config, snapshot)
            if snapshot.exists():
                retire(snapshot)
        except (OSError, StateError) as exc:
            report.problems.append(f"withdrawn, but the snapshot could not be deleted ({exc}); run refresh, then status")
        _remove_if_empty(snapshot.parent)
        _update_catalogue(config, report)
    return report


def _drain(config: Config, name: str) -> None:
    """Wait, bounded and without a lock, until no execution remains."""

    deadline = time.monotonic() + config.drain_wait_seconds
    while remaining := reconcile(config, name):
        if time.monotonic() >= deadline:
            found = ", ".join(sorted({f"{state} on host {record.host.hostname}" for record, state in remaining}))
            raise DrainError(
                f"{name!r} is closed to new calls, but {len(remaining)} execution(s) are not verifiably finished "
                f"({found}) after {config.drain_wait_seconds:g}s. Its snapshot was kept; run the command again. "
                f"An 'unknown' execution can only be checked on its own host: run the command there or, after "
                f"verifying that nothing of it runs, add '--assume-idle HOST'"
            )
        time.sleep(_DRAIN_POLL_SECONDS)
