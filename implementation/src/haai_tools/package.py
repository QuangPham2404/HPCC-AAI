"""Non-executing package inspection and content identity (TOOLS-DESIGN.md §5.3).

Inspection only reads: it never runs, imports, compiles or probes package
content. The work is bounded by the configured package limits. The content
identity is a SHA-256 over every directory and file of the package — relative
path, owner-execute bit, size and bytes — so changing a support file or an
execute permission changes the identity, while timestamps, ownership and
read/write permissions do not. Maintainer files (``tests/``) are covered too.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config
from .errors import LibraryError
from .files import read_regular
from .manifest import (
    BASH,
    MANIFEST_FILENAME,
    MAX_MANIFEST_BYTES,
    MAX_NAME_CHARS,
    NATIVE,
    PYTHON,
    ToolDefinition,
    parse_manifest,
    tool_name,
    valid_package_name,
)

MAX_DEPTH = 12
MAX_PATH_CHARS = 512
_IDENTITY_VERSION = b"haai-tools-package-v1\n"
_ELF_MAGIC = b"\x7fELF"
_SUFFIXES = {PYTHON: (".py",), BASH: (".sh", ".bash")}
_BAD_NAME = re.compile(r"[\x00-\x1f\x7f\\]")


@dataclass(frozen=True)
class Diagnostic:
    """One finding: an error invalidates the package, a warning does not."""

    severity: str
    code: str
    message: str
    path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "code": self.code, "message": self.message, "path": self.path}


@dataclass
class PackageReport:
    """Validation result of one package directory (or invalid entry)."""

    name: str
    path: Path
    exists: bool = True
    errors: list[Diagnostic] = field(default_factory=list)
    warnings: list[Diagnostic] = field(default_factory=list)
    definition: ToolDefinition | None = None
    claimed_name: str | None = None
    checksum: str | None = None
    file_count: int = 0
    total_bytes: int = 0

    @property
    def valid(self) -> bool:
        return not self.errors

    def error(self, code: str, message: str, path: str | None = None) -> None:
        self.errors.append(Diagnostic("error", code, message, path))

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "tool_name": tool_name(self.name) if valid_package_name(self.name) else None,
            "path": str(self.path),
            "exists": self.exists,
            "valid": self.valid,
            "errors": [item.to_dict() for item in self.errors],
            "warnings": [item.to_dict() for item in self.warnings],
            "definition": self.definition.to_dict() if self.definition else None,
            "checksum": self.checksum,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
        }


@dataclass
class LibraryReport:
    """Validation result of the complete editable library."""

    source_dir: Path
    packages: list[PackageReport] = field(default_factory=list)

    @property
    def valid_count(self) -> int:
        return sum(package.valid for package in self.packages)

    @property
    def invalid_count(self) -> int:
        return len(self.packages) - self.valid_count

    def by_name(self, name: str) -> PackageReport | None:
        return next((package for package in self.packages if package.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_dir": str(self.source_dir),
            "total": len(self.packages),
            "valid": self.valid_count,
            "invalid": self.invalid_count,
            "packages": [package.to_dict() for package in self.packages],
        }


@dataclass(frozen=True)
class _File:
    executable: bool
    head: bytes


def _scan(root: Path, limits: Config, report: PackageReport) -> tuple[dict[str, _File], bytes | None]:
    """Walk and hash one package. Findings go to ``report``; the checksum is
    set only for a complete tree of supported entries. Returns the files and
    the exact manifest bytes that were hashed."""

    files: dict[str, _File] = {}
    manifest: bytes | None = None
    records: list[tuple[str, bytes]] = []
    entries = 0
    pending: list[tuple[Path, str, int]] = [(root, "", 0)]
    while pending:
        directory, prefix, depth = pending.pop()
        try:
            children = []
            with os.scandir(directory) as iterator:
                for child in iterator:
                    entries += 1
                    if entries > limits.max_package_files:
                        report.error("E_TOO_MANY_FILES", f"more than {limits.max_package_files} files and directories")
                        return files, manifest
                    children.append(child)
        except OSError as exc:
            report.error("E_UNREADABLE", f"cannot list directory ({exc.strerror})", prefix or ".")
            continue
        for child in sorted(children, key=lambda item: item.name):
            rel = f"{prefix}/{child.name}" if prefix else child.name
            shown = rel.encode("utf-8", "backslashreplace").decode("utf-8")
            try:
                info = child.stat(follow_symlinks=False)
            except OSError as exc:
                report.error("E_UNREADABLE", f"cannot inspect entry ({exc.strerror})", shown)
                continue
            if stat.S_ISLNK(info.st_mode):
                report.error("E_SYMLINK", "symlinks are not allowed in a tool package; copy the file instead", shown)
                continue
            if shown != rel or _BAD_NAME.search(child.name) or len(rel) > MAX_PATH_CHARS:
                report.error("E_BAD_NAME", "unsupported characters in the name, or the path is too long", repr(shown))
                continue
            if child.name.startswith("."):
                report.error("E_HIDDEN_ENTRY", "hidden entries are not allowed in a tool package", rel)
                continue
            if child.name == "__pycache__" or child.name.endswith(".pyc"):
                report.error("E_BYTECODE", "generated Python bytecode is not packaged; delete it", rel)
                continue
            if stat.S_ISDIR(info.st_mode):
                if depth + 1 > MAX_DEPTH:
                    report.error("E_TOO_DEEP", f"nested more than {MAX_DEPTH} directories", rel)
                    continue
                records.append((rel, b"dir"))
                pending.append((Path(child.path), rel, depth + 1))
                continue
            if not stat.S_ISREG(info.st_mode):
                report.error("E_SPECIAL_FILE", "devices, sockets and FIFOs are not allowed", rel)
                continue
            if info.st_mode & (stat.S_ISUID | stat.S_ISGID):
                report.error("E_PRIVILEGED_MODE", "setuid/setgid files are not allowed", rel)
                continue
            remaining = limits.max_package_bytes - report.total_bytes
            if info.st_size > remaining:
                report.error("E_PACKAGE_TOO_LARGE", f"the package exceeds {limits.max_package_bytes} bytes", rel)
                return files, manifest
            try:
                data, opened = read_regular(Path(child.path), remaining)
            except (OSError, ValueError) as exc:
                reason = exc.strerror if isinstance(exc, OSError) else exc
                report.error("E_UNREADABLE", f"cannot read file ({reason})", rel)
                continue
            report.file_count += 1
            report.total_bytes += len(data)
            executable = bool(opened.st_mode & stat.S_IXUSR)
            files[rel] = _File(executable, data[:4096])
            if rel == MANIFEST_FILENAME:
                manifest = data
            mark = b"x" if executable else b"-"
            records.append((rel, b"file %s %d %s" % (mark, len(data), hashlib.sha256(data).hexdigest().encode())))
    if not report.errors:
        identity = hashlib.sha256(_IDENTITY_VERSION)
        for rel, record in sorted(records):
            identity.update(rel.encode("utf-8") + b"\0" + record + b"\n")
        report.checksum = identity.hexdigest()
    return files, manifest


def _check_entrypoint(report: PackageReport, definition: ToolDefinition, files: dict[str, _File]) -> None:
    entry = files.get(definition.entrypoint)
    rel = definition.entrypoint
    if entry is None:
        report.error("E_ENTRYPOINT_MISSING", "the declared entrypoint is not a regular file of the package", rel)
        return
    is_binary = entry.head.startswith(_ELF_MAGIC)
    if definition.runtime == NATIVE:
        if not is_binary:
            report.error("E_ENTRYPOINT_TYPE", "a native entrypoint must be a Linux (ELF) executable", rel)
        if not entry.executable:
            report.error("E_ENTRYPOINT_MODE", "a native entrypoint needs the owner execute permission (chmod u+x)", rel)
        return
    suffixes = _SUFFIXES[definition.runtime]
    if not rel.endswith(suffixes) or is_binary or b"\0" in entry.head:
        report.error("E_ENTRYPOINT_TYPE", f"a {definition.runtime} entrypoint must be a {'/'.join(suffixes)} script", rel)


def inspect_package(path: Path, limits: Config, *, name: str | None = None) -> PackageReport:
    """Inspect one package directory; always returns a report. ``name`` is the
    package identity when the directory is a stored copy."""

    name = name or path.name
    report = PackageReport(name=name, path=path)
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        report.exists = False
        report.error("E_MISSING_PACKAGE", "the package directory does not exist")
        return report
    except OSError as exc:
        report.error("E_UNREADABLE", f"cannot inspect the package directory ({exc.strerror})")
        return report
    if stat.S_ISLNK(mode):
        report.error("E_SYMLINK", "a package directory cannot be a symlink; copy the package instead")
        return report
    if not stat.S_ISDIR(mode):
        report.error("E_NOT_DIRECTORY", f"a tool package must be a directory containing {MANIFEST_FILENAME}")
        return report
    if not valid_package_name(name):
        report.error(
            "E_DIRECTORY_NAME",
            f"a package directory name must be 1-{MAX_NAME_CHARS} lowercase letters, digits and single hyphens, "
            f"starting with a letter",
        )
    files, manifest = _scan(path, limits, report)
    if manifest is None:
        if not any(item.path == MANIFEST_FILENAME for item in report.errors):
            report.error("E_MISSING_MANIFEST", f"the required file {MANIFEST_FILENAME} is missing")
        return report
    if len(manifest) > MAX_MANIFEST_BYTES:
        report.error("E_MANIFEST", f"larger than {MAX_MANIFEST_BYTES} bytes", MANIFEST_FILENAME)
        return report
    definition, problems, report.claimed_name = parse_manifest(manifest, name)
    for code, message in problems:
        report.error(code, message, MANIFEST_FILENAME)
    if definition is not None:
        _check_entrypoint(report, definition, files)
        report.definition = definition
    return report


def validate_package(path: Path, limits: Config, *, name: str | None = None) -> PackageReport:
    """Validate one package for publication: inspection plus the instance's
    timeout ceiling. (An approved snapshot is only inspected: a later, lower
    ceiling caps its timeout instead of invalidating it.)"""

    report = inspect_package(path, limits, name=name)
    timeout = report.definition.timeout_seconds if report.definition else None
    if timeout is not None and timeout > limits.max_timeout_seconds:
        report.error(
            "E_TIMEOUT",
            f"timeout_seconds {timeout:g} exceeds the instance maximum "
            f"execution.max_timeout_seconds ({limits.max_timeout_seconds:g})",
            MANIFEST_FILENAME,
        )
    return report


def validate_library(config: Config) -> LibraryReport:
    """Validate every entry of the editable library in name order. Entries
    that are not packages are reported, never ignored."""

    source = config.source_dir
    problem = config.location_problem(source)
    if problem:
        raise LibraryError(f"unsafe source library: {problem}")
    names: list[str] = []
    try:
        with os.scandir(source) as iterator:
            for entry in iterator:
                names.append(entry.name)
                if len(names) > config.max_packages:
                    raise LibraryError(f"{source} has more than limits.max_packages ({config.max_packages}) entries")
    except FileNotFoundError:
        raise LibraryError(f"source library not found: {source}; create it (an empty directory is valid)") from None
    except OSError as exc:
        raise LibraryError(f"cannot list the source library {source}: {exc.strerror}") from exc
    report = LibraryReport(source, [validate_package(source / name, config) for name in sorted(names)])
    owners = {tool_name(package.name): package for package in report.packages if valid_package_name(package.name)}
    for package in report.packages:
        owner = owners.get(package.claimed_name or "")
        if owner is not None and owner is not package:
            message = f"the name {package.claimed_name!r} belongs to package {owner.name!r}; names must be unique"
            package.error("E_DUPLICATE_NAME", message, MANIFEST_FILENAME)
            owner.warnings.append(
                Diagnostic("warning", "W_NAME_CONFLICT", f"package {package.name!r} also claims this name", MANIFEST_FILENAME)
            )
    return report
