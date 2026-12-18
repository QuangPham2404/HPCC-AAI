"""HAAI RAG PoC 1 backend.

Reusable, cluster-agnostic knowledge infrastructure: bundle configuration,
document loading, chunking, embedding, persistent ChromaDB storage, manual
maintenance and semantic retrieval. See RAG-DESIGN.md for the approved
architecture this package implements.
"""

from __future__ import annotations

try:  # pragma: no cover - packaging metadata may be absent in exotic setups
    from importlib.metadata import version as _dist_version

    __version__ = _dist_version("haai-rag")
except Exception:  # pragma: no cover
    __version__ = "0.1.0"

__all__ = ["__version__"]
