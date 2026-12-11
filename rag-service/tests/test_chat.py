from langchain_core.language_models import FakeListChatModel
from langchain_openai import ChatOpenAI

from rag_service.chat import get_chat_model


def test_lm_studio_model_gets_temperature_and_seed(settings):
    model = get_chat_model(
        settings.model_copy(
            update={"llm_provider": "lmstudio", "llm_temperature": 0.0, "llm_seed": 7}
        )
    )

    assert isinstance(model, ChatOpenAI)
    assert model.temperature == 0.0
    assert model.seed == 7


def test_fake_provider_needs_no_server(settings):
    assert isinstance(get_chat_model(settings), FakeListChatModel)
