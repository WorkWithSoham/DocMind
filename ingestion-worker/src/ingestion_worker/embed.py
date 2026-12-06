"""Chunk text to vectors through LangChain's ``Embeddings`` interface.

The rest of the worker depends only on ``Embeddings``; :func:`get_embeddings` is the one
place that knows which provider is behind it (the embeddings half of the project's
"LlmClient abstraction"). A Bedrock provider would be one more branch here.
"""

import logging
from collections.abc import Sequence

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings
from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from ingestion_worker.settings import Settings

log = logging.getLogger(__name__)

# nomic-embed-text is trained with task prefixes: documents and queries are embedded with
# different prefixes so a short question lands near the passage that answers it. rag-service
# must use "search_query: " for questions. (Week 2 measures the effect of dropping them.)
DOCUMENT_PREFIX = "search_document: "


def get_embeddings(settings: Settings) -> Embeddings:
    """Builds the configured embeddings client.

    For LM Studio, ``check_embedding_ctx_length=False`` matters: by default LangChain
    pre-tokenizes input with OpenAI's tiktoken and sends token ids, which non-OpenAI servers
    such as LM Studio don't accept. Disabled, it sends plain strings.
    """
    match settings.llm_provider:
        case "lmstudio":
            return OpenAIEmbeddings(
                base_url=settings.llm_base_url,
                model=settings.embed_model,
                api_key=SecretStr("lm-studio"),  # LM Studio ignores it, the client requires one
                check_embedding_ctx_length=False,
            )
        case "fake":
            return DeterministicFakeEmbedding(size=settings.embed_dim)
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")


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
        result = embeddings.embed_documents([DOCUMENT_PREFIX + c.page_content for c in batch])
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
