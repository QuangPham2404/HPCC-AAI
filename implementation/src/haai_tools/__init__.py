"""HAAI Software Tools Library (PoC 1).

Reusable, cluster-agnostic infrastructure for filesystem-based executable tool
packages (TOOLS-DESIGN.md): per-instance configuration, non-executing
validation, verified publication, governed local execution and native MCP
exposure. The package is independently operable: it never imports the HAAI RAG
or Skills packages, a database, a model or a harness.
"""

from __future__ import annotations

try:  # pragma: no cover - packaging metadata may be absent in exotic setups
    from importlib.metadata import version as _dist_version

    # All HAAI foundation packages ship in one shared distribution.
    __version__ = _dist_version("haai-rag")
except Exception:  # pragma: no cover
    __version__ = "0.1.0"

__all__ = ["__version__"]
