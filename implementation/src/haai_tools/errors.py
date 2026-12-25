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


class StateError(HaaiToolsError):
    """Generated state is missing, invalid, unsafe or inconsistent."""


class LockError(HaaiToolsError):
    """A coordination lock was not available within its bounded wait."""


class PublicationError(HaaiToolsError):
    """A publication or withdrawal was refused or failed safely."""


class DrainError(PublicationError):
    """Withdrawal closed admission but executions are not proven finished."""


class UnavailableError(HaaiToolsError):
    """The requested tool is unknown, withdrawn or not safely executable."""


class ToolError(HaaiToolsError):
    """One call was refused or failed. ``code`` is stable; the message and the
    optional details are bounded and safe to return to a remote caller."""

    def __init__(self, code: str, message: str, **details: object) -> None:
        super().__init__(message)
        self.code = code
        self.details = details
