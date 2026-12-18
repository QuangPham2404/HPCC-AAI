# SPDX-License-Identifier: MIT
#
# Chunking for the HAAI RAG backend. The chunking approach and its default
# parameters (recursive character splitting, 1000 characters, 200 overlap)
# follow the AMD HPC Assistant ingestion baseline
# (https://github.com/silogen/hpc-assistant, setup/build_db.py,
# Copyright Advanced Micro Devices, Inc., MIT License), adapted for the
# HAAI per-instance configuration.

"""Text chunking using the approved recursive character splitting baseline."""

from __future__ import annotations

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from .config import CHUNKING_STRATEGIES
from .errors import ConfigError


def make_splitter(strategy: str, chunk_size: int, chunk_overlap: int) -> RecursiveCharacterTextSplitter:
    if strategy not in CHUNKING_STRATEGIES:
        raise ConfigError(
            f"unsupported chunking strategy {strategy!r}; "
            f"supported: {list(CHUNKING_STRATEGIES)}"
        )
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


def split_documents(
    documents: list[Document], strategy: str, chunk_size: int, chunk_overlap: int
) -> list[Document]:
    return make_splitter(strategy, chunk_size, chunk_overlap).split_documents(documents)
