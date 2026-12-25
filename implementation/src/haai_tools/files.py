"""Safe parsing and path primitives shared by the library core.

The path policy follows the reviewed Skills Library fix (SKILLS-04-FIX):
locations are checked component by component, and before anything resolves (and
thereby conceals) a symlink; the same check is repeated at every use.
"""

from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path
from typing import Any

import yaml

_CHUNK = 1024 * 1024


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader without duplicate keys, anchors or aliases (an alias can
    expand a small document into an unbounded structure)."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        event = self.peek_event()
        if isinstance(event, yaml.events.AliasEvent) or getattr(event, "anchor", None) is not None:
            raise yaml.composer.ComposerError(None, None, "anchors and aliases are not supported", event.start_mark)
        return super().compose_node(parent, index)


def _construct_mapping(loader: _StrictLoader, node: yaml.MappingNode, deep: bool = False) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str):
            raise yaml.constructor.ConstructorError(
                None, None, f"mapping key {key!r} is not text; quote it", key_node.start_mark
            )
        if key in mapping:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def parse_yaml_mapping(data: bytes) -> dict[str, Any]:
    """Parse one YAML mapping; raises ValueError with a readable reason. An
    empty document is an empty mapping."""

    try:
        value = yaml.load(data.decode("utf-8"), Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass
    except UnicodeDecodeError:
        raise ValueError("the file is not UTF-8 text") from None
    except (yaml.YAMLError, ValueError) as exc:
        raise ValueError(f"invalid YAML: {' '.join(str(exc).split())}") from None
    except RecursionError:
        raise ValueError("invalid YAML: nested too deeply") from None
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"expected a YAML mapping, got {type(value).__name__}")
    return value


def read_regular(path: Path, limit: int) -> tuple[bytes, os.stat_result]:
    """Read one regular file of at most ``limit`` bytes without following a
    final symlink or blocking on a special file. Raises OSError, or
    ValueError when the file is of the wrong type or too large."""

    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("not a regular file")
        chunks: list[bytes] = []
        size = 0
        while chunk := os.read(fd, min(_CHUNK, limit + 1 - size)):
            chunks.append(chunk)
            size += len(chunk)
            if size > limit:
                raise ValueError(f"larger than {limit} bytes")
        return b"".join(chunks), info
    finally:
        os.close(fd)


def path_problem(root: Path, path: Path, *, file: bool = False) -> str | None:
    """Check every existing component from ``root`` to ``path``: real
    directories only, with a regular file at the end if ``file``. Returns a
    description without host paths, or None. A missing tail is no problem."""

    parts = path.relative_to(root).parts
    current = root
    for index in range(len(parts) + 1):
        if index:
            current = current / parts[index - 1]
        label = current.relative_to(root).as_posix() if index else "the bundle directory"
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            return None
        except OSError as exc:
            return f"{label} cannot be inspected ({exc.strerror})"
        if stat.S_ISLNK(mode):
            return f"{label} is a symlink"
        if file and index == len(parts):
            if not stat.S_ISREG(mode):
                return f"{label} is not a regular file"
        elif not stat.S_ISDIR(mode):
            return f"{label} is not a directory"
    return None


def atomic_write(path: Path, data: bytes) -> None:
    """Replace ``path`` atomically with fully flushed content; readers see the
    complete old or the complete new file. The caller has checked the path."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{secrets.token_hex(8)}")
    try:
        with open(temporary, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
