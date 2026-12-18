# SPDX-License-Identifier: MIT
#
# Persistent vector storage for the HAAI RAG backend. The persistent-client
# pattern and batched collection inserts follow the AMD HPC Assistant
# ingestion baseline (https://github.com/silogen/hpc-assistant,
# setup/build_db.py, Copyright Advanced Micro Devices, Inc., MIT License),
# adapted for the HAAI per-instance configuration and maintenance operations.

"""Persistent ChromaDB storage for one RAG instance.

ChromaDB's PersistentClient with its default MiniLM (all-MiniLM-L6-v2 ONNX)
embedding function is the approved baseline (RAG-DESIGN.md §5.1). The
embedding function is created only through ``get_embedding_function`` so that
read-only operations (status) can avoid instantiating it entirely —
constructing it is side-effect free, but keeping a single creation point makes
the no-download guarantee of read-only operations auditable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import chromadb
from chromadb.config import Settings

from .errors import StateError, StoreError

COLLECTION_NAME = "haai_rag"

_INCLUDE_ALL = ["documents", "metadatas", "embeddings"]
_INCLUDE_QUERY = ["documents", "metadatas", "distances"]


def _batch_ranges(total: int, batch_size: int) -> list[tuple[int, int]]:
    if batch_size < 1:
        raise StoreError(f"batch size must be >= 1, got {batch_size}")
    return [
        (start, min(start + batch_size, total))
        for start in range(0, total, batch_size)
    ]


def get_embedding_function() -> Any:
    """Return the single supported embedding function (Chroma default MiniLM).

    The default function downloads the ONNX model (~80 MB) into the user's
    chroma cache on first use; subsequent uses are offline. Only build, sync,
    rebuild and retrieval create it.
    """

    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    return DefaultEmbeddingFunction()


class VectorStore:
    """Thin wrapper around one instance's persistent ChromaDB directory."""

    def __init__(self, path: str | Path, *, create: bool = False):
        self.path = Path(path)
        if create:
            self.path.mkdir(parents=True, exist_ok=True)
        elif not self.path.is_dir():
            raise StateError(
                f"knowledge database not found at {self.path}; run "
                f"'haai-rag build' first"
            )
        try:
            self._client = chromadb.PersistentClient(
                path=str(self.path),
                settings=Settings(anonymized_telemetry=False),
            )
        except Exception as exc:
            raise StoreError(f"cannot open ChromaDB at {self.path}: {exc}") from exc

    def _collection(self, *, create: bool, embedding_function: Any = None):
        try:
            if create:
                return self._client.get_or_create_collection(
                    name=COLLECTION_NAME,
                    embedding_function=embedding_function,
                )
            return self._client.get_collection(
                name=COLLECTION_NAME,
                embedding_function=embedding_function,
            )
        except chromadb.errors.NotFoundError as exc:
            raise StateError(
                f"collection '{COLLECTION_NAME}' not found in {self.path}; "
                f"the database is missing or was never built"
            ) from exc
        except Exception as exc:
            if create:
                raise StoreError(f"cannot create collection in {self.path}: {exc}") from exc
            raise StateError(f"cannot open collection in {self.path}: {exc}") from exc

    def ensure_collection(self, embedding_function: Any = None):
        """Create the collection if missing; used by build for empty corpora."""

        return self._collection(create=True, embedding_function=embedding_function)

    def add_chunks(
        self,
        ids: Sequence[str],
        documents: Sequence[str],
        metadatas: Sequence[dict[str, Any]],
        batch_size: int,
        *,
        embedding_function: Any = None,
        embeddings: Sequence[Sequence[float]] | None = None,
    ) -> int:
        """Insert chunks in bounded batches.

        With ``embeddings`` None, documents are embedded with the
        collection's embedding function (normal ingestion). With explicit
        ``embeddings``, the given vectors are stored as-is — used only to
        restore previously captured chunks during a maintenance rollback.
        Returns the number of chunks added."""

        if not ids:
            return 0
        if embeddings is None:
            collection = self._collection(
                create=True, embedding_function=embedding_function
            )
            payload: list[dict[str, Any]] = [
                {
                    "ids": list(ids[start:end]),
                    "documents": list(documents[start:end]),
                    "metadatas": list(metadatas[start:end]),
                }
                for start, end in _batch_ranges(len(ids), batch_size)
            ]
        else:
            if len(embeddings) != len(ids):
                raise StoreError(
                    f"restore mismatch: {len(embeddings)} embeddings for "
                    f"{len(ids)} chunks"
                )
            collection = self._collection(create=False)
            payload = [
                {
                    "ids": list(ids[start:end]),
                    "documents": list(documents[start:end]),
                    "metadatas": list(metadatas[start:end]),
                    "embeddings": [list(e) for e in embeddings[start:end]],
                }
                for start, end in _batch_ranges(len(ids), batch_size)
            ]
        try:
            for batch in payload:
                collection.add(**batch)
        except Exception as exc:
            raise StoreError(
                f"failed to insert chunks into {self.path}: {exc}"
            ) from exc
        return len(ids)

    def delete_chunks(self, ids: Sequence[str]) -> int:
        if not ids:
            return 0
        collection = self._collection(create=False)
        try:
            collection.delete(ids=list(ids))
        except Exception as exc:
            raise StoreError(f"failed to delete chunks from {self.path}: {exc}") from exc
        return len(ids)

    def count(self) -> int:
        return int(self._collection(create=False).count())

    def fetch_all(self) -> dict[str, Any]:
        """Return all stored chunks (documents, metadatas, embeddings, ids)."""

        collection = self._collection(create=False)
        try:
            return collection.get(include=_INCLUDE_ALL)
        except Exception as exc:
            raise StoreError(f"failed to read chunks from {self.path}: {exc}") from exc

    def fetch_by_ids(self, ids: Sequence[str]) -> dict[str, Any]:
        if not ids:
            return {"ids": [], "documents": [], "metadatas": [], "embeddings": []}
        collection = self._collection(create=False)
        try:
            return collection.get(ids=list(ids), include=_INCLUDE_ALL)
        except Exception as exc:
            raise StoreError(f"failed to read chunks from {self.path}: {exc}") from exc

    def query(
        self,
        query_texts: Sequence[str],
        n_results: int,
        *,
        embedding_function: Any = None,
    ) -> dict[str, Any]:
        """Semantic similarity search returning documents, metadatas,
        distances and ids for each query text."""

        collection = self._collection(create=False, embedding_function=embedding_function)
        try:
            return collection.query(
                query_texts=list(query_texts),
                n_results=n_results,
                include=_INCLUDE_QUERY,
            )
        except Exception as exc:
            raise StoreError(f"query failed against {self.path}: {exc}") from exc
