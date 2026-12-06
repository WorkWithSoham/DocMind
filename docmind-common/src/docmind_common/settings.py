"""Model configuration shared by every service that embeds text or calls an LLM."""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelSettings(BaseSettings):
    """Model provider settings, from env vars (``LLM_PROVIDER``, ``EMBED_MODEL``, ...).

    Services subclass this and add their own fields, so both services read the same
    variables with the same defaults and validation, and can't drift apart.
    """

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    # "lmstudio": the OpenAI-compatible server on the Mac. "fake": deterministic vectors with
    # no server, for tests and CI without LM Studio. (Bedrock would be a third value.)
    llm_provider: Literal["lmstudio", "fake"] = "lmstudio"
    llm_base_url: str = "http://host.docker.internal:1234/v1"
    llm_model: str = "qwen2.5-7b-instruct"
    embed_model: str = "text-embedding-nomic-embed-text-v1.5"
    # Must equal the chunks.embedding column's vector(768).
    embed_dim: int = 768
