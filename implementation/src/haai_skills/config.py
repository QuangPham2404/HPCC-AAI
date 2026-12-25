"""Unified per-instance configuration for the HAAI Skills Library.

One reusable implementation serves independently deployed, administrator-
owned libraries (SKILLS-DESIGN.md §4.1, §9.1). Each library — one *bundle*
directory — holds the editable skill packages (``skills/``), an optional
``config.yaml``, and generated state (``published/``, ``registry.json``,
``CATALOG.md`` and instance-scoped coordination files). Unspecified settings
inherit infrastructure defaults; relative paths resolve against the bundle
directory, never the caller's working directory. Nothing about a particular
cluster, scheduler or facility is required or assumed.

Only the approved keys are accepted; unknown keys, wrong types and invalid
ranges are rejected with explicit errors instead of silently falling back.
Path safety is enforced at configuration load time, before any operation:
every configured library path must resolve inside its own bundle, and the
editable source, the published snapshots, the registry and the catalogue
must never overlap, so maintenance can only ever touch this instance's own
state. The generated locations must additionally be reached without any
symlink inside the bundle: they are checked component by component before
anything resolves (and thereby conceals) a link, and
:func:`state_path_problem` repeats the check at every use, because a running
service keeps its configuration.
"""

from __future__ import annotations

import dataclasses
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

CONFIG_FILENAME = "config.yaml"
LOCK_FILENAME = ".haai-skills.lock"

_DEFAULT_SOURCE_DIRECTORY = "skills"
_DEFAULT_PUBLISHED_DIRECTORY = "published"
_DEFAULT_REGISTRY_PATH = "registry.json"
_DEFAULT_CATALOGUE_PATH = "CATALOG.md"

_DEFAULT_SERVER_HOST = "127.0.0.1"
_DEFAULT_SERVER_PORT = 8011
_DEFAULT_SERVER_ENDPOINT = "/mcp"

_DEFAULT_MAX_PACKAGE_BYTES = 64 * 1024 * 1024
_DEFAULT_MAX_PACKAGE_FILES = 5000
_DEFAULT_MAX_FILE_BYTES = 1024 * 1024
_DEFAULT_MAX_SEARCH_RESULTS = 10
_DEFAULT_MAX_QUERY_CHARS = 200
_DEFAULT_LOCK_WAIT_SECONDS = 10.0
_DEFAULT_READ_WAIT_SECONDS = 5.0

_TOP_LEVEL_KEYS = {"name", "library", "server", "limits"}
_LIBRARY_KEYS = {"source", "published", "registry", "catalogue"}
_SERVER_KEYS = {"host", "port", "endpoint"}
_LIMITS_KEYS = {
    "max_package_bytes",
    "max_package_files",
    "max_file_bytes",
    "max_search_results",
    "max_query_chars",
    "lock_wait_seconds",
    "read_wait_seconds",
}


@dataclass(frozen=True)
class Config:
    """Fully resolved, validated configuration for one library instance."""

    bundle_dir: Path
    config_path: Path | None
    name: str
    source_dir: Path
    published_dir: Path
    registry_path: Path
    catalogue_path: Path
    server_host: str = _DEFAULT_SERVER_HOST
    server_port: int = _DEFAULT_SERVER_PORT
    server_endpoint: str = _DEFAULT_SERVER_ENDPOINT
    max_package_bytes: int = _DEFAULT_MAX_PACKAGE_BYTES
    max_package_files: int = _DEFAULT_MAX_PACKAGE_FILES
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES
    max_search_results: int = _DEFAULT_MAX_SEARCH_RESULTS
    max_query_chars: int = _DEFAULT_MAX_QUERY_CHARS
    lock_wait_seconds: float = _DEFAULT_LOCK_WAIT_SECONDS
    read_wait_seconds: float = _DEFAULT_READ_WAIT_SECONDS

    @property
    def lock_path(self) -> Path:
        """Per-instance coordination file; fixed in the bundle root so every
        operation of this instance coordinates on exactly one file."""

        return self.bundle_dir / LOCK_FILENAME

    @property
    def endpoint(self) -> str:
        host = self.server_host if ":" not in self.server_host else f"[{self.server_host}]"
        return f"http://{host}:{self.server_port}{self.server_endpoint}"

    def limits(self) -> dict[str, Any]:
        return {
            "max_package_bytes": self.max_package_bytes,
            "max_package_files": self.max_package_files,
            "max_file_bytes": self.max_file_bytes,
            "max_search_results": self.max_search_results,
            "max_query_chars": self.max_query_chars,
            "lock_wait_seconds": self.lock_wait_seconds,
            "read_wait_seconds": self.read_wait_seconds,
        }


def default_settings() -> dict[str, Any]:
    """Every infrastructure default, for documentation and status display."""

    return {
        "name": None,
        "library.source": _DEFAULT_SOURCE_DIRECTORY,
        "library.published": _DEFAULT_PUBLISHED_DIRECTORY,
        "library.registry": _DEFAULT_REGISTRY_PATH,
        "library.catalogue": _DEFAULT_CATALOGUE_PATH,
        "server.host": _DEFAULT_SERVER_HOST,
        "server.port": _DEFAULT_SERVER_PORT,
        "server.endpoint": _DEFAULT_SERVER_ENDPOINT,
        "limits.max_package_bytes": _DEFAULT_MAX_PACKAGE_BYTES,
        "limits.max_package_files": _DEFAULT_MAX_PACKAGE_FILES,
        "limits.max_file_bytes": _DEFAULT_MAX_FILE_BYTES,
        "limits.max_search_results": _DEFAULT_MAX_SEARCH_RESULTS,
        "limits.max_query_chars": _DEFAULT_MAX_QUERY_CHARS,
        "limits.lock_wait_seconds": _DEFAULT_LOCK_WAIT_SECONDS,
        "limits.read_wait_seconds": _DEFAULT_READ_WAIT_SECONDS,
    }


def _reject_unknown(mapping: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ConfigError(
            f"unknown {where} key(s) {unknown}; allowed keys: {sorted(allowed)}"
        )


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ConfigError(f"'{key}' must be a mapping, got {type(value).__name__}")
    return value


def _positive_int(value: Any, key: str, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"'{key}' must be an integer, got {value!r}")
    if value < minimum:
        raise ConfigError(f"'{key}' must be >= {minimum}, got {value}")
    return value


def _positive_number(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"'{key}' must be a number, got {value!r}")
    number = float(value)
    if number <= 0:
        raise ConfigError(f"'{key}' must be > 0, got {value}")
    return number


def _relative_path(value: Any, key: str, bundle_dir: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{key}' must be a non-empty string, got {value!r}")
    path = Path(value)
    if not path.is_absolute():
        path = bundle_dir / path
    return path


def state_path_problem(bundle_dir: Path, path: Path, *, file: bool = False) -> str | None:
    """Check every existing component from the bundle root to the generated
    ``path``: real directories only, with a regular file at the end if
    ``file``. Returns a description without host paths, or None. A missing
    tail is not a problem."""

    parts = path.relative_to(bundle_dir).parts
    current = bundle_dir
    for index in range(len(parts) + 1):
        if index:
            current = current / parts[index - 1]
        label = current.relative_to(bundle_dir).as_posix() if index else "the bundle directory"
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            return None
        except OSError as exc:
            return f"{label} cannot be inspected ({exc.strerror})"
        if stat.S_ISLNK(mode):
            return f"{label} is a symlink"
        if file and index == len(parts):
            if not stat.S_ISREG(mode):
                return f"{label} is not a regular file"
        elif not stat.S_ISDIR(mode):
            return f"{label} is not a directory"
    return None


def _canonical_state_path(path: Path, key: str, bundle_dir: Path) -> Path:
    """Resolve ``path`` step by step, refusing symlinks inside the bundle.
    Links outside it are only another spelling of the bundle's own location
    and are followed, unless they lead past the bundle root."""

    current = Path(path.anchor)
    for part in path.parts[1:]:
        if part == "..":
            current = current.parent
            continue
        current = current / part
        if not current.is_symlink():
            continue
        target = Path(os.path.realpath(current))
        if current.is_relative_to(bundle_dir) or (target != bundle_dir and target.is_relative_to(bundle_dir)):
            where = "" if target.is_relative_to(bundle_dir) else ", which is outside the bundle"
            raise ConfigError(
                f"{key}: {current} is a symlink to {target}{where}; generated state must be reached "
                f"without symlinks. Nothing was changed — inspect the link, then remove it or configure "
                f"the real location"
            )
        current = target
    return current


def _port(value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"'{key}' must be an integer, got {value!r}")
    if not 1 <= value <= 65535:
        raise ConfigError(f"'{key}' must be between 1 and 65535, got {value}")
    return value


def _endpoint(value: Any, key: str) -> str:
    if not isinstance(value, str) or not value.startswith("/"):
        raise ConfigError(f"'{key}' must be an absolute path starting with '/', got {value!r}")
    if len(value) < 2 or any(ch.isspace() for ch in value) or "?" in value or "#" in value:
        raise ConfigError(
            f"'{key}' must be a plain path segment like '/mcp' (no whitespace, "
            f"query or fragment), got {value!r}"
        )
    return value


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read configuration file {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(
            f"configuration file {path} must contain a YAML mapping, "
            f"got {type(data).__name__}"
        )
    return data


def _validate_layout(
    bundle: Path,
    config_path: Path,
    lock_path: Path,
    source: Path,
    published: Path,
    registry: Path,
    catalogue: Path,
) -> None:
    """Confine every library path to its own bundle and keep the editable
    source, the generated snapshots, the registry and the catalogue strictly
    apart, so no maintenance operation can ever replace, delete or serve the
    wrong tree."""

    resolved_bundle = bundle.resolve()
    fixed = {
        "the bundle root": resolved_bundle,
        "the configuration file": config_path.resolve(),
        "the lock file": lock_path.resolve(),
    }
    layout = {
        "library.source": source,
        "library.published": published,
        "library.registry": registry,
        "library.catalogue": catalogue,
    }
    resolved: dict[str, Path] = {}
    for key, path in layout.items():
        target = path.resolve()
        if not target.is_relative_to(resolved_bundle):
            raise ConfigError(
                f"{key} resolves to {target}, which is outside the bundle "
                f"{resolved_bundle}; a library must be self-contained"
            )
        for label, fixed_path in fixed.items():
            if target == fixed_path:
                raise ConfigError(
                    f"{key} ({target}) cannot be {label} ({fixed_path})"
                )
        resolved[key] = target

    trees = {"library.source": resolved["library.source"], "library.published": resolved["library.published"]}
    files = {"library.registry": resolved["library.registry"], "library.catalogue": resolved["library.catalogue"]}
    for tree_key, tree in trees.items():
        for file_key, file in files.items():
            if tree == file or tree.is_relative_to(file) or file.is_relative_to(tree):
                raise ConfigError(
                    f"{tree_key} ({tree}) and {file_key} ({file}) must not overlap; "
                    f"generated state cannot live inside the editable library or "
                    f"the published snapshots, or vice versa"
                )
    source_resolved, published_resolved = trees["library.source"], trees["library.published"]
    if source_resolved == published_resolved or source_resolved.is_relative_to(published_resolved) or published_resolved.is_relative_to(source_resolved):
        raise ConfigError(
            f"library.source ({source_resolved}) and library.published "
            f"({published_resolved}) must not overlap"
        )
    if files["library.registry"] == files["library.catalogue"]:
        raise ConfigError(
            f"library.registry and library.catalogue cannot be the same file "
            f"({files['library.registry']})"
        )
    if not resolved_bundle.is_dir():
        raise ConfigError(f"bundle directory not found or not a directory: {bundle}")


def load_config(bundle_dir: str | Path) -> Config:
    """Load, validate and fully resolve the configuration of one library.

    ``bundle_dir`` is the library bundle root (editable skills plus optional
    ``config.yaml`` plus generated state). Existence of the configured
    directories is checked by the operations that need them, not here.
    """

    bundle = Path(bundle_dir)
    if not bundle.exists():
        raise ConfigError(f"bundle directory not found: {bundle}")
    if not bundle.is_dir():
        raise ConfigError(f"bundle path is not a directory: {bundle}")
    bundle = bundle.resolve()

    config_path = bundle / CONFIG_FILENAME
    data: dict[str, Any] = {}
    if config_path.exists():
        data = _load_yaml(config_path)
    _reject_unknown(data, _TOP_LEVEL_KEYS, "top-level")
    name = data.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ConfigError(f"'name' must be a non-empty string, got {name!r}")
    name = name if name else bundle.name

    library = _section(data, "library")
    _reject_unknown(library, _LIBRARY_KEYS, "'library'")
    source_dir = _relative_path(library.get("source", _DEFAULT_SOURCE_DIRECTORY), "library.source", bundle)
    published_dir, registry_path, catalogue_path = (
        _canonical_state_path(_relative_path(library.get(key, default), f"library.{key}", bundle), f"library.{key}", bundle)
        for key, default in (
            ("published", _DEFAULT_PUBLISHED_DIRECTORY),
            ("registry", _DEFAULT_REGISTRY_PATH),
            ("catalogue", _DEFAULT_CATALOGUE_PATH),
        )
    )

    server = _section(data, "server")
    _reject_unknown(server, _SERVER_KEYS, "'server'")
    server_host = server.get("host", _DEFAULT_SERVER_HOST)
    if not isinstance(server_host, str) or not server_host.strip():
        raise ConfigError(f"'server.host' must be a non-empty string, got {server_host!r}")
    server_port = _port(server.get("port", _DEFAULT_SERVER_PORT), "server.port")
    server_endpoint = _endpoint(server.get("endpoint", _DEFAULT_SERVER_ENDPOINT), "server.endpoint")

    limits = _section(data, "limits")
    _reject_unknown(limits, _LIMITS_KEYS, "'limits'")
    max_package_bytes = _positive_int(
        limits.get("max_package_bytes", _DEFAULT_MAX_PACKAGE_BYTES), "limits.max_package_bytes"
    )
    max_package_files = _positive_int(
        limits.get("max_package_files", _DEFAULT_MAX_PACKAGE_FILES), "limits.max_package_files"
    )
    max_file_bytes = _positive_int(limits.get("max_file_bytes", _DEFAULT_MAX_FILE_BYTES), "limits.max_file_bytes")
    max_search_results = _positive_int(
        limits.get("max_search_results", _DEFAULT_MAX_SEARCH_RESULTS), "limits.max_search_results"
    )
    max_query_chars = _positive_int(
        limits.get("max_query_chars", _DEFAULT_MAX_QUERY_CHARS), "limits.max_query_chars"
    )
    lock_wait_seconds = _positive_number(
        limits.get("lock_wait_seconds", _DEFAULT_LOCK_WAIT_SECONDS), "limits.lock_wait_seconds"
    )
    read_wait_seconds = _positive_number(
        limits.get("read_wait_seconds", _DEFAULT_READ_WAIT_SECONDS), "limits.read_wait_seconds"
    )

    config = Config(
        bundle_dir=bundle,
        config_path=config_path if config_path.exists() else None,
        name=name,
        source_dir=source_dir,
        published_dir=published_dir,
        registry_path=registry_path,
        catalogue_path=catalogue_path,
        server_host=server_host,
        server_port=server_port,
        server_endpoint=server_endpoint,
        max_package_bytes=max_package_bytes,
        max_package_files=max_package_files,
        max_file_bytes=max_file_bytes,
        max_search_results=max_search_results,
        max_query_chars=max_query_chars,
        lock_wait_seconds=lock_wait_seconds,
        read_wait_seconds=read_wait_seconds,
    )
    _validate_layout(
        bundle, config_path, config.lock_path, source_dir, published_dir, registry_path, catalogue_path
    )
    # The generated locations are already canonical; resolving them again could
    # only conceal a link created in the meantime.
    return dataclasses.replace(config, source_dir=source_dir.resolve())
