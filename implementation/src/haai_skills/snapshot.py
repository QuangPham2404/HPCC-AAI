"""Publication path, identity and content policy (SKILLS-DESIGN.md §5.1, §6).

The registry is generated state, but it is also input: a damaged or edited
entry must never direct a read, write or deletion at anything except the
declared skill's own snapshot. Every consumer — status, discovery, retrieval
and each mutating operation — therefore obtains the active snapshot through
:func:`inspect_snapshot`, which classifies a published entry as

- ``ok``: canonical location, content matches the recorded revision;
- ``missing``: a legitimate location that does not exist;
- ``corrupt``: a legitimate location whose content is not the approved package;
- ``unsafe``: a malformed identity or pointer, or a symlink or non-directory
  on the way to the snapshot. Nothing may be read, written or deleted there.

The only valid location of a revision is ``<published>/<name>/<revision>``
below the *configured* published directory, reached without any symlink. The
registry and the catalogue follow the same path rule: every registry read goes
through :func:`read_registry` and every mutation starts with
:func:`require_safe_layout`.
Details never contain registry-supplied paths, so they are safe to show to
remote clients. Verification hashes the complete package on every use and is
deliberately not cached: file timestamps cannot prove that content is
unchanged, and the work is bounded by the package limits. Callers hold the instance's shared or exclusive lock.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config, state_path_problem
from .errors import PublicationError, StateError, ValidationError
from .frontmatter import (
    NAME_MAX_CHARS,
    NAME_PATTERN,
    SKILL_FILENAME,
    SkillMetadata,
    parse_skill_markdown,
    validate_metadata,
)
from .registry import Registry, SkillState, load_registry
from .validation import package_digest

OK = "ok"
MISSING = "missing"
CORRUPT = "corrupt"
UNSAFE = "unsafe"

STAGING_PREFIX = ".staging-"
_STAGING_NAME = re.compile(r"\.staging-[0-9]+-[0-9a-f]{12}")
_REVISION = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SnapshotCheck:
    """Classification of one published entry's active snapshot."""

    state: str
    path: Path
    detail: str = ""
    metadata: SkillMetadata | None = None
    digests: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.state == OK


def valid_name(name: object) -> bool:
    return isinstance(name, str) and len(name) <= NAME_MAX_CHARS and NAME_PATTERN.fullmatch(name) is not None


def valid_revision(revision: object) -> bool:
    return isinstance(revision, str) and _REVISION.fullmatch(revision) is not None


def require_name(name: object) -> None:
    if not valid_name(name):
        raise PublicationError(
            f"invalid skill name {name!r}: expected 1-{NAME_MAX_CHARS} lowercase letters, digits and single hyphens"
        )


def bundle_relative(config: Config, path: Path) -> str:
    return Path(os.path.relpath(path, config.bundle_dir)).as_posix()


def snapshot_path(config: Config, name: str, revision: str) -> Path:
    return config.published_dir / name / revision


def staging_path(skill_dir: Path) -> Path:
    """A fresh HAAI-owned private name inside a skill's published directory."""

    return skill_dir / f"{STAGING_PREFIX}{os.getpid()}-{secrets.token_hex(6)}"


def is_staging_name(name: str) -> bool:
    return _STAGING_NAME.fullmatch(name) is not None


def path_problem(config: Config, path: Path, *, file: bool = False) -> str | None:
    """The configuration-time check, repeated at every use of a location."""

    return state_path_problem(config.bundle_dir, path, file=file)


def require_safe_path(config: Config, path: Path, *, file: bool = False) -> None:
    problem = path_problem(config, path, file=file)
    if problem:
        raise StateError(
            f"unsafe library state: {problem}; nothing was changed there — inspect it manually"
        )


def require_safe_layout(config: Config) -> None:
    """Refuse a mutation while any generated location is redirected."""

    require_safe_path(config, config.published_dir)
    require_safe_path(config, config.registry_path, file=True)
    require_safe_path(config, config.catalogue_path, file=True)


def read_registry(config: Config) -> Registry | None:
    """Load the instance's registry, never through a redirected path."""

    require_safe_path(config, config.registry_path, file=True)
    return load_registry(config.registry_path)


def inspect_snapshot(config: Config, entry: SkillState) -> SnapshotCheck:
    """Classify the active snapshot of one *published* registry entry."""

    if not valid_name(entry.name) or not valid_revision(entry.revision):
        return SnapshotCheck(UNSAFE, config.published_dir, "malformed skill name or revision in the registry")
    path = snapshot_path(config, entry.name, str(entry.revision))
    if entry.checksum != entry.revision:
        return SnapshotCheck(UNSAFE, path, "the recorded checksum and revision disagree")
    if entry.snapshot != bundle_relative(config, path):
        return SnapshotCheck(
            UNSAFE, path, "the recorded snapshot is not the canonical location of this skill and revision"
        )
    problem = path_problem(config, path)
    if problem:
        return SnapshotCheck(UNSAFE, path, problem)
    if not path.exists():
        return SnapshotCheck(MISSING, path, "the snapshot directory does not exist")
    checksum, digests, problem = package_digest(path, config)
    if problem:
        return SnapshotCheck(CORRUPT, path, problem)
    if checksum != entry.revision:
        return SnapshotCheck(CORRUPT, path, "the content does not match the approved revision")
    metadata = _read_metadata(path, entry.name, digests)
    if metadata is None:
        return SnapshotCheck(CORRUPT, path, f"{SKILL_FILENAME} has no valid metadata for this skill")
    return SnapshotCheck(OK, path, metadata=metadata, digests=digests)


def matches_digest(data: bytes, expected: str | None) -> bool:
    """Whether bytes just read are the ones covered by a verification, so an
    uncoordinated edit between hashing and reading is noticed."""

    return expected is not None and hashlib.sha256(data).hexdigest() == expected


def _read_metadata(path: Path, name: str, digests: dict[str, str]) -> SkillMetadata | None:
    try:
        data = (path / SKILL_FILENAME).read_bytes()
        if not matches_digest(data, digests.get(SKILL_FILENAME)):
            return None
        parsed = parse_skill_markdown(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError):
        return None
    metadata, errors, _ = validate_metadata(parsed.metadata_raw, name)
    return None if errors else metadata


def is_owned_snapshot(config: Config, path: Path) -> bool:
    """Whether an unreferenced directory is provably a HAAI snapshot: a real
    directory whose name is the checksum of its own content."""

    if not valid_revision(path.name) or path.is_symlink() or not path.is_dir():
        return False
    checksum, _, problem = package_digest(path, config)
    return problem is None and checksum == path.name
