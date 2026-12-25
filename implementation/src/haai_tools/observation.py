"""Read-only observation of one library, and discovery of callable tools."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from .config import Config
from .coordination import ACTIVE, Execution, classify, observation_lock, owner_alive, read_executions
from .errors import StateError
from .manifest import ToolDefinition, valid_package_name
from .package import LibraryReport, validate_library
from .registry import PUBLISHED, WITHDRAWING, Registry, ToolState, read_registry, utc_now
from .snapshot import CORRUPT, MISSING, UNSAFE, SnapshotCheck, inspect_snapshot, is_owned_snapshot, is_staging_name


@dataclass(frozen=True)
class PublishedTool:
    """One callable tool, described only by its verified snapshot."""

    package: str
    revision: str
    definition: ToolDefinition


def discover(config: Config) -> tuple[list[PublishedTool], dict[str, str]]:
    """Every tool that may be advertised now, and why others may not.

    Snapshots are verified without a lock; a second look at the registry then
    drops whatever was withdrawn or replaced meanwhile. Raises StateError when
    the registry or the execution state is invalid."""

    def look() -> tuple[dict[str, ToolState], set[str]]:
        with observation_lock(config):
            registry = read_registry(config)
            uncertain = {item.tool for item in read_executions(config).values() if not owner_alive(item)}
        return ({entry.name: entry for entry in registry.active} if registry else {}), uncertain

    entries, _ = look()
    checks = {name: inspect_snapshot(config, entry) for name, entry in entries.items() if entry.state == PUBLISHED}
    current, uncertain = look()
    tools: list[PublishedTool] = []
    unavailable: dict[str, str] = {}
    for name, entry in current.items():
        check = checks.get(name)
        if entry.state == WITHDRAWING:
            unavailable[name] = "withdrawing"
        elif check is None or entries[name].revision != entry.revision:
            unavailable[name] = "published while the library was being read"
        elif not check.ok:
            unavailable[name] = f"{check.state}: {check.detail}"
        elif name in uncertain:
            unavailable[name] = "a previous execution is not verifiably finished"
        else:
            tools.append(PublishedTool(name, str(entry.revision), check.definition))
    return tools, unavailable


@dataclass
class Observation:
    """One read-only view of source, publication state and executions."""

    scan: LibraryReport
    registry: Registry | None
    registry_error: str | None = None
    executions_error: str | None = None
    checks: dict[str, SnapshotCheck] = field(default_factory=dict)
    executions: list[tuple[Execution, str]] = field(default_factory=list)
    orphan_staging: list[str] = field(default_factory=list)
    orphan_snapshots: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)
    observed_at: str = field(default_factory=utc_now)

    def entry(self, name: str) -> ToolState | None:
        return self.registry.get(name) if self.registry else None

    def names(self) -> list[str]:
        return sorted({item.name for item in self.scan.packages} | set(self.registry.tools if self.registry else {}))

    def in_state(self, state: str) -> dict[str, str]:
        """Active entries whose snapshot has this state, with the detail."""

        return {name: check.detail for name, check in self.checks.items() if check.state == state}

    def source_state(self, name: str) -> str | None:
        """How the source of an active tool differs from its snapshot."""

        entry, package = self.entry(name), self.scan.by_name(name)
        if entry is None or not entry.is_active:
            return None
        if package is None:
            return "missing"
        if not package.valid:
            return "invalid"
        return "modified" if package.checksum != entry.checksum else None

    @property
    def unresolved(self) -> list[tuple[Execution, str]]:
        return [(record, state) for record, state in self.executions if state != ACTIVE]

    @property
    def healthy(self) -> bool:
        return not (
            self.registry_error
            or self.executions_error
            or any(not check.ok for check in self.checks.values())
            or self.unresolved
            or self.orphan_staging
            or self.orphan_snapshots
            or self.unexpected
        )

    def counts(self) -> dict[str, int]:
        states = [entry.state for entry in self.registry.tools.values()] if self.registry else []
        sources = [self.source_state(name) for name in self.names()]
        return {
            "packages": len(self.scan.packages),
            "valid": self.scan.valid_count,
            "invalid": self.scan.invalid_count,
            "published": states.count(PUBLISHED),
            "withdrawing": states.count(WITHDRAWING),
            "source_modified": sources.count("modified"),
            "source_invalid": sources.count("invalid"),
            "source_missing": sources.count("missing"),
            "missing_snapshots": len(self.in_state(MISSING)),
            "corrupt_snapshots": len(self.in_state(CORRUPT)),
            "unsafe_entries": len(self.in_state(UNSAFE)),
            "active_executions": len(self.executions) - len(self.unresolved),
            "unresolved_executions": len(self.unresolved),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "observed_at": self.observed_at,
            "integrity_ok": self.healthy,
            "counts": self.counts(),
            "packages": self.scan.to_dict()["packages"],
            "registry": self.registry.to_dict() if self.registry else None,
            "registry_error": self.registry_error,
            "executions_error": self.executions_error,
            "missing_snapshots": self.in_state(MISSING),
            "corrupt_snapshots": self.in_state(CORRUPT),
            "unsafe_entries": self.in_state(UNSAFE),
            "executions": [
                {"id": item.id, "tool": item.tool, "revision": item.revision, "host": item.host.hostname, "state": state}
                for item, state in self.executions
            ],
            "orphan_staging": self.orphan_staging,
            "orphan_snapshots": self.orphan_snapshots,
            "unexpected_entries": self.unexpected,
        }


def _survey_published(config: Config, view: Observation) -> None:
    """Sort everything below ``published/`` that is not an active snapshot
    into provably HAAI-owned leftovers and unexpected entries. Another
    snapshot of a tool whose registry entry is absent, damaged or in use might
    be the approved one, so it is only reported."""

    root = config.published_dir
    if config.location_problem(root):
        view.unexpected.append(config.relative(root))
        return
    if not root.exists():
        return
    in_use = {record.tool for record, _ in view.executions}
    for tool_dir in sorted(root.iterdir()):
        if tool_dir.is_symlink() or not tool_dir.is_dir() or not valid_package_name(tool_dir.name):
            view.unexpected.append(config.relative(tool_dir))
            continue
        check = view.checks.get(tool_dir.name)
        clear = (
            view.registry is not None
            and not view.executions_error
            and tool_dir.name not in in_use
            and (check is None or check.ok)
        )
        children = sorted(tool_dir.iterdir())
        for child in children:
            if check is not None and check.state != UNSAFE and child == check.path:
                continue
            rel = config.relative(child)
            if is_staging_name(child.name) and child.is_dir() and not child.is_symlink():
                view.orphan_staging.append(rel)
            elif clear and is_owned_snapshot(config, child):
                view.orphan_snapshots.append(rel)
            else:
                view.unexpected.append(rel)
        if not children and clear and check is None:
            view.orphan_snapshots.append(config.relative(tool_dir))


def observe(config: Config) -> Observation:
    """Observe the library without changing anything."""

    view = Observation(scan=validate_library(config), registry=None)
    records: list[Execution] = []
    with observation_lock(config):
        try:
            view.registry = read_registry(config)
        except StateError as exc:
            view.registry_error = str(exc)
        try:
            records = list(read_executions(config).values())
        except StateError as exc:
            view.executions_error = str(exc)
    view.checks = {entry.name: inspect_snapshot(config, entry) for entry in (view.registry.active if view.registry else [])}
    view.executions = [(record, classify(record)) for record in records]
    _survey_published(config, view)
    catalogue = config.catalogue_path
    if os.path.lexists(catalogue) and config.location_problem(catalogue, file=True):
        view.unexpected.append(config.relative(catalogue))
    return view
