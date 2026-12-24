"""Library core facade: one object per configured library instance.

The CLI and the read-only MCP interface are thin adapters over this class
(SKILLS-DESIGN.md §3); all discovery, validation, maintenance and retrieval
logic lives in the library core and is shared by both. One ``Library``
instance is bound to exactly one bundle and never touches another bundle's
state. Mutation happens only through the maintenance methods (called by the
administrator CLI); the retrieval methods are strictly read-only and serve
active published snapshots only.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config, load_config
from .errors import InvalidRequestError
from .maintenance import (
    PublishReport,
    RefreshReport,
    StatusReport,
    UnpublishReport,
    publish as _publish,
    refresh as _refresh,
    status as _status,
    unpublish as _unpublish,
)
from .retrieval import (
    PublishedSkill,
    SkillDocument,
    SkillFile,
    get_skill as _get_skill,
    get_skill_file as _get_skill_file,
    list_published as _list_published,
)
from .validation import LibraryReport, PackageReport, validate_library

__all__ = [
    "Library",
    "LibraryReport",
    "PackageReport",
    "PublishReport",
    "PublishedSkill",
    "RefreshReport",
    "SkillDocument",
    "SkillFile",
    "StatusReport",
    "UnpublishReport",
]


class Library:
    """The library core bound to one bundle directory."""

    def __init__(self, bundle_dir: str | Path) -> None:
        self.config: Config = load_config(bundle_dir)

    @property
    def bundle_dir(self) -> Path:
        return self.config.bundle_dir

    def scan(self) -> LibraryReport:
        """Discover and validate every package in the editable skills
        directory (deterministic order; invalid packages are surfaced)."""

        return validate_library(self.config.source_dir, self.config)

    def validate(self, name: str | None = None) -> LibraryReport | PackageReport:
        """Validate all packages, or one named package. Read-only: never
        mutates the library and never executes package content."""

        report = self.scan()
        if name is None:
            return report
        package = report.by_name(name)
        if package is None:
            raise InvalidRequestError(
                f"package {name!r} not found in {self.config.source_dir}; nothing to validate"
            )
        return package

    def refresh(self) -> RefreshReport:
        """Reconcile registry and catalogue with the filesystem (never
        publishes, unpublishes or replaces an active snapshot)."""

        return _refresh(self.config)

    def publish(self, name: str) -> PublishReport:
        """Validate, stage and activate one skill's new snapshot."""

        return _publish(self.config, name)

    def unpublish(self, name: str) -> UnpublishReport:
        """Withdraw one skill from publication, retaining editable source."""

        return _unpublish(self.config, name)

    def status(self) -> StatusReport:
        """Read-only maintenance and integrity report."""

        return _status(self.config)

    def list_published(self) -> list[PublishedSkill]:
        """Discovery metadata of every active published skill."""

        return _list_published(self.config)

    def get_skill(self, name: str, expected_revision: str | None = None) -> SkillDocument:
        """Main instructions of the active snapshot of one published skill."""

        return _get_skill(self.config, name, expected_revision)

    def get_skill_file(self, name: str, path: str, expected_revision: str | None = None) -> SkillFile:
        """One permitted supporting text file of the active snapshot."""

        return _get_skill_file(self.config, name, path, expected_revision)
