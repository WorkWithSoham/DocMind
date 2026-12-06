"""What the DocMind Python services must agree on: model config, embeddings, prefixes."""

from docmind_common.embeddings import (
    DOCUMENT_PREFIX,
    QUERY_PREFIX,
    as_document,
    as_query,
    get_embeddings,
)
from docmind_common.settings import ModelSettings

__all__ = [
    "DOCUMENT_PREFIX",
    "QUERY_PREFIX",
    "ModelSettings",
    "as_document",
    "as_query",
    "get_embeddings",
]
