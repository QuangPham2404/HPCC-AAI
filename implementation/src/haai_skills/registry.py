"""Publication registry: persistent machine-readable publication state.

The editable packages are authoritative for content; the registry is
authoritative for which validated snapshot of each skill is currently
published (SKILLS-DESIGN.md §5.1). It records per skill the publication state,
the active revision and content checksum, the active snapshot location, the
validation evidence of the last maintenance check and a copy of the
frontmatter metadata needed to describe a skill whose source has gone
missing. It is generated state: written only by maintenance operations
through atomic same-filesystem replacement (``os.replace``), never edited by
hand.

An unreadable or structurally invalid registry is an integrity failure that
is reported, never silently repaired or recreated.
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import StateError

REGISTRY_VERSION = 1
PUBLISHED = "published"
UNPUBLISHED = "unpublished"

METADATA_KEYS = ("name", "description", "category", "scope", "version")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SkillState:
    """Registry entry of one skill."""

    name: str
    state: str = UNPUBLISHED
    revision: str | None = None
    checksum: str | None = None
    snapshot: str | None = None
    published_at: str | None = None
    unpublished_at: str | None = None
    validation: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    updated_at: str | None = None

    @property
    def is_published(self) -> bool:
        return self.state == PUBLISHED

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "state": self.state,
            "revision": self.revision,
            "checksum": self.checksum,
            "snapshot": self.snapshot,
            "published_at": self.published_at,
            "unpublished_at": self.unpublished_at,
            "updated_at": self.updated_at,
        }
        if self.validation is not None:
            data["validation"] = self.validation
        if self.metadata is not None:
            data["metadata"] = self.metadata
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SkillState":
        return cls(
            name=data["name"],
            state=data["state"],
            revision=data.get("revision"),
            checksum=data.get("checksum"),
            snapshot=data.get("snapshot"),
            published_at=data.get("published_at"),
            unpublished_at=data.get("unpublished_at"),
            validation=data.get("validation"),
            metadata=data.get("metadata"),
            updated_at=data.get("updated_at"),
        )


@dataclass
class Registry:
    """The complete publication registry of one instance."""

    version: int = REGISTRY_VERSION
    updated_at: str | None = None
    skills: dict[str, SkillState] = field(default_factory=dict)

    def get(self, name: str) -> SkillState | None:
        return self.skills.get(name)

    def upsert(self, entry: SkillState) -> None:
        entry.updated_at = utc_now()
        self.skills[entry.name] = entry

    def remove(self, name: str) -> None:
        self.skills.pop(name, None)

    @property
    def published(self) -> list[SkillState]:
        return [entry for entry in self.skills.values() if entry.is_published]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "updated_at": self.updated_at,
            "skills": {name: self.skills[name].to_dict() for name in sorted(self.skills)},
        }


def _validate_entry(name: str, data: Any) -> SkillState:
    if not isinstance(data, dict):
        raise StateError(f"registry entry {name!r} must be an object, got {type(data).__name__}")
    for key in ("name", "state"):
        if key not in data:
            raise StateError(f"registry entry {name!r} lacks required key {key!r}")
    if data["name"] != name:
        raise StateError(f"registry entry keyed {name!r} claims name {data['name']!r}")
    if data["state"] not in (PUBLISHED, UNPUBLISHED):
        raise StateError(f"registry entry {name!r} has unsupported state {data['state']!r}")
    revision = data.get("revision")
    checksum = data.get("checksum")
    snapshot = data.get("snapshot")
    if data["state"] == PUBLISHED:
        for key, value in (("revision", revision), ("checksum", checksum), ("snapshot", snapshot)):
            if not isinstance(value, str) or not value:
                raise StateError(f"published registry entry {name!r} lacks a valid {key}")
    for key, value in (("revision", revision), ("checksum", checksum), ("snapshot", snapshot)):
        if value is not None and (not isinstance(value, str) or not value):
            raise StateError(f"registry entry {name!r} has an invalid {key}")
    if not isinstance(data.get("validation", {}), dict):
        raise StateError(f"registry entry {name!r} has an invalid validation record")
    if not isinstance(data.get("metadata", {}), dict):
        raise StateError(f"registry entry {name!r} has an invalid metadata record")
    return SkillState.from_dict(data)


def parse_registry(data: Any, source: Path) -> Registry:
    if not isinstance(data, dict):
        raise StateError(f"registry {source} must contain a JSON object")
    version = data.get("version")
    if version != REGISTRY_VERSION:
        raise StateError(
            f"registry {source} has unsupported version {version!r}; this implementation "
            f"supports version {REGISTRY_VERSION}"
        )
    skills = data.get("skills", {})
    if not isinstance(skills, dict):
        raise StateError(f"registry {source} field 'skills' must be an object")
    registry = Registry(version=version, updated_at=data.get("updated_at"))
    for name in sorted(skills):
        registry.skills[name] = _validate_entry(name, skills[name])
    return registry


def load_registry(path: str | Path) -> Registry | None:
    """Load and validate the registry; None when absent (a library that has
    never been maintained). Raises StateError when present but unreadable or
    structurally invalid."""

    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StateError(f"cannot read registry {path}: {exc}") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StateError(f"registry {path} is not valid JSON: {exc}") from exc
    return parse_registry(data, path)


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    """Replace ``path`` atomically: write a temporary file in the same
    directory, flush it to disk, then ``os.replace`` it over the target.
    Readers observe either the complete old or the complete new file."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{secrets.token_hex(8)}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass


def write_registry(registry: Registry, path: str | Path) -> None:
    registry.updated_at = utc_now()
    payload = json.dumps(registry.to_dict(), indent=2, sort_keys=False) + "\n"
    atomic_write_bytes(path, payload.encode("utf-8"))
