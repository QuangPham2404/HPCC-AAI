"""Maintenance operations: observation, refresh, publish, unpublish and status.

Publication (SKILLS-DESIGN.md §6) builds an independent copy of one skill
package at publication time — the *active snapshot* — and records it in the
registry; the editable source is never served. Every mutating operation holds
the instance's exclusive lock for its whole duration and follows the same
sequence:

1. Check the generated layout and the registry entry against the publication
   path policy (:mod:`haai_skills.snapshot`); fail before touching anything
   when the registry is invalid or the skill's state is unsafe.
2. Validate the requested source package.
3. Stage an independent copy under ``published/<name>/.staging-*`` and
   validate exactly that staged material; compute its deterministic SHA-256
   content checksum (the revision identifier).
4. Move the staged copy to its immutable final location
   ``published/<name>/<revision>`` (never over an active snapshot in place).
5. Activate the revision by atomically replacing the registry
   (:func:`haai_skills.registry.write_registry`).
6. Retire the previous revision, which is no longer referenced, and then
   regenerate the derived catalogue from the resulting state.

Failures before activation preserve the previous valid state; failures after
activation (catalogue generation, retirement) are reported accurately and
repaired by ``refresh``. Unpublish deactivates the registry entry first, so
access is removed before the snapshot is retired. ``refresh`` reconciles the
registry with the filesystem (validation evidence, removed unpublished
entries, interrupted-operation leftovers) and never publishes, unpublishes or
replaces an active snapshot.

Deletion is limited to locations HAAI provably owns: the canonical snapshot of
a policy-checked registry entry, strictly named staging directories, and
unreferenced snapshot directories whose content still matches the checksum
they are named after. Anything else below ``published/`` is reported only.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .catalogue import Observation, render_catalogue
from .config import Config
from .errors import PublicationError, StateError
from .frontmatter import SkillMetadata
from .locking import lock_is_free, maintenance_lock, read_lock
from .registry import (
    PUBLISHED,
    UNPUBLISHED,
    Registry,
    SkillState,
    utc_now,
    write_registry,
)
from .snapshot import (
    CORRUPT,
    MISSING,
    UNSAFE,
    SnapshotCheck,
    bundle_relative,
    inspect_snapshot,
    is_owned_snapshot,
    is_staging_name,
    path_problem,
    read_registry,
    require_name,
    require_safe_layout,
    require_safe_path,
    snapshot_path,
    staging_path,
    valid_name,
    valid_revision,
)
from .validation import LibraryReport, PackageReport, validate_library, validate_package


@dataclass
class RefreshReport:
    registry_path: Path
    catalogue_path: Path
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    dirty: list[str] = field(default_factory=list)
    missing_source: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    retired: list[str] = field(default_factory=list)
    retirement_errors: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)
    inconsistent: list[str] = field(default_factory=list)
    catalogue_error: str | None = None

@dataclass
class PublishReport:
    name: str
    revision: str | None
    checksum: str | None
    snapshot: str | None
    previous_revision: str | None
    already_current: bool = False
    retired_previous: bool = False
    catalogue_error: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class UnpublishReport:
    name: str
    changed: bool
    retired_snapshot: str | None = None
    catalogue_error: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class StatusReport:
    observation: Observation
    lock_free: bool
    service: str
    integrity_ok: bool

    def to_dict(self) -> dict[str, Any]:
        data = self.observation.to_dict()
        data["lock_free"] = self.lock_free
        data["service"] = self.service
        data["integrity_ok"] = self.integrity_ok
        return data


def _require_safe_entry(config: Config, registry: Registry | None, name: str) -> SnapshotCheck | None:
    """Policy check before mutating ``name``: its published directory must not
    be redirected and its active entry, if any, must not be unsafe. Returns
    the active snapshot's classification, or None when unpublished."""

    require_safe_path(config, config.published_dir / name)
    entry = registry.get(name) if registry else None
    if entry is None or not entry.is_published:
        return None
    check = inspect_snapshot(config, entry)
    if check.state == UNSAFE:
        raise StateError(_unsafe_message(name, check))
    return check


def _unsafe_message(name: str, check: SnapshotCheck) -> str:
    return (
        f"unsafe publication state of {name!r}: {check.detail}; nothing was changed. "
        f"Inspect the registry and the published directory, or restore the registry from a backup"
    )


def _list_published_tree(
    config: Config, registry: Registry | None, checks: dict[str, SnapshotCheck]
) -> tuple[list[str], list[str], list[str]]:
    """Return (orphan staging, orphan snapshots, unexpected entries) found
    under the published directory, relative to the bundle. The first two
    lists hold only provably HAAI-owned directories, which ``refresh`` may
    retire. While the registry is absent or unreadable, or a skill's active
    snapshot is not intact, its other snapshots may be the approved ones and
    are therefore reported as unexpected instead."""

    staging: list[str] = []
    orphans: list[str] = []
    unexpected: list[str] = []
    root = config.published_dir
    if path_problem(config, root):
        return staging, orphans, [bundle_relative(config, root)]
    if not root.exists():
        return staging, orphans, unexpected

    for skill_dir in sorted(root.iterdir()):
        if skill_dir.is_symlink() or not skill_dir.is_dir() or not valid_name(skill_dir.name):
            unexpected.append(bundle_relative(config, skill_dir))
            continue
        entry = registry.get(skill_dir.name) if registry else None
        check = checks.get(skill_dir.name)
        active = check.path.name if check is not None and check.state != UNSAFE else None
        unambiguous = registry is not None and (check is None or check.ok)
        children = sorted(skill_dir.iterdir())
        for child in children:
            if child.name == active:
                continue
            rel = bundle_relative(config, child)
            if is_staging_name(child.name) and child.is_dir() and not child.is_symlink():
                staging.append(rel)
            elif unambiguous and is_owned_snapshot(config, child):
                orphans.append(rel)
            else:
                unexpected.append(rel)
        if registry is not None and entry is None and not children:
            orphans.append(bundle_relative(config, skill_dir))
    return staging, orphans, unexpected


def observe_unlocked(config: Config) -> Observation:
    """Build one coherent observation without taking the shared lock (the
    caller already holds the exclusive lock, or wraps this in
    :func:`observe`)."""

    scan = validate_library(config.source_dir, config)
    registry: Registry | None = None
    registry_error: str | None = None
    try:
        registry = read_registry(config)
    except StateError as exc:
        registry_error = str(exc)
    checks = {entry.name: inspect_snapshot(config, entry) for entry in (registry.published if registry else [])}
    staging, orphans, unexpected = _list_published_tree(config, registry, checks)
    if path_problem(config, config.catalogue_path, file=True):
        unexpected.append(bundle_relative(config, config.catalogue_path))
    return Observation(
        scan=scan,
        registry=registry,
        registry_error=registry_error,
        missing_snapshots=[name for name, check in checks.items() if check.state == MISSING],
        corrupt_snapshots={name: check.detail for name, check in checks.items() if check.state == CORRUPT},
        unsafe_entries={name: check.detail for name, check in checks.items() if check.state == UNSAFE},
        published_metadata={name: check.metadata for name, check in checks.items() if check.metadata is not None},
        orphan_staging=staging,
        orphan_snapshots=orphans,
        unexpected_entries=unexpected,
        observed_at=utc_now(),
    )


def observe(config: Config) -> Observation:
    """One coherent read-only observation under the shared lock."""

    with read_lock(config):
        return observe_unlocked(config)


def write_catalogue(config: Config, observation: Observation | None = None) -> Path:
    """Render and atomically write the derived catalogue."""

    observation = observation or observe(config)
    text = render_catalogue(observation, config, utc_now())
    from .registry import atomic_write_bytes

    atomic_write_bytes(config.catalogue_path, text.encode("utf-8"))
    return config.catalogue_path


def _validation_record(package: PackageReport) -> dict[str, Any]:
    return {
        "checksum": package.checksum,
        "ok": package.valid,
        "checked_at": utc_now(),
        "errors": [
            {"code": d.code, "message": d.message, "path": d.path} for d in package.errors
        ][:50],
        "warnings": len(package.warnings),
    }


def _metadata_record(metadata: SkillMetadata | None) -> dict[str, Any] | None:
    if metadata is None:
        return None
    data = metadata.to_dict()
    return {key: data[key] for key in ("name", "description", "category", "scope") if key in data}


def _retire_path(path: Path) -> None:
    """Delete one owned directory. It is first renamed to a private staging
    name, so an interrupted deletion never leaves a partial snapshot under a
    revision name and ``refresh`` can finish the removal."""

    if not is_staging_name(path.name):
        doomed = staging_path(path.parent)
        os.rename(path, doomed)
        path = doomed
    shutil.rmtree(path)


def _retire_orphans(config: Config, observation: Observation) -> tuple[list[str], list[str]]:
    """Retire interrupted-publication leftovers under the exclusive lock:
    the HAAI-owned staging and snapshot directories the registry does not
    reference. Unexpected entries are never touched; every retirement is
    reported by the refresh output."""

    retired: list[str] = []
    errors: list[str] = []
    targets = list(observation.orphan_staging or []) + list(observation.orphan_snapshots or [])
    for rel in targets:
        path = config.bundle_dir / rel
        try:
            require_safe_path(config, path)
            if path.parent == config.published_dir:
                path.rmdir()  # an empty skill directory
            else:
                _retire_path(path)
            retired.append(rel)
        except (OSError, StateError) as exc:
            errors.append(f"{rel}: {exc}")
    return retired, errors


def refresh(config: Config) -> RefreshReport:
    """Reconcile registry and catalogue with the filesystem. Never publishes,
    unpublishes or replaces an active snapshot."""

    with maintenance_lock(config, operation="refresh"):
        require_safe_layout(config)
        observation = observe_unlocked(config)
        if observation.registry_error:
            raise StateError(f"cannot refresh: {observation.registry_error}")
        if observation.unsafe_entries:
            names = ", ".join(sorted(observation.unsafe_entries))
            raise StateError(
                f"cannot refresh: unsafe publication state of {names}; nothing was changed. "
                f"Run 'haai-skills status', then inspect the registry and the published directory"
            )
        registry = observation.registry or Registry()
        report = RefreshReport(registry_path=config.registry_path, catalogue_path=config.catalogue_path)
        report.unexpected.extend(observation.unexpected_entries or [])
        report.inconsistent.extend(sorted([*(observation.missing_snapshots or []), *(observation.corrupt_snapshots or {})]))
        seen: set[str] = set()
        for package in observation.scan.packages:
            seen.add(package.name)
            entry = registry.get(package.name)
            if entry is None:
                entry = SkillState(name=package.name, state=UNPUBLISHED)
                registry.upsert(entry)
                report.added.append(package.name)
            else:
                report.updated.append(package.name)
            entry.validation = _validation_record(package)
            if not entry.is_published and package.metadata is not None:
                entry.metadata = _metadata_record(package.metadata)
            if not package.exists:
                continue
            if not package.valid:
                report.invalid.append(package.name)
            if entry.is_published and package.checksum != entry.checksum:
                report.dirty.append(package.name)
        for name in sorted(registry.skills):
            entry = registry.skills[name]
            if entry.is_published:
                # Metadata of a published skill describes its approved
                # snapshot, never the editable source; this also reconciles
                # registries that recorded draft metadata.
                metadata = (observation.published_metadata or {}).get(name)
                if metadata is not None:
                    entry.metadata = _metadata_record(metadata)
            if name in seen:
                continue
            if entry.is_published:
                report.missing_source.append(name)
            else:
                registry.remove(name)
                report.removed.append(name)
        write_registry(registry, config.registry_path)
        retired, errors = _retire_orphans(config, observation)
        report.retired.extend(retired)
        report.retirement_errors.extend(errors)
        try:
            write_catalogue(config, observe_unlocked(config))
        except OSError as exc:
            report.catalogue_error = str(exc)
        return report


def _stage_copy(config: Config, source: Path, name: str) -> Path:
    skill_dir = config.published_dir / name
    require_safe_path(config, skill_dir)
    skill_dir.mkdir(parents=True, exist_ok=True)
    staged = staging_path(skill_dir)
    if os.path.lexists(staged):
        raise PublicationError(f"staging path already exists: {staged}")
    shutil.copytree(source, staged, symlinks=True)
    return staged


def _place_snapshot(config: Config, staged: Path, final: Path, active: SnapshotCheck | None) -> Path | None:
    """Move the validated staged copy to its final location. An occupied
    location is replaced only when it is this skill's own active snapshot
    (corrupt, being explicitly republished) or a verified leftover of an
    interrupted publication. Returns the displaced directory, which stays
    recoverable until the registry has been written; on failure it is put
    back."""

    displaced: Path | None = None
    if os.path.lexists(final):
        require_safe_path(config, final)
        if not (active is not None and active.path == final) and not is_owned_snapshot(config, final):
            raise PublicationError(
                f"cannot publish: {bundle_relative(config, final)} already exists and is not a verified "
                f"snapshot; nothing was activated — inspect it manually"
            )
        displaced = staging_path(final.parent)
        os.rename(final, displaced)
    try:
        os.rename(staged, final)
    except BaseException:
        if displaced is not None:
            os.rename(displaced, final)
        raise
    return displaced


def publish(config: Config, name: str) -> PublishReport:
    """Validate, stage, validate the staged copy, activate and retire. This
    is also the explicit recovery of a missing or corrupt active snapshot."""

    require_name(name)
    with maintenance_lock(config, operation=f"publish {name}"):
        require_safe_layout(config)
        registry = read_registry(config)
        active = _require_safe_entry(config, registry, name)
        if registry is None:
            registry = Registry()
        source = config.source_dir / name
        source_report = validate_package(source, config)
        if not source_report.exists:
            raise PublicationError(f"cannot publish {name!r}: source package not found in {config.source_dir}")
        if not source_report.valid:
            raise PublicationError(
                f"cannot publish {name!r}: the source package is invalid "
                f"({len(source_report.errors)} validation error(s)); run 'haai-skills validate {name}' "
                f"and fix the findings first"
            )
        previous = registry.get(name)
        previous_revision = previous.revision if previous is not None and previous.is_published else None
        displaced: Path | None = None
        report = PublishReport(
            name=name,
            revision=None,
            checksum=None,
            snapshot=None,
            previous_revision=previous_revision,
        )
        if (
            previous is not None
            and previous.is_published
            and previous.checksum == source_report.checksum
            and active is not None
            and active.ok
        ):
            report.already_current = True
            entry = previous
            report.revision = entry.revision
            report.checksum = entry.checksum
            report.snapshot = entry.snapshot
        else:
            staged = _stage_copy(config, source, name)
            try:
                staged_report = validate_package(staged, config, name=name)
                if not staged_report.valid:
                    raise PublicationError(
                        f"cannot publish {name!r}: the staged copy failed validation "
                        f"({len(staged_report.errors)} error(s)); nothing was activated"
                    )
                revision = staged_report.checksum
                if not valid_revision(revision):
                    raise PublicationError(f"cannot publish {name!r}: the staged copy has no content checksum")
                final = snapshot_path(config, name, revision)
                displaced = _place_snapshot(config, staged, final, active)
            except BaseException:
                if staged.exists():
                    shutil.rmtree(staged, ignore_errors=True)
                try:
                    staged.parent.rmdir()
                except OSError:
                    pass
                raise
            entry = SkillState(
                name=name,
                state=PUBLISHED,
                revision=revision,
                checksum=staged_report.checksum,
                snapshot=bundle_relative(config, final),
                published_at=utc_now(),
                validation=_validation_record(source_report),
                metadata=_metadata_record(staged_report.metadata),
            )
            registry.upsert(entry)
            write_registry(registry, config.registry_path)
            report.revision = entry.revision
            report.checksum = entry.checksum
            report.snapshot = entry.snapshot
        if report.already_current:
            entry.validation = _validation_record(source_report)
            metadata = _metadata_record(source_report.metadata)
            if metadata is not None:
                entry.metadata = metadata
            registry.upsert(entry)
            write_registry(registry, config.registry_path)
        if displaced is not None:
            try:
                _retire_path(displaced)
            except OSError as exc:
                report.notes.append(f"replaced content could not be removed: {exc}; 'haai-skills refresh' retries")
        if active is not None and previous_revision != report.revision:
            old = active.path
            if old.exists():
                try:
                    require_safe_path(config, old)
                    _retire_path(old)
                    report.retired_previous = True
                except (OSError, StateError) as exc:
                    report.notes.append(
                        f"previous revision could not be retired: {exc}; run 'haai-skills refresh', then check 'haai-skills status'"
                    )
        try:
            write_catalogue(config, observe_unlocked(config))
        except OSError as exc:
            report.catalogue_error = str(exc)
        return report


def unpublish(config: Config, name: str) -> UnpublishReport:
    """Remove access first (registry deactivation), then retire the snapshot."""

    require_name(name)
    with maintenance_lock(config, operation=f"unpublish {name}"):
        require_safe_layout(config)
        registry = read_registry(config)
        active = _require_safe_entry(config, registry, name)
        entry = registry.get(name) if registry else None
        report = UnpublishReport(name=name, changed=False)
        if entry is None or active is None:
            report.notes.append(f"{name!r} is not published; nothing to do")
            return report
        old_snapshot = active.path
        old_rel = bundle_relative(config, old_snapshot)
        entry.state = UNPUBLISHED
        entry.revision = None
        entry.checksum = None
        entry.snapshot = None
        entry.unpublished_at = utc_now()
        registry.upsert(entry)
        write_registry(registry, config.registry_path)
        report.changed = True
        try:
            if old_snapshot.exists():
                require_safe_path(config, old_snapshot)
                _retire_path(old_snapshot)
                report.retired_snapshot = old_rel
        except (OSError, StateError) as exc:
            report.notes.append(f"snapshot {old_rel} could not be retired: {exc}; run 'haai-skills refresh', then check 'haai-skills status'")
        try:
            old_snapshot.parent.rmdir()  # only succeeds when nothing is left
        except OSError:
            pass
        try:
            write_catalogue(config, observe_unlocked(config))
        except OSError as exc:
            report.catalogue_error = str(exc)
        return report


def status(config: Config) -> StatusReport:
    """Read-only maintenance report under the shared lock."""

    from .serve import probe_service

    observation = observe(config)
    integrity_ok = not (
        observation.registry_error
        or observation.missing_snapshots
        or observation.corrupt_snapshots
        or observation.unsafe_entries
        or observation.orphan_staging
        or observation.orphan_snapshots
        or observation.unexpected_entries
    )
    return StatusReport(
        observation=observation,
        lock_free=lock_is_free(config),
        service=probe_service(config),
        integrity_ok=integrity_ok,
    )
