"""HAAI Skills Library (PoC 1).

Reusable, cluster-agnostic infrastructure for filesystem-based skill
packages: per-instance configuration, deterministic discovery and validation,
an administrative catalogue and publication registry, per-skill immutable
published snapshots with a manual maintenance CLI, and a read-only MCP
interface. See SKILLS-DESIGN.md for the approved architecture this package
implements. The package is independently operable: it never imports the
HAAI RAG backend, a vector store, an embedding model or an LLM.
"""

from __future__ import annotations

try:  # pragma: no cover - packaging metadata may be absent in exotic setups
    from importlib.metadata import PackageNotFoundError, version as _dist_version

    try:
        __version__ = _dist_version("haai-skills")
    except PackageNotFoundError:
        __version__ = _dist_version("haai-rag")
except Exception:  # pragma: no cover
    __version__ = "0.1.0"

__all__ = ["__version__"]
