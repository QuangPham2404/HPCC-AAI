"""Library core facade: one object per configured library instance.

The CLI and the read-only MCP interface are thin adapters over this class
(SKILLS-DESIGN.md §3); all discovery, validation, maintenance and retrieval
logic lives in the library core and is shared by both. One ``Library``
instance is bound to exactly one bundle and never touches another bundle's
state.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config, load_config
from .errors import InvalidRequestError
from .validation import LibraryReport, PackageReport, validate_library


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
