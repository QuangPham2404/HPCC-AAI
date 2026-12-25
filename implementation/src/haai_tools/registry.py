"""Publication registry: authoritative publication state of one instance.

``registry.json`` is generated state, replaced atomically and never edited by
hand. It is also input: every entry is checked before use, and an unreadable
or malformed registry is an error, never repaired or treated as empty.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from typing import Any

from .config import Config
from .errors import StateError
from .files import atomic_write, read_regular

REGISTRY_VERSION = 1
MAX_REGISTRY_BYTES = 16 * 1024 * 1024

PUBLISHED = "published"
WITHDRAWING = "withdrawing"
UNPUBLISHED = "unpublished"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ToolState:
    """Registry entry of one package. ``metadata`` is an administrative copy;
    discovery and execution read the verified snapshot instead."""

    name: str
    state: str = UNPUBLISHED
    revision: str | None = None
    checksum: str | None = None
    snapshot: str | None = None
    published_at: str | None = None
    withdrawing_since: str | None = None
    unpublished_at: str | None = None
    updated_at: str | None = None
    validation: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None

    @property
    def is_active(self) -> bool:
        """Published or withdrawing: the snapshot is (possibly) in use."""

        return self.state in (PUBLISHED, WITHDRAWING)


@dataclass
class Registry:
    updated_at: str | None = None
    tools: dict[str, ToolState] = field(default_factory=dict)

    def get(self, name: str) -> ToolState | None:
        return self.tools.get(name)

    def put(self, entry: ToolState) -> None:
        entry.updated_at = utc_now()
        self.tools[entry.name] = entry

    @property
    def active(self) -> list[ToolState]:
        return [entry for _, entry in sorted(self.tools.items()) if entry.is_active]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": REGISTRY_VERSION,
            "updated_at": self.updated_at,
            "tools": {name: asdict(self.tools[name]) for name in sorted(self.tools)},
        }


def _entry(name: str, data: Any) -> ToolState:
    known = {item.name for item in fields(ToolState)}
    if not isinstance(data, dict) or set(data) - known or data.get("name") != name:
        raise StateError(f"registry entry {name!r} is malformed")
    if data.get("state") not in (PUBLISHED, WITHDRAWING, UNPUBLISHED):
        raise StateError(f"registry entry {name!r} has unsupported state {data.get('state')!r}")
    for key, value in data.items():
        expected = dict if key in ("validation", "metadata") else str
        if value is not None and not isinstance(value, expected):
            raise StateError(f"registry entry {name!r} has an invalid {key}")
    entry = ToolState(**data)
    if entry.is_active and not (entry.revision and entry.checksum and entry.snapshot):
        raise StateError(f"active registry entry {name!r} lacks its revision, checksum or snapshot")
    return entry


def require_safe(config: Config, path: Any, *, file: bool = False) -> None:
    """Repeat the configuration-time path check at a use."""

    problem = config.location_problem(path, file=file)
    if problem:
        raise StateError(f"unsafe library state: {problem}; nothing was changed there — inspect it manually")


def load_json_state(path: Any, label: str, limit: int) -> Any:
    try:
        return json.loads(read_regular(path, limit)[0])
    except (OSError, ValueError, RecursionError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else exc
        raise StateError(f"{label} is unreadable or invalid: {reason}") from exc


def read_registry(config: Config) -> Registry | None:
    """The instance's registry; None when nothing was ever recorded."""

    path = config.registry_path
    require_safe(config, path, file=True)
    try:
        data = load_json_state(path, "the registry", MAX_REGISTRY_BYTES)
    except StateError as exc:
        if isinstance(exc.__cause__, FileNotFoundError):
            return None
        raise
    if not isinstance(data, dict) or data.get("version") != REGISTRY_VERSION or not isinstance(data.get("tools"), dict):
        raise StateError(f"the registry is not a version {REGISTRY_VERSION} tools registry")
    return Registry(data.get("updated_at"), {name: _entry(name, item) for name, item in data["tools"].items()})


def write_registry(config: Config, registry: Registry) -> None:
    """Replace the registry. The caller holds the exclusive state lock."""

    require_safe(config, config.registry_path, file=True)
    registry.updated_at = utc_now()
    atomic_write(config.registry_path, (json.dumps(registry.to_dict(), indent=2) + "\n").encode())
