"""Generated administrative catalogue (SKILLS-DESIGN.md §5.2).

``CATALOG.md`` is derived from a scan of the editable library and the registry
state. It is a table of contents and lightweight dashboard for administrators
and future admin agents: totals, per-skill navigation links, concise
descriptions, optional category/scope, publication state and honest
validation evidence (unknown, outdated, passed or failed), plus the
diagnostics of every invalid package and any integrity discrepancy. It is
never an access-control list and is never exposed through the researcher MCP
interface.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .frontmatter import SkillMetadata
from .registry import Registry, SkillState

DESCRIPTION_CELL_LIMIT = 300


@dataclass
class Observation:
    """One coherent read-only observation of the library under the shared
    lock: the validated source scan, the registry and the derived
    discrepancies between them."""

    scan: Any
    registry: Registry | None
    registry_error: str | None = None
    missing_snapshots: list[str] | None = None
    corrupt_snapshots: dict[str, str] | None = None
    unsafe_entries: dict[str, str] | None = None
    published_metadata: dict[str, SkillMetadata] | None = None
    orphan_staging: list[str] | None = None
    orphan_snapshots: list[str] | None = None
    unexpected_entries: list[str] | None = None
    observed_at: str | None = None

    def entry(self, name: str) -> SkillState | None:
        return self.registry.get(name) if self.registry else None

    def is_dirty(self, name: str) -> bool:
        entry = self.entry(name)
        package = self.scan.by_name(name)
        if entry is None or not entry.is_published or package is None or not package.exists:
            return False
        return package.checksum != entry.checksum

    def source_missing(self, name: str) -> bool:
        entry = self.entry(name)
        package = self.scan.by_name(name)
        return bool(entry and entry.is_published and (package is None or not package.exists))

    def counts(self) -> dict[str, int]:
        packages = {package.name: package for package in self.scan.packages}
        published = [entry for entry in (self.registry.published if self.registry else [])]
        return {
            "total": len(packages),
            "valid": self.scan.valid_count,
            "invalid": self.scan.invalid_count,
            "published": len(published),
            "published_missing_source": sum(1 for entry in published if self.source_missing(entry.name)),
            "published_dirty": sum(1 for entry in published if self.is_dirty(entry.name)),
            "published_source_invalid": sum(
                1
                for entry in published
                if entry.name in packages and packages[entry.name].exists and not packages[entry.name].valid
            ),
            "unpublished": sum(1 for name in packages if not (self.entry(name) and self.entry(name).is_published)),
            "orphan_staging": len(self.orphan_staging or []),
            "orphan_snapshots": len(self.orphan_snapshots or []),
            "missing_snapshots": len(self.missing_snapshots or []),
            "corrupt_snapshots": len(self.corrupt_snapshots or {}),
            "unsafe_entries": len(self.unsafe_entries or {}),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "observed_at": self.observed_at,
            "counts": self.counts(),
            "packages": self.scan.to_dict()["packages"],
            "registry": self.registry.to_dict() if self.registry else None,
            "registry_error": self.registry_error,
            "missing_snapshots": self.missing_snapshots or [],
            "corrupt_snapshots": self.corrupt_snapshots or {},
            "unsafe_entries": self.unsafe_entries or {},
            "orphan_staging": self.orphan_staging or [],
            "orphan_snapshots": self.orphan_snapshots or [],
            "unexpected_entries": self.unexpected_entries or [],
        }


def _cell(text: str | None, limit: int | None = DESCRIPTION_CELL_LIMIT) -> str:
    text = (text or "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
    if limit and len(text) > limit:
        return text[: limit - 1] + "…"
    return text or "—"


def _link(name: str, package, source_dir: Path, catalogue_path: Path) -> str:
    if package is None or not package.exists:
        return f"{name} (source missing)"
    skill_md = source_dir / name / "SKILL.md"
    if not skill_md.is_file():
        return f"{name} (SKILL.md missing)"
    target = Path(os.path.relpath(skill_md, catalogue_path.parent)).as_posix()
    return f"[{name}]({target})"


def _publication_cell(observation: Observation, name: str) -> str:
    entry = observation.entry(name)
    if entry is None or not entry.is_published:
        return "Unpublished"
    if name in (observation.unsafe_entries or {}):
        return "Published — **UNSAFE STATE** (not served; see Diagnostics)"
    parts = [f"Published — revision `{entry.revision[:12]}`"]
    if name in (observation.corrupt_snapshots or {}):
        parts.append("**SNAPSHOT CORRUPT** (not served; republish or unpublish)")
    elif name in (observation.missing_snapshots or []):
        parts.append("**SNAPSHOT MISSING** (not served; republish or unpublish)")
    if entry.published_at:
        parts.append(f"published {entry.published_at}")
    if observation.source_missing(name):
        parts.append("**SOURCE MISSING** (active snapshot retained until explicit maintenance)")
    elif observation.is_dirty(name):
        parts.append("**source modified** since publication (republish to update)")
    package = observation.scan.by_name(name)
    if package is not None and package.exists and not package.valid:
        parts.append(f"**source invalid** ({len(package.errors)} validation error(s))")
    return "; ".join(parts)


def _validation_cell(observation: Observation, name: str) -> str:
    package = observation.scan.by_name(name)
    entry = observation.entry(name)
    if package is None or not package.exists:
        return "Source missing"
    if not package.valid:
        detail = f"Failed ({len(package.errors)} error(s))"
    else:
        detail = "Passed"
    record = entry.validation if entry else None
    if not record or record.get("checksum") != package.checksum:
        if record and record.get("checked_at"):
            return f"Not validated for current content (last checked {record['checked_at']})"
        return "Not yet validated"
    verdict = "Passed" if record.get("ok") else f"Failed ({len(record.get('errors') or [])} error(s))"
    return f"{verdict} (checked {record.get('checked_at')})"


def render_catalogue(observation: Observation, config, generated_at: str) -> str:
    """Render the catalogue Markdown for one observation."""

    counts = observation.counts()
    lines = [
        f"# Skills Library catalogue — {config.name}",
        "",
        f"Generated by `haai-skills` at {generated_at}; do not edit by hand. Editable packages live in "
        f"`{config.source_dir.name}/`; run `haai-skills refresh` after manual changes. This catalogue is an "
        f"administrative view, not an access-control list.",
        "",
        "## Overview",
        "",
        "| Metric | Count |",
        "| --- | --- |",
        f"| Packages in `{config.source_dir.name}/` | {counts['total']} |",
        f"| Valid packages | {counts['valid']} |",
        f"| Invalid packages | {counts['invalid']} |",
        f"| Published skills | {counts['published']} |",
        f"| Unpublished packages (never published or withdrawn) | {counts['unpublished']} |",
        f"| Published, source modified since publication | {counts['published_dirty']} |",
        f"| Published, source invalid | {counts['published_source_invalid']} |",
        f"| Published, source missing | {counts['published_missing_source']} |",
        f"| Missing active snapshots | {counts['missing_snapshots']} |",
        f"| Corrupt active snapshots | {counts['corrupt_snapshots']} |",
        f"| Unsafe published entries | {counts['unsafe_entries']} |",
        f"| Orphaned staging directories | {counts['orphan_staging']} |",
        f"| Orphaned snapshot directories | {counts['orphan_snapshots']} |",
        "",
        "## Skills",
        "",
        "| Skill | Description | Category / scope | Publication | Validation |",
        "| --- | --- | --- | --- | --- |",
    ]
    names = sorted({package.name for package in observation.scan.packages} | set(observation.registry.skills if observation.registry else {}))
    for name in names:
        package = observation.scan.by_name(name)
        entry = observation.entry(name)
        if package is not None and package.metadata is not None:
            description = package.metadata.description
        elif entry is not None and entry.metadata:
            description = entry.metadata.get("description")
        else:
            description = None
        category = None
        scope = None
        if package is not None and package.metadata is not None:
            category, scope = package.metadata.category, package.metadata.scope
        elif entry is not None and entry.metadata:
            category, scope = entry.metadata.get("category"), entry.metadata.get("scope")
        scope_cell = " / ".join(part for part in (category, scope) if part) if (category or scope) else None
        lines.append(
            "| "
            + " | ".join(
                (
                    _link(name, package, config.source_dir, config.catalogue_path),
                    _cell(description),
                    _cell(scope_cell, 80),
                    _publication_cell(observation, name),
                    _validation_cell(observation, name),
                )
            )
            + " |"
        )
    lines.extend(["", "## Diagnostics", ""])
    any_diagnostic = False
    for package in observation.scan.packages:
        if not package.errors and not package.warnings:
            continue
        any_diagnostic = True
        lines.append(f"### {package.name}")
        lines.append("")
        for diagnostic in package.errors:
            location = f" ({diagnostic.path})" if diagnostic.path else ""
            lines.append(f"- error `{diagnostic.code}`{location}: {diagnostic.message}")
        for diagnostic in package.warnings:
            location = f" ({diagnostic.path})" if diagnostic.path else ""
            lines.append(f"- warning `{diagnostic.code}`{location}: {diagnostic.message}")
        lines.append("")
    issues: list[str] = []
    if observation.registry_error:
        issues.append(f"- registry: {observation.registry_error}")
    if observation.registry is None and not observation.registry_error:
        issues.append("- registry: absent (no publication state yet; `haai-skills refresh` creates it)")
    for name in observation.missing_snapshots or []:
        issues.append(f"- integrity: active snapshot of published skill `{name}` is missing — retrieval is refused; republish or unpublish")
    for name, detail in (observation.corrupt_snapshots or {}).items():
        issues.append(f"- integrity: active snapshot of published skill `{name}` does not match its approved revision ({detail}) — retrieval is refused; republish or unpublish")
    for name, detail in (observation.unsafe_entries or {}).items():
        issues.append(f"- integrity: publication state of `{name}` is unsafe ({detail}) — retrieval and maintenance are refused; inspect it manually")
    for path in observation.orphan_staging or []:
        issues.append(f"- leftover: interrupted publication staging directory `{path}` (`haai-skills refresh` retires it)")
    for path in observation.orphan_snapshots or []:
        issues.append(f"- leftover: snapshot directory `{path}` is not referenced by the registry (`haai-skills refresh` retires it)")
    for path in observation.unexpected_entries or []:
        issues.append(f"- unexpected or ambiguous entry in the published tree: `{path}` (never removed automatically; inspect it manually)")
    if issues:
        any_diagnostic = True
        lines.extend(["### Library state", ""] + issues + [""])
    if not any_diagnostic:
        lines.append("No validation findings or integrity discrepancies.")
        lines.append("")
    return "\n".join(lines)
