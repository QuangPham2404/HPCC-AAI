"""Supported input-schema subset and argument validation (TOOLS-DESIGN.md §4.2).

A tool's ``input_schema`` is a bounded, closed subset of JSON Schema 2020-12.
Everything outside it — references, combinators, patterns, defaults — is
rejected at validation time instead of being silently ignored, so an accepted
schema is enforced completely. Every schema node declares one ``type``; every
object declares ``additionalProperties: false``. ``title`` and ``description``
are the only annotations.

Evaluation uses ``jsonschema``, which the pinned MCP SDK already requires and
the lockfile therefore already contains.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

MAX_SCHEMA_BYTES = 16 * 1024
MAX_SCHEMA_DEPTH = 6
MAX_SCHEMA_NODES = 200
MAX_ENUM_VALUES = 100
MAX_ANNOTATION_CHARS = 1024
MAX_VALUE_DEPTH = 32

_PROPERTY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")
_ANNOTATIONS = {"type", "title", "description"}
_KEYWORDS = {
    "object": {"properties", "required", "additionalProperties"},
    "array": {"items", "minItems", "maxItems"},
    "string": {"enum", "minLength", "maxLength"},
    "integer": {"enum", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"},
    "number": {"enum", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"},
    "boolean": {"enum"},
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


_TYPE_CHECKS = {
    "string": lambda value: isinstance(value, str),
    "integer": _is_integer,
    "number": _is_number,
    "boolean": lambda value: isinstance(value, bool),
}


def check_input_schema(schema: Any) -> list[str]:
    """Every problem that makes ``schema`` unsupported (empty: supported)."""

    if not isinstance(schema, dict):
        return ["input_schema must be a mapping"]
    try:
        size = len(json.dumps(schema, allow_nan=False))
    except (TypeError, ValueError, RecursionError):
        return ["input_schema must contain only JSON values"]
    if size > MAX_SCHEMA_BYTES:
        return [f"input_schema is larger than {MAX_SCHEMA_BYTES} bytes"]
    problems: list[str] = []
    if schema.get("type") != "object":
        problems.append("input_schema: the top-level type must be 'object'")
    pending: list[tuple[Any, str, int]] = [(schema, "input_schema", 1)]
    nodes = 0
    while pending:
        node, where, depth = pending.pop(0)
        nodes += 1
        if nodes > MAX_SCHEMA_NODES:
            return [*problems, f"input_schema has more than {MAX_SCHEMA_NODES} nodes"]
        if depth > MAX_SCHEMA_DEPTH:
            problems.append(f"{where}: nested more than {MAX_SCHEMA_DEPTH} levels")
            continue
        problems.extend(_check_node(node, where, depth, pending))
    return problems


def _check_node(node: Any, where: str, depth: int, pending: list[tuple[Any, str, int]]) -> list[str]:
    if not isinstance(node, dict):
        return [f"{where}: a schema must be a mapping"]
    kind = node.get("type")
    if not isinstance(kind, str) or kind not in _KEYWORDS:
        return [f"{where}: 'type' must be one of {sorted(_KEYWORDS)}, got {kind!r}"]
    problems: list[str] = []
    unsupported = sorted(set(node) - _ANNOTATIONS - _KEYWORDS[kind])
    if unsupported:
        problems.append(f"{where}: unsupported keyword(s) for type {kind!r}: {unsupported}")
    for key in ("title", "description"):
        if key in node and (not isinstance(node[key], str) or len(node[key]) > MAX_ANNOTATION_CHARS):
            problems.append(f"{where}: '{key}' must be text of at most {MAX_ANNOTATION_CHARS} characters")

    if kind == "object":
        properties = node.get("properties", {})
        if not isinstance(properties, dict):
            return [*problems, f"{where}: 'properties' must be a mapping"]
        for name, child in properties.items():
            if not _PROPERTY_NAME.fullmatch(name):
                problems.append(
                    f"{where}: property name {name!r} must be 1-64 letters, digits, '_' or '-', not starting with a digit"
                )
            pending.append((child, f"{where}.properties.{name}", depth + 1))
        required = node.get("required", [])
        if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
            problems.append(f"{where}: 'required' must be a list of property names")
        elif len(set(required)) != len(required) or not set(required) <= set(properties):
            problems.append(f"{where}: 'required' must list declared properties once each")
        if node.get("additionalProperties") is not False:
            problems.append(f"{where}: objects must declare 'additionalProperties: false'")
    elif kind == "array":
        if "items" not in node:
            problems.append(f"{where}: arrays must declare 'items'")
        else:
            pending.append((node["items"], f"{where}.items", depth + 1))
    if "enum" in node and "enum" in _KEYWORDS[kind]:
        values = node["enum"]
        if (
            not isinstance(values, list)
            or not 1 <= len(values) <= MAX_ENUM_VALUES
            or not all(_TYPE_CHECKS[kind](value) for value in values)
            or len(set(values)) != len(values)
        ):
            problems.append(f"{where}: 'enum' must list 1-{MAX_ENUM_VALUES} distinct values of type {kind!r}")
    for low, high in (("minLength", "maxLength"), ("minItems", "maxItems")):
        bounds = [node[key] for key in (low, high) if key in node and key in _KEYWORDS[kind]]
        if any(not _is_integer(value) or value < 0 for value in bounds) or (len(bounds) == 2 and bounds[0] > bounds[1]):
            problems.append(f"{where}: '{low}'/'{high}' must be non-negative integers in ascending order")
    if kind in ("integer", "number"):
        check = _TYPE_CHECKS[kind]
        limits = {key: node[key] for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum") if key in node}
        if not all(check(value) for value in limits.values()):
            problems.append(f"{where}: numeric bounds must be finite values of type {kind!r}")
        else:
            lows = [limits[key] for key in ("minimum", "exclusiveMinimum") if key in limits]
            highs = [limits[key] for key in ("maximum", "exclusiveMaximum") if key in limits]
            if lows and highs and max(lows) > min(highs):
                problems.append(f"{where}: the numeric bounds exclude every value")
    return problems


def json_problem(value: Any) -> str | None:
    """Why ``value`` is not strict, moderately nested JSON data, or None."""

    pending: list[tuple[Any, int]] = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        if depth > MAX_VALUE_DEPTH:
            return f"nested more than {MAX_VALUE_DEPTH} levels"
        if isinstance(item, float) and not math.isfinite(item):
            return "contains a non-finite number"
        if isinstance(item, str) and not _encodable(item):
            return "contains text that is not valid Unicode"
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str) or not _encodable(key):
                    return "contains an invalid object key"
                pending.append((child, depth + 1))
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif item is not None and not isinstance(item, (str, int, float, bool)):
            return "contains a value that is not JSON"
    return None


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def argument_problem(schema: dict[str, Any], arguments: Any) -> str | None:
    """Why ``arguments`` do not satisfy an accepted schema, or None."""

    from jsonschema import Draft202012Validator

    error = next(Draft202012Validator(schema).iter_errors(arguments), None)
    if error is None:
        return None
    where = ".".join(str(part) for part in error.absolute_path)
    message = error.message if len(error.message) <= 300 else error.message[:299] + "…"
    return f"{where}: {message}" if where else message
