"""The embeddings factory and the task prefixes that documents and queries must share."""

from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings
from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from docmind_common.settings import ModelSettings

# nomic-embed-text is trained with task prefixes: passages and questions get different ones,
# so a short question lands near the passage that answers it. A question embedded without
# its prefix (or with the document prefix) still "works", just worse, with no error. That
# silent failure is why both prefixes live here, in the one package both services import.
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


def as_document(text: str) -> str:
    """Text of a chunk, prepared for embedding (ingestion side)."""
    return DOCUMENT_PREFIX + text


def as_query(text: str) -> str:
    """Text of a user question, prepared for embedding (retrieval side)."""
    return QUERY_PREFIX + text


def get_embeddings(settings: ModelSettings) -> Embeddings:
    """Builds the configured embeddings client. Callers depend only on LangChain's
    ``Embeddings`` interface; this is the one place that knows the provider.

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
