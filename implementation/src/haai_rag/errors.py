"""Error types for the HAAI RAG backend.

All errors derive from HaaiRagError so callers (CLI, future MCP wrapper) can
map them to stable exit codes or transport-level error responses.
"""

from __future__ import annotations


class HaaiRagError(Exception):
    """Base class for all HAAI RAG backend errors."""


class ConfigError(HaaiRagError):
    """Invalid, unsupported or unreadable bundle configuration."""


class DocumentLoadError(HaaiRagError):
    """A supported document could not be read or parsed."""


class IngestError(HaaiRagError):
    """An ingestion or maintenance operation failed."""


class ManifestError(HaaiRagError):
    """The indexing manifest is missing, unreadable or invalid."""


class StoreError(HaaiRagError):
    """A vector-store operation failed (I/O, backend error)."""


class StateError(HaaiRagError):
    """The bundle's persisted knowledge state is missing, invalid or
    incompatible with the requested operation."""


class MaintenanceLockError(HaaiRagError):
    """Another maintenance operation holds the instance's maintenance lock."""


class RetrievalError(HaaiRagError):
    """A retrieval operation failed (missing state, backend failure)."""


class InvalidQueryError(RetrievalError):
    """The submitted search query is empty or invalid."""
