"""Publication identity, path and content policy (TOOLS-DESIGN.md §6.3).

Every consumer — status, discovery, execution and each mutation — obtains an
active snapshot through :func:`inspect_snapshot`:

- ``ok``: canonical location, content matches the approved revision;
- ``missing``: a legitimate location that does not exist;
- ``corrupt``: a legitimate location whose content is not the approved package;
- ``unsafe``: malformed identity or pointer, or a redirected path. Nothing is
  read, written or deleted there.

The only valid location of a revision is ``<published>/<package>/<revision>``.
Verification hashes the complete package on every use and is not cached: file
timestamps cannot prove that content is unchanged. Details never contain
registry-supplied paths.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .errors import PublicationError
from .files import read_regular
from .manifest import ToolDefinition, valid_package_name
from .package import inspect_package
from .registry import ToolState

OK = "ok"
MISSING = "missing"
CORRUPT = "corrupt"
UNSAFE = "unsafe"

_STAGING = re.compile(r"\.staging-[0-9]+-[0-9a-f]{12}")
_REVISION = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SnapshotCheck:
    """Classification of one active registry entry's snapshot."""

    state: str
    path: Path
    detail: str = ""
    definition: ToolDefinition | None = None

    @property
    def ok(self) -> bool:
        return self.state == OK


def snapshot_path(config: Config, name: str, revision: str) -> Path:
    return config.published_dir / name / revision


def staging_path(tool_dir: Path) -> Path:
    return tool_dir / f".staging-{os.getpid()}-{secrets.token_hex(6)}"


def is_staging_name(name: str) -> bool:
    return _STAGING.fullmatch(name) is not None


def valid_revision(value: object) -> bool:
    return isinstance(value, str) and _REVISION.fullmatch(value) is not None


def inspect_snapshot(config: Config, entry: ToolState) -> SnapshotCheck:
    """Classify the snapshot of one active registry entry."""

    if not valid_package_name(entry.name) or not valid_revision(entry.revision):
        return SnapshotCheck(UNSAFE, config.published_dir, "malformed package name or revision in the registry")
    path = snapshot_path(config, entry.name, str(entry.revision))
    if entry.checksum != entry.revision:
        return SnapshotCheck(UNSAFE, path, "the recorded checksum and revision disagree")
    if entry.snapshot != config.relative(path):
        return SnapshotCheck(UNSAFE, path, "the recorded snapshot is not the canonical location of this revision")
    problem = config.location_problem(path)
    if problem:
        return SnapshotCheck(UNSAFE, path, problem)
    report = inspect_package(path, config, name=entry.name)
    if not report.exists:
        return SnapshotCheck(MISSING, path, "the snapshot directory does not exist")
    if report.checksum != entry.revision:
        return SnapshotCheck(CORRUPT, path, "the content does not match the approved revision")
    if not report.valid or report.definition is None:
        return SnapshotCheck(CORRUPT, path, "the content is not a valid package")
    return SnapshotCheck(OK, path, definition=report.definition)


def is_owned_snapshot(config: Config, path: Path) -> bool:
    """Whether an unreferenced directory is provably a HAAI snapshot: its name
    is the content identity of what it contains."""

    return valid_revision(path.name) and inspect_package(path, config, name=path.parent.name).checksum == path.name


def copy_package(source: Path, target: Path, config: Config) -> None:
    """Independent private copy of regular files and directories. Modes keep
    their read/execute bits and lose every write bit, so neither a tool nor an
    administrator edits a published file by accident."""

    budget = [config.max_package_files, config.max_package_bytes]

    def copy(src: Path, dst: Path) -> None:
        dst.mkdir()
        with os.scandir(src) as iterator:
            for child in iterator:
                budget[0] -= 1
                info = child.stat(follow_symlinks=False)
                if budget[0] < 0:
                    raise PublicationError("the package grew beyond its limits while it was copied")
                if stat.S_ISDIR(info.st_mode):
                    copy(Path(child.path), dst / child.name)
                    continue
                try:
                    data, opened = read_regular(Path(child.path), budget[1])
                except ValueError as exc:
                    raise PublicationError(f"cannot copy {child.name!r}: {exc}") from exc
                budget[1] -= len(data)
                with open(dst / child.name, "xb") as handle:
                    handle.write(data)
                    os.fchmod(handle.fileno(), stat.S_IMODE(opened.st_mode) & 0o555)

    copy(source, target)


def retire(path: Path) -> None:
    """Delete one HAAI-owned directory. It first gets a staging name, so an
    interrupted deletion never leaves a partial tree under a revision name."""

    if not is_staging_name(path.name):
        doomed = staging_path(path.parent)
        os.rename(path, doomed)
        path = doomed
    shutil.rmtree(path)
