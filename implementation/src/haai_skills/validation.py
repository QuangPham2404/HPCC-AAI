"""Deterministic skill package validation (SKILLS-DESIGN.md §5.3).

Validation is pure filesystem inspection: structural checks (required
``SKILL.md``, valid and matching identity, no duplicate identity), syntactical
checks (safe YAML frontmatter with the required fields), referential checks
(identifiable explicit relative packaged-file references) and package/read
safety (no symlinks, special files, hidden or malformed entries; bounded file
counts and sizes). It never executes scripts, never consults an LLM and never
mutates anything. Every package found in the skills directory is reported —
invalid packages are surfaced, never hidden — and each report carries a
deterministic SHA-256 content checksum used later for change detection.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .config import Config
from .errors import LibraryError, ValidationError
from .frontmatter import (
    NAME_MAX_CHARS,
    NAME_PATTERN,
    SKILL_FILENAME,
    Diagnostic,
    SkillMetadata,
    parse_skill_markdown,
    validate_metadata,
)

MAX_DEPTH = 16
MAX_PATH_CHARS = 1024
MAINTAINER_TESTS_DIR = "tests"
_HASH_CHUNK = 1024 * 1024

_ENTRY_SYMLINK = "symlink"
_ENTRY_FILE = "file"
_ENTRY_SPECIAL = "special"
_ENTRY_DIR = "dir"

_INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_REFERENCE_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)")
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Entry:
    """One filesystem entry of a package, relative to the package root."""

    rel: str
    kind: str
    size: int
    target: str | None = None


@dataclass
class PackageReport:
    """Validation result of one package directory (or invalid entry)."""

    name: str
    path: Path
    exists: bool = True
    errors: list[Diagnostic] = field(default_factory=list)
    warnings: list[Diagnostic] = field(default_factory=list)
    metadata: SkillMetadata | None = None
    checksum: str | None = None
    file_count: int = 0
    total_bytes: int = 0

    @property
    def valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "exists": self.exists,
            "valid": self.valid,
            "errors": [d.to_dict() for d in self.errors],
            "warnings": [d.to_dict() for d in self.warnings],
            "metadata": self.metadata.to_dict() if self.metadata else None,
            "checksum": self.checksum,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
        }


@dataclass
class LibraryReport:
    """Validation result of a complete scan of the skills directory."""

    source_dir: Path
    packages: list[PackageReport] = field(default_factory=list)

    @property
    def valid_count(self) -> int:
        return sum(1 for package in self.packages if package.valid)

    @property
    def invalid_count(self) -> int:
        return len(self.packages) - self.valid_count

    def by_name(self, name: str) -> PackageReport | None:
        for package in self.packages:
            if package.name == name:
                return package
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_dir": str(self.source_dir),
            "total": len(self.packages),
            "valid": self.valid_count,
            "invalid": self.invalid_count,
            "packages": [package.to_dict() for package in self.packages],
        }


def _error(code: str, message: str, rel: str | None = None) -> Diagnostic:
    return Diagnostic("error", code, message, rel)


def _warn(code: str, message: str, rel: str | None = None) -> Diagnostic:
    return Diagnostic("warning", code, message, rel)


def _name_is_text(name: str) -> bool:
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return _CONTROL_CHARS.search(name) is None and "\\" not in name


def _walk_package(
    root: Path, limits: Config, *, stop_at_limits: bool = False
) -> tuple[list[Entry], list[Diagnostic], int, int]:
    """Walk one package deterministically (sorted at every level), refusing
    symlinks, special files, hidden or malformed names and oversized trees.
    ``stop_at_limits`` ends the walk once a package limit is exceeded."""

    entries: list[Entry] = []
    errors: list[Diagnostic] = []
    file_count = 0
    total_bytes = 0
    pending: deque[tuple[Path, str, int]] = deque([(root, "", 0)])
    while pending:
        directory, prefix, depth = pending.popleft()
        try:
            children = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError as exc:
            errors.append(_error("E_UNREADABLE", f"cannot list directory: {exc}", prefix or "."))
            continue
        for child in children:
            rel = f"{prefix}{child.name}" if not prefix else f"{prefix}/{child.name}"
            try:
                info = child.stat(follow_symlinks=False)
            except OSError as exc:
                errors.append(_error("E_UNREADABLE", f"cannot stat entry: {exc}", rel))
                continue
            mode = info.st_mode
            if stat.S_ISLNK(mode):
                try:
                    target = os.readlink(child.path)
                except OSError:
                    target = None
                entries.append(Entry(rel, _ENTRY_SYMLINK, 0, target))
                errors.append(
                    _error(
                        "E_SYMLINK",
                        "symlinks are not allowed inside a skill package; copy the referenced "
                        "file into the package instead",
                        rel,
                    )
                )
                continue
            if stat.S_ISDIR(mode):
                if not _name_is_text(child.name):
                    errors.append(_error("E_BAD_NAME", f"directory name contains unsupported characters: {child.name!r}", rel))
                elif child.name.startswith("."):
                    errors.append(_error("E_HIDDEN_ENTRY", "hidden entries are not supported inside a skill package", rel))
                if depth + 1 > MAX_DEPTH:
                    errors.append(_error("E_TOO_DEEP", f"package nesting exceeds {MAX_DEPTH} levels", rel))
                    continue
                entries.append(Entry(rel, _ENTRY_DIR, 0))
                pending.append((Path(child.path), rel, depth + 1))
                continue
            if not stat.S_ISREG(mode):
                errors.append(_error("E_SPECIAL_FILE", "special files (devices, sockets, FIFOs) are not allowed", rel))
                entries.append(Entry(rel, _ENTRY_SPECIAL, 0))
                continue
            file_count += 1
            total_bytes += info.st_size
            if stop_at_limits and (file_count > limits.max_package_files or total_bytes > limits.max_package_bytes):
                pending.clear()
                break
            entries.append(Entry(rel, _ENTRY_FILE, info.st_size))
            if len(rel) > MAX_PATH_CHARS:
                errors.append(_error("E_PATH_TOO_LONG", f"relative path exceeds {MAX_PATH_CHARS} characters", rel))
            if not _name_is_text(child.name):
                errors.append(_error("E_BAD_NAME", f"file name contains unsupported characters: {child.name!r}", rel))
            elif child.name.startswith("."):
                errors.append(_error("E_HIDDEN_ENTRY", "hidden files are not supported inside a skill package", rel))
            if info.st_size > limits.max_file_bytes:
                errors.append(
                    _error(
                        "E_FILE_TOO_LARGE",
                        f"file is {info.st_size} bytes; the limit is {limits.max_file_bytes}",
                        rel,
                    )
                )
    if file_count > limits.max_package_files:
        errors.append(
            _error("E_TOO_MANY_FILES", f"package has {file_count} files; the limit is {limits.max_package_files}")
        )
    if total_bytes > limits.max_package_bytes:
        errors.append(
            _error(
                "E_PACKAGE_TOO_LARGE",
                f"package is {total_bytes} bytes; the limit is {limits.max_package_bytes}",
            )
        )
    return entries, errors, file_count, total_bytes


def compute_checksum(entries: list[Entry], root: Path, digests: dict[str, str] | None = None) -> str:
    """Deterministic SHA-256 over the sorted relative paths and the content
    of every entry (symlink targets and special entries are hashed as
    markers). Identifiers content only — never authorship, safety or
    correctness. ``digests`` collects the SHA-256 of every regular file."""

    hasher = hashlib.sha256()
    for entry in sorted(entries, key=lambda item: item.rel):
        hasher.update(entry.rel.encode("utf-8", "surrogateescape"))
        hasher.update(b"\0")
        hasher.update(entry.kind.encode("ascii"))
        hasher.update(b"\0")
        if entry.kind == _ENTRY_FILE:
            digest = hashlib.sha256()
            try:
                with open(root / entry.rel, "rb") as handle:
                    while True:
                        chunk = handle.read(_HASH_CHUNK)
                        if not chunk:
                            break
                        digest.update(chunk)
                hasher.update(digest.hexdigest().encode("ascii"))
                if digests is not None:
                    digests[entry.rel] = digest.hexdigest()
            except OSError:
                hasher.update(b"unreadable")
        elif entry.kind == _ENTRY_SYMLINK:
            hasher.update(b"link:")
            hasher.update((entry.target or "").encode("utf-8", "surrogateescape"))
        elif entry.kind == _ENTRY_SPECIAL:
            hasher.update(b"special")
        hasher.update(b"\n")
    return hasher.hexdigest()


def package_digest(root: Path, limits: Config) -> tuple[str | None, dict[str, str], str | None]:
    """Checksum of one stored snapshot, using the same hash as publication.

    Returns (checksum, per-file SHA-256 digests, problem). Content is hashed
    only when the tree has a publishable structure and lies within the
    package limits, so the work is bounded by the configured limits. The
    per-file limit is a retrieval concern and does not affect identity."""

    entries, findings, _, _ = _walk_package(root, limits, stop_at_limits=True)
    for finding in findings:
        if finding.code == "E_FILE_TOO_LARGE":
            continue
        if finding.code in ("E_TOO_MANY_FILES", "E_PACKAGE_TOO_LARGE"):
            return None, {}, "the content exceeds the configured package limits"
        kind = finding.code.removeprefix("E_").replace("_", " ").lower()
        return None, {}, f"the content contains an unsupported entry ({kind})"
    digests: dict[str, str] = {}
    return compute_checksum(entries, root, digests), digests, None


def _read_text(path: Path, limits: Config) -> str:
    if path.stat().st_size > limits.max_file_bytes:
        raise ValueError("file exceeds the size limit")
    return path.read_text(encoding="utf-8")


def _check_reference(
    target: str, md_rel: str, package_root: Path, top_dirs: set[str], found: dict[str, Diagnostic]
) -> None:
    """Validate one explicit relative reference; record missing or unsafe
    references once per (file, target)."""

    candidate = target.strip()
    if candidate.startswith("<") and candidate.endswith(">"):
        candidate = candidate[1:-1]
    if not candidate or candidate.startswith("#") or candidate.startswith("//"):
        return
    if _URL_SCHEME.match(candidate):
        return
    candidate = unquote(candidate.split("#", 1)[0].split("?", 1)[0])
    if not candidate:
        return
    unsafe = (
        candidate.startswith("/")
        or candidate.startswith("~")
        or "\\" in candidate
        or _CONTROL_CHARS.search(candidate) is not None
        or any(part == ".." for part in candidate.split("/"))
    )
    if unsafe:
        found.setdefault(
            (md_rel, target),
            _error(
                "E_REFERENCE_UNSAFE",
                f"reference {target!r} must be a relative path inside the package "
                f"(no absolute paths, '..' or backslashes)",
                md_rel,
            ),
        )
        return
    parts = [part for part in candidate.split("/") if part not in ("", ".")]
    if not parts:
        return
    if parts[0] == MAINTAINER_TESTS_DIR:
        found.setdefault(
            (md_rel, target),
            _warn(
                "W_REFERENCE_TESTS",
                f"reference {target!r} points into the maintainer tests directory, which is "
                f"not published as a user resource",
                md_rel,
            ),
        )
        return
    if parts[0].startswith("."):
        found.setdefault(
            (md_rel, target),
            _error("E_REFERENCE_UNSAFE", f"reference {target!r} points to a hidden entry", md_rel),
        )
        return
    normalized = os.path.normpath(package_root.joinpath(*parts))
    if not normalized.startswith(str(package_root) + os.sep) and normalized != str(package_root):
        found.setdefault(
            (md_rel, target),
            _error("E_REFERENCE_UNSAFE", f"reference {target!r} escapes the package", md_rel),
        )
        return
    if not os.path.lexists(normalized):
        found.setdefault(
            (md_rel, target),
            _error("E_REFERENCE_MISSING", f"referenced package file does not exist: {target}", md_rel),
        )


def _check_references(
    text: str,
    md_rel: str,
    package_root: Path,
    entries: list[Entry],
    errors: list[Diagnostic],
    warnings: list[Diagnostic],
) -> None:
    top_dirs = {entry.rel.split("/", 1)[0] for entry in entries if entry.kind == _ENTRY_DIR and "/" not in entry.rel}
    found: dict[tuple[str, str], Diagnostic] = {}
    for match in _INLINE_LINK.finditer(text):
        _check_reference(match.group(1), md_rel, package_root, top_dirs, found)
    for line in text.splitlines():
        match = _REFERENCE_DEFINITION.match(line)
        if match:
            _check_reference(match.group(1), md_rel, package_root, top_dirs, found)
    for match in _CODE_SPAN.finditer(text):
        candidate = match.group(1).strip()
        if "/" not in candidate or candidate.startswith("/") or any(ch.isspace() for ch in candidate):
            continue
        first = candidate.split("/", 1)[0]
        if first not in top_dirs:
            continue
        _check_reference(candidate, md_rel, package_root, top_dirs, found)
    for diagnostic in found.values():
        (warnings if diagnostic.severity == "warning" else errors).append(diagnostic)


def validate_package(path: Path, limits: Config, *, name: str | None = None) -> PackageReport:
    """Validate one package directory. Always returns a report (never raises
    for invalid content); only an unusable bundle configuration propagates.
    ``name`` overrides the identity when a copy is validated outside its final
    directory (publication staging)."""

    path = Path(path)
    name = name or path.name
    report = PackageReport(name=name, path=path)
    if not path.exists() and not path.is_symlink():
        report.exists = False
        report.errors.append(_error("E_MISSING_PACKAGE", f"package directory does not exist: {path}"))
        return report
    if path.is_symlink():
        report.errors.append(
            _error("E_SYMLINK_PACKAGE", "a skill package directory cannot be a symlink; copy the package into the skills directory")
        )
        return report
    if not path.is_dir():
        report.errors.append(_error("E_NOT_DIRECTORY", "a skill package must be a directory containing SKILL.md"))
        return report
    if not NAME_PATTERN.match(name) or len(name) > NAME_MAX_CHARS:
        report.errors.append(
            _error(
                "E_INVALID_DIRECTORY_NAME",
                f"package directory name {name!r} must be 1-{NAME_MAX_CHARS} characters of lowercase "
                f"letters, digits and single hyphens (no leading/trailing hyphen)",
            )
        )

    entries, walk_errors, file_count, total_bytes = _walk_package(path, limits)
    report.errors.extend(walk_errors)
    report.file_count = file_count
    report.total_bytes = total_bytes
    report.checksum = compute_checksum(entries, path)

    skill_md = path / SKILL_FILENAME
    skill_entry = next((entry for entry in entries if entry.rel == SKILL_FILENAME), None)
    if skill_entry is None:
        report.errors.append(_error("E_MISSING_SKILL_MD", f"required file {SKILL_FILENAME} is missing"))
        return report
    if skill_entry.kind != _ENTRY_FILE:
        return report
    try:
        text = _read_text(skill_md, limits)
    except (UnicodeDecodeError, ValueError) as exc:
        report.errors.append(_error("E_UNREADABLE_SKILL_MD", f"{SKILL_FILENAME} is not readable UTF-8 text within the size limit: {exc}", SKILL_FILENAME))
        return report
    except OSError as exc:
        report.errors.append(_error("E_UNREADABLE", f"cannot read {SKILL_FILENAME}: {exc}", SKILL_FILENAME))
        return report

    try:
        parsed = parse_skill_markdown(text)
    except ValidationError as exc:
        report.errors.append(_error("E_FRONTMATTER", str(exc), SKILL_FILENAME))
        return report
    metadata, errors, warnings = validate_metadata(parsed.metadata_raw, name)
    report.errors.extend(errors)
    report.warnings.extend(warnings)
    report.metadata = metadata
    if not parsed.body.strip():
        report.errors.append(
            _error("E_EMPTY_BODY", f"{SKILL_FILENAME} has no instruction body after the frontmatter", SKILL_FILENAME)
        )
    elif len(parsed.body.splitlines()) > 500:
        report.warnings.append(
            _warn("W_LONG_BODY", "the instruction body exceeds 500 lines; consider moving detail into references/", SKILL_FILENAME)
        )

    reference_errors: list[Diagnostic] = []
    reference_warnings: list[Diagnostic] = []
    _check_references(text, SKILL_FILENAME, path, entries, reference_errors, reference_warnings)
    for entry in sorted(entries, key=lambda item: item.rel):
        if entry.kind != _ENTRY_FILE or not entry.rel.lower().endswith(".md") or entry.rel == SKILL_FILENAME:
            continue
        if entry.rel.split("/", 1)[0] == MAINTAINER_TESTS_DIR:
            continue
        if entry.size > limits.max_file_bytes:
            continue
        try:
            _check_references(
                _read_text(path / entry.rel, limits), entry.rel, path, entries, reference_errors, reference_warnings
            )
        except (UnicodeDecodeError, ValueError, OSError):
            continue
    report.errors.extend(reference_errors)
    report.warnings.extend(reference_warnings)
    return report


def validate_library(source_dir: Path, limits: Config) -> LibraryReport:
    """Scan and validate every entry of the skills directory (sorted by
    name). Non-directory entries are reported as invalid packages rather
    than ignored."""

    source_dir = Path(source_dir)
    if not source_dir.exists():
        raise LibraryError(
            f"skills directory not found: {source_dir}; create it (an empty directory is a valid library)"
        )
    if not source_dir.is_dir():
        raise LibraryError(f"skills path is not a directory: {source_dir}")
    report = LibraryReport(source_dir=source_dir)
    try:
        names = sorted(entry.name for entry in os.scandir(source_dir))
    except OSError as exc:
        raise LibraryError(f"cannot list skills directory {source_dir}: {exc}") from exc
    for name in names:
        report.packages.append(validate_package(source_dir / name, limits))
    seen: dict[str, str] = {}
    for package in report.packages:
        if package.metadata is None:
            continue
        claimed = package.metadata.name
        if claimed in seen:
            package.errors.append(
                _error(
                    "E_DUPLICATE_NAME",
                    f"skill name {claimed!r} is also claimed by package {seen[claimed]!r}; names must be unique",
                    SKILL_FILENAME,
                )
            )
        else:
            seen[claimed] = package.name
    return report
