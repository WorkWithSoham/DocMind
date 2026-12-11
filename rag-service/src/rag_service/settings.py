"""rag-service configuration, from environment variables."""

from functools import lru_cache
from typing import Literal

from docmind_common import ModelSettings
from pydantic import SecretStr


class Settings(ModelSettings):
    """Model settings (``LLM_PROVIDER``, ``LLM_MODEL``, ``EMBED_MODEL``, ...) are inherited
    from docmind-common, so questions are embedded exactly as the worker embeds chunks."""

    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr

    # Chunks retrieved per question when the request doesn't say. Week 2 experiments tune it.
    retrieval_top_k: int = 5
    # vector = embeddings only; hybrid = embeddings + full-text, fused with RRF.
    retrieval_mode: Literal["vector", "hybrid"] = "vector"
    # Hybrid: how deep each list goes before fusion, and how keyword terms combine.
    retrieval_candidates: int = 20
    keyword_match: Literal["any", "all"] = "any"
    # Optional cross-encoder reranking of the top `rerank_candidates` (cut-list item: off
    # unless the eval shows it pays for its latency).
    reranker: Literal["none", "cross-encoder"] = "none"
    rerank_candidates: int = 20
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    # Where model files live; the image bakes them in here, so nothing downloads at runtime.
    reranker_cache_dir: str | None = None
    # Low temperature: a grounded Q&A answer should be stable, not creative.
    llm_temperature: float = 0.1
    # Optional sampling seed. With temperature 0 it makes runs repeatable (as far as the
    # server honours it), which the eval needs to compare configurations fairly.
    llm_seed: int | None = None

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Read once per process; tests construct ``Settings(...)`` directly instead."""
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment
