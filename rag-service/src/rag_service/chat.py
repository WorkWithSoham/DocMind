"""The chat-model half of the ``LlmClient`` abstraction.

Application code depends only on LangChain's ``BaseChatModel``; this factory is the one
place that knows the provider. A Bedrock adapter (``ChatBedrockConverse``) is one more
branch here, with no change to the chain or the API.
"""

import openai
from langchain_core.language_models import BaseChatModel, FakeListChatModel
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from rag_service.settings import Settings

FAKE_ANSWER = "This is a canned answer from the fake provider [1]."

# Errors meaning "the model server is unreachable or failing", which the API reports as 503.
# Kept here with the provider knowledge (LM Studio speaks the OpenAI protocol, and the
# embeddings client uses the same library); a Bedrock adapter would add botocore's errors.
MODEL_UNAVAILABLE_ERRORS: tuple[type[Exception], ...] = (
    openai.APIConnectionError,  # includes timeouts
    openai.APIStatusError,  # 4xx/5xx from the server, e.g. no model loaded
)


def get_chat_model(settings: Settings) -> BaseChatModel:
    """Builds the configured chat model.

    ``max_retries=1`` and a timeout keep a stuck or stopped LM Studio from hanging a request
    for minutes: the API turns the failure into a 503 instead.
    """
    match settings.llm_provider:
        case "lmstudio":
            return ChatOpenAI(
                base_url=settings.llm_base_url,
                model=settings.llm_model,
                api_key=SecretStr("lm-studio"),  # LM Studio ignores it, the client requires one
                temperature=settings.llm_temperature,
                seed=settings.llm_seed,
                timeout=120,
                max_retries=1,
            )
        case "fake":
            return FakeListChatModel(responses=[FAKE_ANSWER])
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")
