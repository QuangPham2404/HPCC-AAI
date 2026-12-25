"""Error types of the HAAI Software Tools Library.

All errors derive from HaaiToolsError, so the CLI and the MCP adapter can map
them to stable exit codes or sanitized tool errors.
"""

from __future__ import annotations


class HaaiToolsError(Exception):
    """Base class for all HAAI Software Tools Library errors."""


class ConfigError(HaaiToolsError):
    """Invalid, unsupported, unsafe or unreadable instance configuration."""


class InvalidRequestError(HaaiToolsError):
    """The caller supplied a malformed name or option."""


class LibraryError(HaaiToolsError):
    """The library layout is unusable (missing or unlistable source)."""
