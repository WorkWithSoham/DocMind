"""Worker configuration, read from environment variables (the project rule: no config in code)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings in one validated object, so a missing or malformed variable fails at
    startup with a clear message instead of deep inside the first message handled.

    Field names map to upper-case env vars: ``rabbitmq_user`` reads ``RABBITMQ_USER``.
    """

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_user: str
    rabbitmq_password: SecretStr  # SecretStr: never printed in logs or reprs

    # Postgres (schema owned by the Flyway migrations in db/migrations).
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr

    # Topology. The exchange is shared with api-service; the queue belongs to this worker.
    events_exchange: str = "docmind.events"
    document_uploaded_routing_key: str = "document.uploaded"
    ingestion_queue: str = "ingestion.document-uploaded"

    # Shared volume with api-service (local S3 stand-in). Only files directly inside it are read.
    file_storage_path: Path = Path("/data/files")

    # Model provider. "lmstudio": the OpenAI-compatible server on the Mac. "fake": deterministic
    # vectors with no server, for running the pipeline in tests/CI without LM Studio.
    llm_provider: Literal["lmstudio", "fake"] = "lmstudio"
    llm_base_url: str = "http://host.docker.internal:1234/v1"
    embed_model: str = "text-embedding-nomic-embed-text-v1.5"
    # Must equal the chunks.embedding column's vector(768); checked on every batch.
    embed_dim: int = 768
    # Chunks per embeddings request: bounds request size, and gives progress logs on big files.
    embed_batch_size: int = 32

    # Chunking, in embedding-model tokens. Week 2 experiments vary these (200 / 500 / 1000).
    chunk_size: int = 500
    chunk_overlap: int = 50

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Builds settings once per process. A function, not a module-level global, so tests can
    construct ``Settings(...)`` directly and nothing reads the environment at import time."""
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment
