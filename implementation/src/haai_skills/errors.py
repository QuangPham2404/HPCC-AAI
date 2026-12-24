"""Error types for the HAAI Skills Library.

All errors derive from HaaiSkillsError so the CLI, the read-only core API and
the MCP wrapper can map them to stable exit codes or sanitized tool errors.
"""

from __future__ import annotations


class HaaiSkillsError(Exception):
    """Base class for all HAAI Skills Library errors."""


class ConfigError(HaaiSkillsError):
    """Invalid, unsupported or unreadable instance configuration."""


class LibraryError(HaaiSkillsError):
    """The library layout is unusable (missing/invalid skills directory)."""


class ValidationError(HaaiSkillsError):
    """A package failed deterministic validation."""


class StateError(HaaiSkillsError):
    """The registry or a published snapshot is missing, unreadable, invalid
    or inconsistent with the requested operation."""


class LockError(HaaiSkillsError):
    """The instance maintenance lock could not be acquired within the
    bounded wait (another mutating operation or reader holds it)."""


class PublicationError(HaaiSkillsError):
    """A publication or unpublication operation failed safely."""


class RetrievalError(HaaiSkillsError):
    """A read-only retrieval operation failed (unknown skill, unsafe path,
    stale revision, oversized or unsupported resource)."""


class InvalidRequestError(RetrievalError):
    """The submitted discovery or retrieval request is malformed."""
