"""The HAAI tool package manifest, ``tool.yaml`` (TOOLS-DESIGN.md §4.2).

Identity: a package is a directory named with lowercase letters, digits and
single hyphens, starting with a letter (``calculate-sum``). The advertised MCP
name is that name with underscores (``calculate_sum``). The mapping is
one-to-one, so two valid packages can never claim the same MCP name.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from .files import parse_yaml_mapping
from .schema import check_input_schema

MANIFEST_FILENAME = "tool.yaml"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_NAME_CHARS = 64
MAX_DESCRIPTION_CHARS = 1024
MAX_ENTRYPOINT_CHARS = 512

PYTHON = "python"
BASH = "bash"
NATIVE = "native"
RUNTIMES = (PYTHON, BASH, NATIVE)

_PACKAGE_NAME = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_REQUIRED = ("name", "description", "runtime", "entrypoint", "input_schema")
_FIELDS = (*_REQUIRED, "timeout_seconds")


@dataclass(frozen=True)
class ToolDefinition:
    """The validated contract of one tool."""

    name: str
    description: str
    runtime: str
    entrypoint: str
    input_schema: dict[str, Any]
    timeout_seconds: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in _FIELDS}


def valid_package_name(name: object) -> bool:
    return isinstance(name, str) and len(name) <= MAX_NAME_CHARS and _PACKAGE_NAME.fullmatch(name) is not None


def tool_name(package: str) -> str:
    """The MCP tool name of a package directory name."""

    return package.replace("-", "_")


def package_name(tool: str) -> str | None:
    """The package directory name of an MCP tool name, or None."""

    package = tool.replace("_", "-") if isinstance(tool, str) and "-" not in tool else None
    return package if valid_package_name(package) else None


def _entrypoint_problem(value: Any) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_ENTRYPOINT_CHARS:
        return "must be the package-relative path of a packaged file"
    if value.startswith("/") or "\\" in value or _CONTROL.search(value) or "\n" in value or "\t" in value:
        return "must be a relative path without backslashes or control characters"
    if any(part in ("", ".", "..") for part in value.split("/")):
        return "must not contain empty, '.' or '..' components"
    if value == MANIFEST_FILENAME:
        return "cannot be the manifest itself"
    return None


def parse_manifest(data: bytes, package: str) -> tuple[ToolDefinition | None, list[tuple[str, str]], str | None]:
    """Parse and check a manifest without touching any other file.

    Returns (definition or None, [(code, message)], claimed name)."""

    try:
        raw = parse_yaml_mapping(data)
    except ValueError as exc:
        return None, [("E_MANIFEST", str(exc))], None
    problems: list[tuple[str, str]] = []
    unknown = sorted(set(raw) - set(_FIELDS))
    if unknown:
        problems.append(("E_UNKNOWN_FIELD", f"unknown field(s) {unknown}; allowed fields: {list(_FIELDS)}"))
    missing = [field for field in _REQUIRED if raw.get(field) is None]
    if missing:
        problems.append(("E_MISSING_FIELD", f"required field(s) missing: {missing}"))

    name = raw.get("name")
    if name is not None and name != tool_name(package):
        problems.append(
            ("E_NAME", f"name {name!r} must be {tool_name(package)!r}: the package directory name with '_' instead of '-'")
        )
    description = raw.get("description")
    if description is not None:
        if not isinstance(description, str) or not 1 <= len(description.strip()) <= MAX_DESCRIPTION_CHARS:
            problems.append(("E_DESCRIPTION", f"description must be text of 1-{MAX_DESCRIPTION_CHARS} characters"))
        elif _CONTROL.search(description):
            problems.append(("E_DESCRIPTION", "description contains control characters"))
    runtime = raw.get("runtime")
    if runtime is not None and (not isinstance(runtime, str) or runtime not in RUNTIMES):
        problems.append(("E_RUNTIME", f"runtime must be one of {list(RUNTIMES)}, got {runtime!r}"))
    entrypoint = raw.get("entrypoint")
    if entrypoint is not None and (problem := _entrypoint_problem(entrypoint)):
        problems.append(("E_ENTRYPOINT", f"entrypoint {problem}, got {entrypoint!r}"))
    schema = raw.get("input_schema")
    if schema is not None:
        problems.extend(("E_SCHEMA", message) for message in check_input_schema(schema)[:20])
    timeout = raw.get("timeout_seconds")
    if "timeout_seconds" in raw and (
        isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout < 0.1
    ):
        problems.append(("E_TIMEOUT", f"timeout_seconds must be a number of at least 0.1, got {timeout!r}"))

    claimed = name if isinstance(name, str) else None
    if problems:
        return None, problems, claimed
    definition = ToolDefinition(
        name=name,
        description=description.strip(),
        runtime=runtime,
        entrypoint=entrypoint,
        input_schema=schema,
        timeout_seconds=None if timeout is None else float(timeout),
    )
    return definition, [], claimed
