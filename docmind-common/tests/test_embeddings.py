from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_openai import OpenAIEmbeddings

from docmind_common import ModelSettings, as_document, as_query, get_embeddings


def test_prefixes_differ_for_documents_and_queries():
    assert as_document("x") == "search_document: x"
    assert as_query("x") == "search_query: x"


def test_lm_studio_client_sends_plain_strings():
    client = get_embeddings(ModelSettings(llm_base_url="http://lm:1234/v1"))

    assert isinstance(client, OpenAIEmbeddings)
    assert client.check_embedding_ctx_length is False
    assert client.openai_api_base == "http://lm:1234/v1"


def test_fake_provider_is_deterministic_with_configured_dimension():
    client = get_embeddings(ModelSettings(llm_provider="fake", embed_dim=16))

    assert isinstance(client, DeterministicFakeEmbedding)
    assert client.embed_query("same") == client.embed_query("same")
    assert len(client.embed_query("x")) == 16


def test_settings_read_shared_env_vars(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("EMBED_MODEL", "some-model")

    settings = ModelSettings()

    assert settings.llm_provider == "fake"
    assert settings.embed_model == "some-model"
