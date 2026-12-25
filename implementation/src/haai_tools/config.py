"""Per-instance configuration of the HAAI Software Tools Library.

One reusable implementation serves independently deployed, administrator-owned
*bundles* (TOOLS-DESIGN.md §4.1, §9.1): a directory with the editable packages
(``tools/``), an optional ``config.yaml`` and generated state. Relative paths
resolve against the bundle, never the caller's working directory. Unknown
keys, wrong types and values outside their bounds are rejected.

Every library location must lie inside the bundle, be reached without a
symlink and not overlap another one. This is checked here, before a link can be
resolved away, and again at every use (:func:`Config.location_problem`),
because a running service keeps its configuration.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .files import parse_yaml_mapping, path_problem, read_regular

CONFIG_FILENAME = "config.yaml"
COORDINATION_DIRNAME = ".haai-tools"
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")
MAX_CONFIG_BYTES = 64 * 1024

_LIBRARY_DEFAULTS = {
    "source": "tools",
    "published": "published",
    "registry": "registry.json",
    "catalogue": "CATALOG.md",
}
_SERVER_KEYS = ("host", "port", "endpoint")
_INSTANCE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
_ENVIRONMENT_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_ENDPOINT = re.compile(r"(/[A-Za-z0-9._~-]+)+")

# key -> (default, minimum, maximum); an int default accepts integers only.
EXECUTION_BOUNDS: dict[str, tuple[Any, Any, Any]] = {
    "default_timeout_seconds": (5.0, 0.1, 300.0),
    "max_timeout_seconds": (10.0, 0.1, 300.0),
    "max_concurrent_executions": (2, 1, 32),
    "max_calls_per_minute": (30, 1, 6000),
    "max_input_bytes": (64 * 1024, 2, 1024 * 1024),
    "max_output_bytes": (64 * 1024, 2, 8 * 1024 * 1024),
    "cleanup_grace_seconds": (2.0, 0.1, 30.0),
}
LIMIT_BOUNDS: dict[str, tuple[Any, Any, Any]] = {
    "max_packages": (100, 1, 1000),
    "max_package_files": (200, 1, 5000),
    "max_package_bytes": (8 * 1024 * 1024, 1, 256 * 1024 * 1024),
    "lock_wait_seconds": (10.0, 0.1, 120.0),
    "drain_wait_seconds": (30.0, 0.1, 900.0),
}


@dataclass(frozen=True)
class Config:
    """Fully resolved, validated configuration of one library instance."""

    bundle_dir: Path
    config_path: Path | None
    name: str
    source_dir: Path
    published_dir: Path
    registry_path: Path
    catalogue_path: Path
    server_host: str
    server_port: int
    server_endpoint: str
    pass_environment: tuple[str, ...]
    default_timeout_seconds: float
    max_timeout_seconds: float
    max_concurrent_executions: int
    max_calls_per_minute: int
    max_input_bytes: int
    max_output_bytes: int
    cleanup_grace_seconds: float
    max_packages: int
    max_package_files: int
    max_package_bytes: int
    lock_wait_seconds: float
    drain_wait_seconds: float

    @property
    def coordination_dir(self) -> Path:
        """Fixed location of the instance's coordination files."""

        return self.bundle_dir / COORDINATION_DIRNAME

    @property
    def endpoint(self) -> str:
        host = f"[{self.server_host}]" if ":" in self.server_host else self.server_host
        return f"http://{host}:{self.server_port}{self.server_endpoint}"

    def relative(self, path: Path) -> str:
        """Bundle-relative spelling of a location inside the bundle."""

        return path.relative_to(self.bundle_dir).as_posix()

    def location_problem(self, path: Path, *, file: bool = False) -> str | None:
        """The configuration-time symlink check, repeated at a use."""

        return path_problem(self.bundle_dir, path, file=file)

    def settings(self) -> dict[str, Any]:
        """Effective settings, for display."""

        return {
            field.name: str(value) if isinstance(value, Path) else value
            for field in fields(self)
            for value in (getattr(self, field.name),)
        }


def _reject_unknown(mapping: dict[str, Any], allowed: Any, where: str) -> None:
    unknown = sorted(set(mapping) - set(allowed))
    if unknown:
        raise ConfigError(f"unknown {where} key(s) {unknown}; allowed keys: {sorted(allowed)}")


def _section(data: dict[str, Any], key: str, allowed: Any) -> dict[str, Any]:
    value = data.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"'{key}' must be a mapping, got {type(value).__name__}")
    _reject_unknown(value, allowed, f"'{key}'")
    return value


def _bounded(section: dict[str, Any], prefix: str, bounds: dict[str, tuple[Any, Any, Any]]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for key, (default, minimum, maximum) in bounds.items():
        value = section.get(key, default)
        integral = isinstance(default, int)
        if isinstance(value, bool) or not isinstance(value, int if integral else (int, float)):
            raise ConfigError(f"'{prefix}.{key}' must be {'an integer' if integral else 'a number'}, got {value!r}")
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ConfigError(f"'{prefix}.{key}' must be between {minimum} and {maximum}, got {value}")
        values[key] = value if integral else float(value)
    return values


def _canonical_path(value: Any, key: str, bundle: Path) -> Path:
    """Resolve one configured location step by step, refusing symlinks inside
    the bundle. Links outside it are only another spelling of the bundle's own
    location and are followed, unless they lead past the bundle root."""

    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ConfigError(f"'{key}' must be a non-empty path, got {value!r}")
    path = Path(value) if Path(value).is_absolute() else bundle / value
    current = Path(path.anchor)
    for part in path.parts[1:]:
        if part == "..":
            current = current.parent
            continue
        current = current / part
        if not current.is_symlink():
            continue
        target = Path(os.path.realpath(current))
        if current.is_relative_to(bundle) or (target != bundle and target.is_relative_to(bundle)):
            raise ConfigError(
                f"{key}: {current} is a symlink to {target}; library locations must be reached without "
                f"symlinks. Nothing was changed — inspect the link, then remove it or configure the real location"
            )
        current = target
    if current == bundle or not current.is_relative_to(bundle):
        raise ConfigError(f"{key} ({current}) must be a location inside the bundle {bundle}")
    problem = path_problem(bundle, current.parent)
    if problem:
        raise ConfigError(f"{key}: {problem}")
    return current


def _reject_overlap(locations: dict[str, Path]) -> None:
    items = list(locations.items())
    for index, (key, path) in enumerate(items):
        for other_key, other in items[index + 1 :]:
            if path.is_relative_to(other) or other.is_relative_to(path):
                raise ConfigError(f"{key} ({path}) and {other_key} ({other}) must not overlap")


def _server(section: dict[str, Any]) -> tuple[str, int, str]:
    host = section.get("host", "127.0.0.1")
    if host not in LOOPBACK_HOSTS:
        raise ConfigError(
            f"'server.host' must be a loopback address {list(LOOPBACK_HOSTS)}, got {host!r}; "
            f"the service has no authentication — use the approved SSH forwarding for remote access"
        )
    port = section.get("port", 8012)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError(f"'server.port' must be an integer between 1 and 65535, got {port!r}")
    endpoint = section.get("endpoint", "/mcp")
    if not isinstance(endpoint, str) or not _ENDPOINT.fullmatch(endpoint):
        raise ConfigError(f"'server.endpoint' must be a plain path like '/mcp', got {endpoint!r}")
    return host, port, endpoint


def _pass_environment(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > 32:
        raise ConfigError("'execution.pass_environment' must be a list of at most 32 variable names")
    for name in value:
        if not isinstance(name, str) or not _ENVIRONMENT_NAME.fullmatch(name) or name.startswith("HAAI_TOOLS_"):
            raise ConfigError(f"'execution.pass_environment' contains an invalid variable name {name!r}")
    return tuple(value)


def load_config(bundle_dir: str | Path) -> Config:
    """Load, validate and fully resolve the configuration of one library.

    Existence of the configured locations is checked by the operations that
    need them, not here."""

    bundle = Path(bundle_dir)
    if not bundle.is_dir():
        raise ConfigError(f"bundle directory not found or not a directory: {bundle}")
    bundle = bundle.resolve()

    config_path = bundle / CONFIG_FILENAME
    data: dict[str, Any] = {}
    exists = os.path.lexists(config_path)
    if exists:
        problem = path_problem(bundle, config_path, file=True)
        if problem:
            raise ConfigError(f"unsafe configuration file: {problem}")
        try:
            data = parse_yaml_mapping(read_regular(config_path, MAX_CONFIG_BYTES)[0])
        except (OSError, ValueError) as exc:
            raise ConfigError(f"cannot load configuration file {config_path}: {exc}") from exc
    _reject_unknown(data, ("name", "library", "server", "execution", "limits"), "top-level")

    name = data.get("name", bundle.name)
    if not isinstance(name, str) or not _INSTANCE_NAME.fullmatch(name):
        raise ConfigError(
            f"'name' (default: the bundle directory name) must be 1-64 letters, digits, spaces or '._-', got {name!r}"
        )
    library = _section(data, "library", _LIBRARY_DEFAULTS)
    locations = {
        f"library.{key}": _canonical_path(library.get(key, default), f"library.{key}", bundle)
        for key, default in _LIBRARY_DEFAULTS.items()
    }
    _reject_overlap(
        {**locations, "the configuration file": config_path, "the coordination directory": bundle / COORDINATION_DIRNAME}
    )
    problem = path_problem(bundle, bundle / COORDINATION_DIRNAME)
    if problem:
        raise ConfigError(f"unsafe coordination directory: {problem}")
    host, port, endpoint = _server(_section(data, "server", _SERVER_KEYS))
    execution = _section(data, "execution", (*EXECUTION_BOUNDS, "pass_environment"))
    execution_values = _bounded(execution, "execution", EXECUTION_BOUNDS)
    if execution_values["default_timeout_seconds"] > execution_values["max_timeout_seconds"]:
        raise ConfigError("'execution.default_timeout_seconds' must not exceed 'execution.max_timeout_seconds'")

    return Config(
        bundle_dir=bundle,
        config_path=config_path if exists else None,
        name=name,
        source_dir=locations["library.source"],
        published_dir=locations["library.published"],
        registry_path=locations["library.registry"],
        catalogue_path=locations["library.catalogue"],
        server_host=host,
        server_port=port,
        server_endpoint=endpoint,
        pass_environment=_pass_environment(execution.get("pass_environment")),
        **execution_values,
        **_bounded(_section(data, "limits", LIMIT_BOUNDS), "limits", LIMIT_BOUNDS),
    )
