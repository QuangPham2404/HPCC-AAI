"""Maintenance operations: observation, refresh, publish, unpublish and status.

Publication (SKILLS-DESIGN.md §6) builds an independent copy of one skill
package at publication time — the *active snapshot* — and records it in the
registry; the editable source is never served. Every mutating operation holds
the instance's exclusive lock for its whole duration and follows the same
sequence:

1. Load the registry (fail before touching anything when it is invalid).
2. Validate the requested source package.
3. Stage an independent copy under ``published/<name>/.staging-*`` and
   validate exactly that staged material; compute its deterministic SHA-256
   content checksum (the revision identifier).
4. Move the staged copy to its immutable final location
   ``published/<name>/<revision>`` (never over an active snapshot in place).
5. Activate the revision by atomically replacing the registry
   (:func:`haai_skills.registry.write_registry`).
6. Regenerate the derived catalogue and retire the previous revision when it
   is no longer referenced.

Failures before activation preserve the previous valid state; failures after
activation (catalogue generation, retirement) are reported accurately and
repaired by ``refresh``. Unpublish deactivates the registry entry first, so
access is removed before the snapshot is retired. ``refresh`` reconciles the
registry with the filesystem (validation evidence, removed unpublished
entries, interrupted-operation leftovers) and never publishes, unpublishes or
replaces an active snapshot.
"""

from __future__ import annotations

import os
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .catalogue import Observation, render_catalogue
from .config import Config
from .errors import PublicationError, StateError
from .frontmatter import SKILL_FILENAME, SkillMetadata
from .locking import lock_is_free, maintenance_lock, read_lock
from .registry import (
    PUBLISHED,
    UNPUBLISHED,
    Registry,
    SkillState,
    load_registry,
    utc_now,
    write_registry,
)
from .snapshot import snapshot_metadata
from .validation import LibraryReport, PackageReport, validate_library, validate_package

STAGING_PREFIX = ".staging-"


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


def _snapshot_dir(config: Config, entry: SkillState) -> Path:
    return config.bundle_dir / entry.snapshot


def _snapshot_intact(config: Config, entry: SkillState) -> bool:
    snapshot = _snapshot_dir(config, entry)
    try:
        published_root = config.published_dir.resolve()
        resolved = snapshot.resolve()
        if not resolved.is_relative_to(published_root):
            return False
        return snapshot.is_dir() and not snapshot.is_symlink() and (snapshot / SKILL_FILENAME).is_file()
    except OSError:
        return False


def _list_published_tree(config: Config, registry: Registry | None) -> tuple[list[str], list[str], list[str]]:
    """Return (orphan staging, orphan snapshots, unexpected entries) found
    under the published directory, relative to the bundle."""

    staging: list[str] = []
    orphans: list[str] = []
    unexpected: list[str] = []
    root = config.published_dir
    if not root.exists():
        return staging, orphans, unexpected

    def rel(path: Path) -> str:
        return Path(os.path.relpath(path, config.bundle_dir)).as_posix()

    for skill_dir in sorted(root.iterdir()):
        if skill_dir.is_symlink() or not skill_dir.is_dir():
            unexpected.append(rel(skill_dir))
            continue
        entry = registry.get(skill_dir.name) if registry else None
        active = entry.revision if entry is not None and entry.is_published else None
        for child in sorted(skill_dir.iterdir()):
            if child.name.startswith(STAGING_PREFIX):
                staging.append(rel(child))
            elif child.is_dir() and not child.is_symlink() and child.name != active:
                orphans.append(rel(child))
            elif child.name != active:
                unexpected.append(rel(child))
        if entry is None and not any(skill_dir.iterdir()):
            orphans.append(rel(skill_dir))
    return staging, orphans, unexpected


def observe_unlocked(config: Config) -> Observation:
    """Build one coherent observation without taking the shared lock (the
    caller already holds the exclusive lock, or wraps this in
    :func:`observe`)."""

    scan = validate_library(config.source_dir, config)
    registry: Registry | None = None
    registry_error: str | None = None
    try:
        registry = load_registry(config.registry_path)
    except StateError as exc:
        registry_error = str(exc)
    missing = [
        entry.name for entry in (registry.published if registry else []) if not _snapshot_intact(config, entry)
    ]
    staging, orphans, unexpected = _list_published_tree(config, registry)
    return Observation(
        scan=scan,
        registry=registry,
        registry_error=registry_error,
        missing_snapshots=missing,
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
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _retire_orphans(config: Config, observation: Observation) -> tuple[list[str], list[str]]:
    """Retire interrupted-publication leftovers under the exclusive lock:
    staging directories and snapshot directories the (readable) registry does
    not reference. Unexpected entries are never touched; every retirement is
    reported by the refresh output."""

    retired: list[str] = []
    errors: list[str] = []
    targets = list(observation.orphan_staging or []) + list(observation.orphan_snapshots or [])
    for rel in targets:
        path = config.bundle_dir / rel
        try:
            _retire_path(path)
            retired.append(rel)
        except OSError as exc:
            errors.append(f"{rel}: {exc}")
    return retired, errors


def refresh(config: Config) -> RefreshReport:
    """Reconcile registry and catalogue with the filesystem. Never publishes,
    unpublishes or replaces an active snapshot."""

    with maintenance_lock(config, operation="refresh"):
        observation = observe_unlocked(config)
        if observation.registry_error:
            raise StateError(f"cannot refresh: {observation.registry_error}")
        registry = observation.registry or Registry()
        report = RefreshReport(registry_path=config.registry_path, catalogue_path=config.catalogue_path)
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
                metadata = snapshot_metadata(config, entry)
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
    skill_dir.mkdir(parents=True, exist_ok=True)
    staged = skill_dir / f"{STAGING_PREFIX}{os.getpid()}-{secrets.token_hex(6)}"
    if staged.exists():
        raise PublicationError(f"staging path already exists: {staged}")
    shutil.copytree(source, staged, symlinks=True)
    return staged


def publish(config: Config, name: str) -> PublishReport:
    """Validate, stage, validate the staged copy, activate and retire."""

    with maintenance_lock(config, operation=f"publish {name}"):
        registry = load_registry(config.registry_path)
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
            and _snapshot_intact(config, previous)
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
                final = config.published_dir / name / revision
                if final.exists():
                    _retire_path(final)
                os.rename(staged, final)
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
                snapshot=Path(os.path.relpath(final, config.bundle_dir)).as_posix(),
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
        try:
            write_catalogue(config, observe_unlocked(config))
        except OSError as exc:
            report.catalogue_error = str(exc)
        if not report.already_current and previous_revision and previous_revision != report.revision:
            old = config.published_dir / name / previous_revision
            if old.exists():
                try:
                    _retire_path(old)
                    report.retired_previous = True
                except OSError as exc:
                    report.notes.append(
                        f"previous revision could not be retired: {exc}; 'haai-skills refresh' retries"
                    )
        return report


def unpublish(config: Config, name: str) -> UnpublishReport:
    """Remove access first (registry deactivation), then retire the snapshot."""

    with maintenance_lock(config, operation=f"unpublish {name}"):
        registry = load_registry(config.registry_path)
        entry = registry.get(name) if registry else None
        report = UnpublishReport(name=name, changed=False)
        if entry is None or not entry.is_published:
            report.notes.append(f"{name!r} is not published; nothing to do")
            return report
        assert entry.snapshot is not None
        old_snapshot = config.bundle_dir / entry.snapshot
        old_rel = entry.snapshot
        entry.state = UNPUBLISHED
        entry.revision = None
        entry.checksum = None
        entry.snapshot = None
        entry.unpublished_at = utc_now()
        registry.upsert(entry)
        write_registry(registry, config.registry_path)
        report.changed = True
        try:
            write_catalogue(config, observe_unlocked(config))
        except OSError as exc:
            report.catalogue_error = str(exc)
        try:
            if old_snapshot.exists():
                _retire_path(old_snapshot)
                report.retired_snapshot = old_rel
        except OSError as exc:
            report.notes.append(f"snapshot {old_rel} could not be retired: {exc}; 'haai-skills refresh' retries")
        return report


def status(config: Config) -> StatusReport:
    """Read-only maintenance report under the shared lock."""

    from .serve import probe_service

    observation = observe(config)
    integrity_ok = not (
        observation.registry_error
        or observation.missing_snapshots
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
