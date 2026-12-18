"""Semantic retrieval over one instance's persistent knowledge state.

RAG-04 (RAG-DESIGN.md §6): the retrieval pipeline embeds the query with the
same default MiniLM embedding space used during ingestion, searches the
instance's ChromaDB collection, and returns the original stored chunks with
structured metadata. It is read-only by construction: search never mutates
the index, never ingests, never rebuilds and never initializes missing
state.

Result and error contract (stable for the future ``retrieve_docs(query)``
MCP wrapper):

- ``Retriever(bundle_dir)`` binds one instance from administrator
  configuration (constructor = admin context).
- ``Retriever.search(query)`` takes the query only; Top-K, threshold,
  strategy, backend and instance selection come exclusively from the
  instance's configuration — there are no query-side overrides.
- Success: :class:`SearchResponse` (``query`` plus ``results``; each result
  has ``text``, ``source``, ``chunk_id``, ``distance``, ``page``).
- Errors: :class:`InvalidQueryError` (empty/invalid query),
  :class:`StateError` (missing state or embedding-incompatible state),
  :class:`RetrievalError`/ :class:`StoreError` (backend failures).
  All derive from ``HaaiRagError``.

Distance semantics: ChromaDB's default ``l2`` space — the squared L2
distance between query and chunk embedding. Smaller means more similar. It
is not a calibrated relevance probability. The optional
``retrieval.distance_threshold`` (disabled by default, ``null``) keeps only
chunks whose distance is less than or equal to the threshold.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import load_config
from .errors import InvalidQueryError, ManifestError, StateError
from .manifest import compatibility_relevant, indexing_signature, load_manifest
from .store import VectorStore, get_embedding_function


@dataclass(frozen=True)
class RetrievalResult:
    """One retrieved chunk, exactly as stored, with traceability metadata."""

    text: str
    source: str
    chunk_id: str
    distance: float
    page: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "source": self.source,
            "chunk_id": self.chunk_id,
            "distance": self.distance,
            "page": self.page,
        }


@dataclass(frozen=True)
class SearchResponse:
    """Structured result of one search."""

    query: str
    results: list[RetrievalResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "results": [result.to_dict() for result in self.results],
        }


class Retriever:
    """Read-only semantic retrieval bound to one knowledge instance."""

    def __init__(self, bundle_dir: str | Any):
        self._config = load_config(bundle_dir)

    @property
    def config(self):
        return self._config

    def search(self, query: str) -> SearchResponse:
        if not isinstance(query, str) or not query.strip():
            raise InvalidQueryError(
                "query must be a non-empty, non-whitespace string"
            )
        config = self._config
        try:
            manifest = load_manifest(config.manifest_path)
        except ManifestError as exc:
            raise StateError(str(exc)) from exc

        current = compatibility_relevant(indexing_signature(config))
        persisted = compatibility_relevant(manifest.get("indexing", {}))
        if persisted.get("embedding") != current.get("embedding"):
            raise StateError(
                "embedding model of the persisted index "
                f"({persisted.get('embedding')}) does not match the configured "
                f"model ({current.get('embedding')}); run 'haai-rag rebuild'"
            )

        store = VectorStore(config.storage_directory)
        total = store.count()
        if total == 0:
            return SearchResponse(query=query, results=[])

        n_results = min(config.top_k, total)
        raw = store.query(
            [query], n_results, embedding_function=get_embedding_function()
        )
        results: list[RetrievalResult] = []
        ids = raw["ids"][0]
        documents = raw["documents"][0]
        metadatas = raw["metadatas"][0]
        distances = raw["distances"][0]
        for chunk_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances
        ):
            distance = float(distance)
            if (
                config.distance_threshold is not None
                and distance > config.distance_threshold
            ):
                continue
            results.append(
                RetrievalResult(
                    text=text,
                    source=metadata.get("source", ""),
                    chunk_id=chunk_id,
                    distance=distance,
                    page=metadata.get("page"),
                )
            )
        return SearchResponse(query=query, results=results)


def search(bundle_dir: str, query: str) -> SearchResponse:
    """Convenience wrapper: bind an instance and run one search."""

    return Retriever(bundle_dir).search(query)
