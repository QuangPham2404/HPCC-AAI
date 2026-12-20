"""Unified per-instance configuration for HAAI RAG.

Each knowledge bundle uses one optional, administrator-owned ``config.yaml``
(RAG-DESIGN.md §9.1). A document-only bundle works without a configuration
file; unspecified settings inherit infrastructure defaults. Relative paths in
the configuration resolve against the bundle directory, never the caller's
working directory.

The same file configures documents, storage, ingestion, retrieval and — since
RAG-05 — the MCP service settings (``service.host``, ``service.port``,
``service.endpoint``) with safe defaults (loopback binding, conventional
``/mcp`` endpoint). Since RAG-06 it may additionally carry an optional
``dashboard`` section (``dashboard.host`` loopback-only, ``dashboard.port``)
for the read-only administrator dashboard; the section is optional and
dashboard-independent operations ignore it. Service and retrieval settings
are read-only for query clients; only the administrator edits them, and
applying them requires an explicit service restart (never reindexing).

Only the approved baseline selections are supported; unsupported selectors are
rejected with clear errors instead of silently falling back.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

SUPPORTED_FORMATS: tuple[str, ...] = ("txt", "md", "rst", "pdf", "docx")
CHUNKING_STRATEGIES: tuple[str, ...] = ("recursive_character",)
EMBEDDING_MODELS: tuple[str, ...] = ("default_minilm",)
STORAGE_BACKENDS: tuple[str, ...] = ("chromadb",)
RETRIEVAL_STRATEGIES: tuple[str, ...] = ("semantic",)

CONFIG_FILENAME = "config.yaml"
MANIFEST_FILENAME = "manifest.json"

_DEFAULT_DOCUMENTS_DIRECTORY = "docs"
_DEFAULT_STORAGE_DIRECTORY = "chroma_data"
_DEFAULT_FORMATS: tuple[str, ...] = SUPPORTED_FORMATS
_DEFAULT_CHUNK_STRATEGY = "recursive_character"
_DEFAULT_CHUNK_SIZE = 1000
_DEFAULT_CHUNK_OVERLAP = 200
_DEFAULT_EMBEDDING_MODEL = "default_minilm"
_DEFAULT_BATCH_SIZE = 200
_DEFAULT_STORAGE_BACKEND = "chromadb"
_DEFAULT_RETRIEVAL_STRATEGY = "semantic"
_DEFAULT_TOP_K = 5
_DEFAULT_DISTANCE_THRESHOLD: float | None = None

# Service settings (RAG-05): safe defaults — loopback binding and the
# conventional MCP Streamable HTTP endpoint. Retrieval and service settings
# live in the same unified per-bundle configuration file; a bundle without a
# config.yaml works through these defaults.
_DEFAULT_SERVICE_HOST = "127.0.0.1"
_DEFAULT_SERVICE_PORT = 8000
_DEFAULT_SERVICE_ENDPOINT = "/mcp"

# Dashboard settings (RAG-06): the optional read-only administrator dashboard
# is an independent on-demand process with its own loopback-only section in
# the same unified configuration file. Absent section = defaults.
_DEFAULT_DASHBOARD_HOST = "127.0.0.1"
_DEFAULT_DASHBOARD_PORT = 8500
_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

_TOP_LEVEL_KEYS = {
    "name",
    "documents",
    "storage",
    "ingestion",
    "retrieval",
    "service",
    "dashboard",
}
_DOCUMENTS_KEYS = {"directory", "formats"}
_STORAGE_KEYS = {"directory", "backend"}
_INGESTION_KEYS = {"chunking", "embedding", "batch_size"}
_CHUNKING_KEYS = {"strategy", "size", "overlap"}
_EMBEDDING_KEYS = {"model"}
_RETRIEVAL_KEYS = {"strategy", "top_k", "distance_threshold"}
_SERVICE_KEYS = {"host", "port", "endpoint"}
_DASHBOARD_KEYS = {"host", "port"}


@dataclass(frozen=True)
class Config:
    """Fully resolved, validated configuration for one RAG instance."""

    bundle_dir: Path
    config_path: Path | None
    name: str
    documents_directory: Path
    formats: tuple[str, ...]
    storage_directory: Path
    storage_backend: str
    chunking_strategy: str
    chunk_size: int
    chunk_overlap: int
    embedding_model: str
    batch_size: int
    retrieval_strategy: str
    top_k: int
    distance_threshold: float | None
    service_host: str = _DEFAULT_SERVICE_HOST
    service_port: int = _DEFAULT_SERVICE_PORT
    service_endpoint: str = _DEFAULT_SERVICE_ENDPOINT
    dashboard_host: str = _DEFAULT_DASHBOARD_HOST
    dashboard_port: int = _DEFAULT_DASHBOARD_PORT

    @property
    def manifest_path(self) -> Path:
        return self.bundle_dir / MANIFEST_FILENAME

    def retrieval_settings(self) -> dict[str, Any]:
        return {
            "strategy": self.retrieval_strategy,
            "top_k": self.top_k,
            "distance_threshold": self.distance_threshold,
        }

    def service_settings(self) -> dict[str, Any]:
        return {
            "host": self.service_host,
            "port": self.service_port,
            "endpoint": self.service_endpoint,
        }

    def dashboard_settings(self) -> dict[str, Any]:
        return {
            "host": self.dashboard_host,
            "port": self.dashboard_port,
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


def _selector(value: Any, key: str, allowed: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ConfigError(
            f"unsupported {key} {value!r}; supported values: {list(allowed)}"
        )
    return value


def _relative_path(value: Any, key: str, bundle_dir: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{key}' must be a non-empty string, got {value!r}")
    path = Path(value)
    if not path.is_absolute():
        path = bundle_dir / path
    return path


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


def _loopback_host(value: Any, key: str) -> str:
    """Dashboard bind addresses are restricted to loopback (RAG-DASHBOARD
    §6): the PoC dashboard has no authentication and must never be exposed
    on a public interface."""

    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"'{key}' must be a non-empty string, got {value!r}")
    if value not in _LOOPBACK_HOSTS:
        raise ConfigError(
            f"'{key}' must be a loopback address {list(_LOOPBACK_HOSTS)} "
            f"(the dashboard has no authentication; loopback only), got {value!r}"
        )
    return value


def default_settings() -> dict[str, Any]:
    """Every infrastructure default, for read-only display (dashboard).

    Pure lookup; adding a setting here changes no validation or operation.
    """

    return {
        "name": None,
        "documents.directory": _DEFAULT_DOCUMENTS_DIRECTORY,
        "documents.formats": list(_DEFAULT_FORMATS),
        "storage.directory": _DEFAULT_STORAGE_DIRECTORY,
        "storage.backend": _DEFAULT_STORAGE_BACKEND,
        "ingestion.chunking.strategy": _DEFAULT_CHUNK_STRATEGY,
        "ingestion.chunking.size": _DEFAULT_CHUNK_SIZE,
        "ingestion.chunking.overlap": _DEFAULT_CHUNK_OVERLAP,
        "ingestion.embedding.model": _DEFAULT_EMBEDDING_MODEL,
        "ingestion.batch_size": _DEFAULT_BATCH_SIZE,
        "retrieval.strategy": _DEFAULT_RETRIEVAL_STRATEGY,
        "retrieval.top_k": _DEFAULT_TOP_K,
        "retrieval.distance_threshold": _DEFAULT_DISTANCE_THRESHOLD,
        "service.host": _DEFAULT_SERVICE_HOST,
        "service.port": _DEFAULT_SERVICE_PORT,
        "service.endpoint": _DEFAULT_SERVICE_ENDPOINT,
        "dashboard.host": _DEFAULT_DASHBOARD_HOST,
        "dashboard.port": _DEFAULT_DASHBOARD_PORT,
    }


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


def _validate_state_paths(
    bundle: Path, documents_directory: Path, storage_directory: Path, manifest_path: Path
) -> None:
    """Reject storage/document layouts that could let maintenance operations
    touch anything other than this instance's own generated state.

    Both directories must resolve (symlinks followed) inside the bundle. The
    storage directory must not be the bundle root and must not overlap the
    document directory in either direction, so that build/rebuild cleanup and
    the swap sequence can never remove or replace documents, the bundle
    itself, or another instance's database. Validation happens at
    configuration load time, before any maintenance operation runs.
    """

    resolved_bundle = bundle.resolve()
    resolved_docs = documents_directory.resolve()
    resolved_storage = storage_directory.resolve()
    resolved_manifest = manifest_path.resolve()

    if not resolved_docs.is_relative_to(resolved_bundle):
        raise ConfigError(
            f"documents.directory resolves to {resolved_docs}, which is outside "
            f"the bundle {resolved_bundle}; a bundle must be self-contained"
        )
    if not resolved_storage.is_relative_to(resolved_bundle):
        raise ConfigError(
            f"storage.directory resolves to {resolved_storage}, which is outside "
            f"the bundle {resolved_bundle}; generated state must live inside "
            f"its own bundle"
        )
    if resolved_storage == resolved_bundle:
        raise ConfigError(
            "storage.directory cannot be the bundle root; it would make "
            "maintenance cleanup delete the documents and configuration"
        )
    if resolved_storage == resolved_manifest:
        raise ConfigError(
            f"storage.directory collides with the manifest path {resolved_manifest}"
        )
    if resolved_storage == resolved_docs:
        raise ConfigError(
            f"storage.directory ({resolved_storage}) cannot be the documents "
            f"directory ({resolved_docs})"
        )
    if resolved_docs.is_relative_to(resolved_storage):
        raise ConfigError(
            f"storage.directory ({resolved_storage}) cannot contain the "
            f"documents directory ({resolved_docs})"
        )
    if resolved_storage.is_relative_to(resolved_docs):
        raise ConfigError(
            f"storage.directory ({resolved_storage}) cannot be inside the "
            f"documents directory ({resolved_docs})"
        )


def load_config(bundle_dir: str | Path) -> Config:
    """Load, validate and fully resolve the configuration of one bundle.

    ``bundle_dir`` is the knowledge bundle root (documents plus optional
    ``config.yaml`` plus generated state). Validation covers types, ranges and
    supported selector values; path existence is checked by the operations
    that need it, not here.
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

    documents = _section(data, "documents")
    _reject_unknown(documents, _DOCUMENTS_KEYS, "'documents'")
    documents_directory = _relative_path(
        documents.get("directory", _DEFAULT_DOCUMENTS_DIRECTORY),
        "documents.directory",
        bundle,
    )
    formats_value = documents.get("formats", list(_DEFAULT_FORMATS))
    if not isinstance(formats_value, list) or not formats_value:
        raise ConfigError(
            f"'documents.formats' must be a non-empty list, got {formats_value!r}"
        )
    for item in formats_value:
        if not isinstance(item, str):
            raise ConfigError(f"'documents.formats' entries must be strings, got {item!r}")
        if item not in SUPPORTED_FORMATS:
            raise ConfigError(
                f"unsupported document format {item!r}; supported formats: "
                f"{list(SUPPORTED_FORMATS)}"
            )
    if len(set(formats_value)) != len(formats_value):
        raise ConfigError(f"'documents.formats' contains duplicates: {formats_value!r}")
    formats = tuple(formats_value)

    storage = _section(data, "storage")
    _reject_unknown(storage, _STORAGE_KEYS, "'storage'")
    storage_directory = _relative_path(
        storage.get("directory", _DEFAULT_STORAGE_DIRECTORY),
        "storage.directory",
        bundle,
    )
    storage_backend = _selector(
        storage.get("backend", _DEFAULT_STORAGE_BACKEND),
        "storage.backend",
        STORAGE_BACKENDS,
    )

    ingestion = _section(data, "ingestion")
    _reject_unknown(ingestion, _INGESTION_KEYS, "'ingestion'")
    chunking = _section(ingestion, "chunking")
    _reject_unknown(chunking, _CHUNKING_KEYS, "'ingestion.chunking'")
    chunking_strategy = _selector(
        chunking.get("strategy", _DEFAULT_CHUNK_STRATEGY),
        "ingestion.chunking.strategy",
        CHUNKING_STRATEGIES,
    )
    chunk_size = _positive_int(
        chunking.get("size", _DEFAULT_CHUNK_SIZE), "ingestion.chunking.size"
    )
    chunk_overlap = _positive_int(
        chunking.get("overlap", _DEFAULT_CHUNK_OVERLAP),
        "ingestion.chunking.overlap",
        minimum=0,
    )
    if chunk_overlap >= chunk_size:
        raise ConfigError(
            f"'ingestion.chunking.overlap' ({chunk_overlap}) must be smaller than "
            f"'ingestion.chunking.size' ({chunk_size})"
        )
    embedding = _section(ingestion, "embedding")
    _reject_unknown(embedding, _EMBEDDING_KEYS, "'ingestion.embedding'")
    embedding_model = _selector(
        embedding.get("model", _DEFAULT_EMBEDDING_MODEL),
        "ingestion.embedding.model",
        EMBEDDING_MODELS,
    )
    batch_size = _positive_int(
        ingestion.get("batch_size", _DEFAULT_BATCH_SIZE), "ingestion.batch_size"
    )

    retrieval = _section(data, "retrieval")
    _reject_unknown(retrieval, _RETRIEVAL_KEYS, "'retrieval'")
    retrieval_strategy = _selector(
        retrieval.get("strategy", _DEFAULT_RETRIEVAL_STRATEGY),
        "retrieval.strategy",
        RETRIEVAL_STRATEGIES,
    )
    top_k = _positive_int(retrieval.get("top_k", _DEFAULT_TOP_K), "retrieval.top_k")
    threshold = retrieval.get("distance_threshold", _DEFAULT_DISTANCE_THRESHOLD)
    if threshold is not None:
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            raise ConfigError(
                f"'retrieval.distance_threshold' must be a number or null, "
                f"got {threshold!r}"
            )
        if threshold <= 0:
            raise ConfigError(
                f"'retrieval.distance_threshold' must be > 0 or null, got {threshold}"
            )
        threshold = float(threshold)

    service = _section(data, "service")
    _reject_unknown(service, _SERVICE_KEYS, "'service'")
    service_host = service.get("host", _DEFAULT_SERVICE_HOST)
    if not isinstance(service_host, str) or not service_host.strip():
        raise ConfigError(
            f"'service.host' must be a non-empty string, got {service_host!r}"
        )
    service_port = _port(service.get("port", _DEFAULT_SERVICE_PORT), "service.port")
    service_endpoint = _endpoint(
        service.get("endpoint", _DEFAULT_SERVICE_ENDPOINT), "service.endpoint"
    )

    dashboard = _section(data, "dashboard")
    _reject_unknown(dashboard, _DASHBOARD_KEYS, "'dashboard'")
    dashboard_host = _loopback_host(
        dashboard.get("host", _DEFAULT_DASHBOARD_HOST), "dashboard.host"
    )
    dashboard_port = _port(
        dashboard.get("port", _DEFAULT_DASHBOARD_PORT), "dashboard.port"
    )

    _validate_state_paths(
        bundle, documents_directory, storage_directory, bundle / MANIFEST_FILENAME
    )

    return Config(
        bundle_dir=bundle,
        config_path=config_path if config_path.exists() else None,
        name=name,
        documents_directory=documents_directory,
        formats=formats,
        storage_directory=storage_directory,
        storage_backend=storage_backend,
        chunking_strategy=chunking_strategy,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        embedding_model=embedding_model,
        batch_size=batch_size,
        retrieval_strategy=retrieval_strategy,
        top_k=top_k,
        distance_threshold=threshold,
        service_host=service_host,
        service_port=service_port,
        service_endpoint=service_endpoint,
        dashboard_host=dashboard_host,
        dashboard_port=dashboard_port,
    )
