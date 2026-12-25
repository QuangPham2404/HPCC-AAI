"""Library core facade: one object per configured library instance.

The CLI and the MCP service are thin adapters over this core; one ``Library``
is bound to exactly one bundle and never touches another bundle's state.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config, load_config
from .errors import InvalidRequestError, LibraryError
from .manifest import MAX_NAME_CHARS, valid_package_name
from .maintenance import MaintenanceReport, publish, refresh, unpublish
from .observation import Observation, PublishedTool, discover, observe
from .package import LibraryReport, PackageReport, validate_library, validate_package


def require_package_name(name: object) -> str:
    """Refuse anything that is not a plain package name before it is used as
    a path component."""

    if not valid_package_name(name):
        raise InvalidRequestError(
            f"invalid package name {name!r}: expected the package directory name "
            f"(1-{MAX_NAME_CHARS} lowercase letters, digits and single hyphens, starting with a letter)"
        )
    return str(name)


class Library:
    """The library core bound to one bundle directory."""

    def __init__(self, bundle_dir: str | Path) -> None:
        self.config: Config = load_config(bundle_dir)

    def validate(self) -> LibraryReport:
        """Validate every editable package (read-only, never executes)."""

        return validate_library(self.config)

    def validate_one(self, name: str) -> PackageReport:
        """Validate one editable package (read-only, never executes)."""

        require_package_name(name)
        problem = self.config.location_problem(self.config.source_dir)
        if problem:
            raise LibraryError(f"unsafe source library: {problem}")
        return validate_package(self.config.source_dir / name, self.config)

    def refresh(self) -> MaintenanceReport:
        return refresh(self.config)

    def publish(self, name: str) -> MaintenanceReport:
        return publish(self.config, require_package_name(name))

    def unpublish(self, name: str, *, assume_idle_host: str | None = None) -> MaintenanceReport:
        return unpublish(self.config, require_package_name(name), assume_idle_host=assume_idle_host)

    def status(self) -> Observation:
        """Observe the library (read-only)."""

        return observe(self.config)

    def discover(self) -> tuple[list[PublishedTool], dict[str, str]]:
        """Callable tools from verified snapshots, and why others are not."""

        return discover(self.config)
