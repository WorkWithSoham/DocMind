"""Chunk text to vectors through LangChain's ``Embeddings`` interface.

The provider factory and the task prefixes live in docmind-common, shared with
rag-service: chunks and questions must be embedded by the same model with matching
prefixes. This module adds only what ingestion needs: batching and a dimension check.
"""

import logging
from collections.abc import Sequence

from docmind_common import DOCUMENT_PREFIX, as_document, get_embeddings
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

log = logging.getLogger(__name__)

__all__ = ["DOCUMENT_PREFIX", "embed_chunks", "get_embeddings"]


def embed_chunks(
    chunks: Sequence[Document], embeddings: Embeddings, *, batch_size: int, expected_dim: int
) -> list[list[float]]:
    """Embeds chunks in batches, returning one vector per chunk in the same order.

    Raises:
        ValueError: the model returned vectors of the wrong size. That is a configuration
            error (wrong EMBED_MODEL for the vector(768) column), so fail loudly here rather
            than as an obscure database error at insert time.
    """
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        result = embeddings.embed_documents([as_document(c.page_content) for c in batch])
        if len(result) != len(batch):
            raise ValueError(f"Embedding server returned {len(result)} vectors for {len(batch)}")
        for vector in result:
            if len(vector) != expected_dim:
                raise ValueError(
                    f"Embedding has {len(vector)} dimensions, expected {expected_dim}: "
                    "check EMBED_MODEL matches the chunks.embedding column"
                )
        vectors.extend(result)
        log.info("Embedded batch", extra={"done": len(vectors), "total": len(chunks)})
    return vectors
