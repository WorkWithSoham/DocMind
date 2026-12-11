"""Worker configuration, read from environment variables (the project rule: no config in code)."""

from functools import lru_cache
from pathlib import Path

from docmind_common import ModelSettings
from pydantic import SecretStr


class Settings(ModelSettings):
    """All settings in one validated object, so a missing or malformed variable fails at
    startup with a clear message instead of deep inside the first message handled.

    Field names map to upper-case env vars: ``rabbitmq_user`` reads ``RABBITMQ_USER``.
    Model settings (``LLM_PROVIDER``, ``EMBED_MODEL``, ``EMBED_DIM``, ...) are inherited
    from docmind-common, so rag-service reads them identically.
    """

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
    # Backoff before each retry, in seconds: 3 retries -> at most 4 attempts. A transient
    # failure (LM Studio restarting, a DB blip) usually clears within seconds to minutes.
    # Env: RETRY_DELAYS_S='[5, 30, 120]'.
    retry_delays_s: list[int] = [5, 30, 120]

    # Shared volume with api-service (local S3 stand-in). Only files directly inside it are read.
    file_storage_path: Path = Path("/data/files")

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
