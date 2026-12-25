"""Read-only core access to active published snapshots.

Every consumer-facing read goes through this module (SKILLS-DESIGN.md
§6.3, §8.1). Under the instance's shared lock it checks the registry's
active publication state for the requested skill, resolves the snapshot
recorded there — never the editable source, a staging directory or an
unreferenced revision — verifies that its complete content still is the
approved revision (:mod:`haai_skills.snapshot`) and reads exactly one file through a strict
package-relative path policy. Knowing a skill's name never bypasses the
registry; a stale expected revision is rejected instead of silently mixing
revisions; maintainer tests, hidden entries, binary resources, oversized
files and every form of path escape are refused. Nothing here executes
package content.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config
from .errors import InvalidRequestError, RetrievalError, StateError
from .frontmatter import SKILL_FILENAME, SkillMetadata, parse_skill_markdown, validate_metadata
from .locking import read_lock
from .registry import Registry, SkillState, load_registry
from .snapshot import MISSING, UNSAFE, SnapshotCheck, inspect_snapshot, matches_digest

MAX_PATH_CHARS = 1024
MAINTAINER_TESTS_DIR = "tests"
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
BINARY_EXTENSIONS = frozenset(
    ".png .jpg .jpeg .gif .bmp .tiff .ico .pdf .zip .gz .tgz .tar .bz2 .xz .7z .rar .pyc .so "
    ".dylib .dll .exe .bin .o .a .woff .woff2 .ttf .otf .eot .mp3 .mp4 .avi .mov .ogg .wav .onnx "
    ".pt .pth .h5 .npy .npz .sqlite .db".split()
)


@dataclass(frozen=True)
class PublishedSkill:
    """Discovery metadata of one active published skill."""

    name: str
    description: str
    revision: str
    category: str | None = None
    scope: str | None = None
    version: str | None = None
    compatibility: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"name": self.name, "description": self.description, "revision": self.revision}
        for key in ("category", "scope", "version", "compatibility"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        if self.metadata:
            data["metadata"] = dict(self.metadata)
        return data


@dataclass(frozen=True)
class SkillDocument:
    """The main instructions of one active published skill."""

    name: str
    revision: str
    content: str
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "revision": self.revision,
            "metadata": self.metadata,
            "content": self.content,
        }


@dataclass(frozen=True)
class SkillFile:
    """One permitted supporting resource of an active published skill."""

    name: str
    revision: str
    path: str
    content: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "revision": self.revision,
            "path": self.path,
            "content": self.content,
        }


def _load_checked_registry(config: Config) -> Registry:
    registry = load_registry(config.registry_path)
    if registry is None:
        raise StateError("the library has no publication registry; nothing is published")
    return registry


def _active_entry(registry: Registry, name: str) -> SkillState:
    entry = registry.get(name)
    if entry is None or not entry.is_published or not entry.snapshot or not entry.revision:
        raise RetrievalError(f"skill {name!r} is not published")
    return entry


def _checked_snapshot(config: Config, entry: SkillState) -> SnapshotCheck:
    check = inspect_snapshot(config, entry)
    if check.state == UNSAFE:
        raise RetrievalError(
            f"the active snapshot of {entry.name!r} is not a valid published location ({check.detail}); "
            f"run 'haai-skills status'"
        )
    if check.state == MISSING:
        raise RetrievalError(f"the active snapshot of {entry.name!r} is missing; run 'haai-skills status'")
    if not check.ok:
        raise RetrievalError(
            f"the active snapshot of {entry.name!r} failed integrity verification ({check.detail}); "
            f"run 'haai-skills status'"
        )
    return check


def _check_revision(entry: SkillState, expected_revision: str | None) -> None:
    if expected_revision is not None and expected_revision != entry.revision:
        raise RetrievalError(
            f"stale revision for {entry.name!r}: requested {expected_revision}, active is {entry.revision}; "
            f"the skill was republished or withdrawn, fetch it again"
        )


def safe_relative_path(path: Any) -> str:
    """Validate a package-relative path; return its normalized POSIX form."""

    if not isinstance(path, str) or not path:
        raise InvalidRequestError("path must be a non-empty string")
    if len(path) > MAX_PATH_CHARS:
        raise InvalidRequestError(f"path exceeds {MAX_PATH_CHARS} characters")
    if _CONTROL_CHARS.search(path) or "\\" in path:
        raise InvalidRequestError("path contains unsupported characters")
    if path.startswith("/") or path.startswith("~") or _URL_SCHEME.match(path):
        raise InvalidRequestError("path must be package-relative (no absolute paths, home shortcuts or URLs)")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise InvalidRequestError("path must not contain empty, '.' or '..' segments")
        if part.startswith("."):
            raise InvalidRequestError("path must not reference hidden entries")
    if parts[0] == MAINTAINER_TESTS_DIR:
        raise InvalidRequestError("maintainer tests are not published resources")
    return "/".join(parts)


def _read_snapshot_file(config: Config, snapshot: Path, rel: str) -> bytes:
    target = snapshot
    for part in rel.split("/"):
        target = target / part
        try:
            info = target.lstat()
        except FileNotFoundError:
            raise RetrievalError(f"file not found in the active snapshot: {rel}") from None
        except OSError as exc:
            raise RetrievalError(f"cannot access {rel}: {exc}") from exc
        if stat.S_ISLNK(info.st_mode):
            raise RetrievalError(f"refusing to follow a symlink inside the snapshot: {rel}")
    if not stat.S_ISREG(info.st_mode):
        raise RetrievalError(f"not a regular file: {rel}")
    if target.suffix.lower() in BINARY_EXTENSIONS:
        raise RetrievalError(f"unsupported file type {target.suffix!r}: only text resources are served")
    if info.st_size > config.max_file_bytes:
        raise RetrievalError(
            f"file {rel} is {info.st_size} bytes, above the retrieval limit of {config.max_file_bytes} bytes"
        )
    try:
        return target.read_bytes()
    except OSError as exc:
        raise RetrievalError(f"cannot read {rel}: {exc}") from exc


def _read_verified_file(config: Config, entry: SkillState, check: SnapshotCheck, rel: str) -> bytes:
    data = _read_snapshot_file(config, check.path, rel)
    if not matches_digest(data, check.digests.get(rel)):
        raise RetrievalError(
            f"the active snapshot of {entry.name!r} failed integrity verification ({rel} changed while it was "
            f"read); run 'haai-skills status'"
        )
    return data


def _decode(data: bytes, rel: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise RetrievalError(f"file {rel} is not UTF-8 text; only text resources are served") from None


def _published_skill(entry: SkillState, metadata: SkillMetadata) -> PublishedSkill:
    return PublishedSkill(
        name=entry.name,
        description=metadata.description,
        revision=str(entry.revision),
        category=metadata.category,
        scope=metadata.scope,
    )


def list_published(config: Config) -> list[PublishedSkill]:
    """Discovery metadata of every active published skill, read from its
    verified snapshot and sorted by name. Skills whose snapshot is missing,
    corrupt or unsafe are omitted and reported by ``status``."""

    with read_lock(config):
        registry = _load_checked_registry(config)
        skills = [
            _published_skill(entry, check.metadata)
            for entry in registry.published
            if (check := inspect_snapshot(config, entry)).ok and check.metadata is not None
        ]
    return sorted(skills, key=lambda skill: skill.name)


def get_skill(config: Config, name: str, expected_revision: str | None = None) -> SkillDocument:
    """Read the main ``SKILL.md`` of the active snapshot of ``name``."""

    with read_lock(config):
        registry = _load_checked_registry(config)
        entry = _active_entry(registry, name)
        _check_revision(entry, expected_revision)
        snapshot = _checked_snapshot(config, entry)
        data = _read_verified_file(config, entry, snapshot, SKILL_FILENAME)
        text = _decode(data, SKILL_FILENAME)
        parsed = parse_skill_markdown(text)
        metadata, _, _ = validate_metadata(parsed.metadata_raw, name)
        return SkillDocument(
            name=name,
            revision=str(entry.revision),
            content=text,
            metadata=metadata.to_dict() if metadata else {"name": name},
        )


def get_skill_file(
    config: Config, name: str, path: str, expected_revision: str | None = None
) -> SkillFile:
    """Read one permitted supporting text file from the active snapshot."""

    rel = safe_relative_path(path)
    if rel == SKILL_FILENAME:
        raise InvalidRequestError(f"use the main skill retrieval for {SKILL_FILENAME}")
    with read_lock(config):
        registry = _load_checked_registry(config)
        entry = _active_entry(registry, name)
        _check_revision(entry, expected_revision)
        snapshot = _checked_snapshot(config, entry)
        data = _read_verified_file(config, entry, snapshot, rel)
        return SkillFile(name=name, revision=str(entry.revision), path=rel, content=_decode(data, rel))
