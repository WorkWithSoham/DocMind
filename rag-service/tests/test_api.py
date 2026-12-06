"""HTTP contract of /api/v1/ask with fake retriever and chat models (no DB, no LM Studio).

TestClient is used without ``with``, so the lifespan (which opens the DB pool) never runs.
"""

import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.language_models import FakeListChatModel
from langchain_core.retrievers import BaseRetriever

from rag_service.api import NO_CONTEXT_ANSWER, get_chat_model, get_retriever_factory
from rag_service.main import create_app
from tests.conftest import make_doc


class FixedRetriever(BaseRetriever):
    docs: list[Document]

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        return self.docs


class RecordingChat(FakeListChatModel):
    prompts: list = []

    def _call(self, messages, stop=None, run_manager=None, **kwargs):
        self.prompts.append(messages)
        return super()._call(messages, stop, run_manager, **kwargs)


@pytest.fixture
def make_client(settings):
    def _make(docs: list[Document], answer: str = "Overlap helps recall [2].", chat=None):
        app = create_app(settings)
        calls: list[tuple] = []

        def factory(k, document_ids):
            calls.append((k, document_ids))
            return FixedRetriever(docs=docs)

        chat_model = chat or RecordingChat(responses=[answer], prompts=[])
        app.dependency_overrides[get_retriever_factory] = lambda: factory
        app.dependency_overrides[get_chat_model] = lambda: chat_model
        return TestClient(app), calls, chat_model

    return _make


def test_answer_comes_with_numbered_citations_from_retrieval(make_client):
    docs = [make_doc(1), make_doc(2, page_from=2, page_to=3)]
    client, _, _ = make_client(docs)

    response = client.post("/api/v1/ask", json={"question": "Why overlap?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Overlap helps recall [2]."
    assert [c["number"] for c in body["citations"]] == [1, 2]
    assert [c["cited"] for c in body["citations"]] == [False, True]
    second = body["citations"][1]
    assert second["chunk_id"] == str(docs[1].metadata["chunk_id"])
    assert (second["page_from"], second["page_to"]) == (2, 3)
    assert second["snippet"] == "Passage 2 text."


def test_retrieved_passages_are_sent_to_the_model(make_client):
    client, _, chat = make_client([make_doc(1)])

    client.post("/api/v1/ask", json={"question": "What is in passage one?"})

    (messages,) = chat.prompts
    assert "[1] (concepts.pdf, page 1)\nPassage 1 text." in messages[1].content
    assert "What is in passage one?" in messages[1].content


def test_nothing_retrieved_means_no_llm_call(make_client):
    client, _, chat = make_client([])

    body = client.post("/api/v1/ask", json={"question": "Anything?"}).json()

    assert body == {"answer": NO_CONTEXT_ANSWER, "citations": []}
    assert chat.prompts == []


def test_top_k_and_document_scope_reach_the_retriever(make_client):
    client, calls, _ = make_client([make_doc(1)])
    doc_id = "035653a3-7eff-4c2c-b9c1-216fcd2f0419"

    client.post("/api/v1/ask", json={"question": "q", "top_k": 3, "document_ids": [doc_id]})

    ((k, ids),) = calls
    assert k == 3
    assert [str(i) for i in ids] == [doc_id]


@pytest.mark.parametrize(
    "payload",
    [{}, {"question": ""}, {"question": "q", "top_k": 0}, {"question": "q", "top_k": 21}],
)
def test_invalid_requests_get_the_shared_error_shape(make_client, payload):
    client, _, _ = make_client([make_doc(1)])

    response = client.post("/api/v1/ask", json=payload)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_unreachable_model_server_is_a_503(make_client):
    class DownChat(FakeListChatModel):
        def _call(self, *args, **kwargs):
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://lm"))

    client, _, _ = make_client([make_doc(1)], chat=DownChat(responses=["x"]))

    response = client.post("/api/v1/ask", json={"question": "q"})

    assert response.status_code == 503
    assert response.json()["code"] == "MODEL_UNAVAILABLE"


def test_openapi_documents_the_ask_endpoint(make_client):
    client, _, _ = make_client([])

    spec = client.get("/openapi.json").json()

    assert "/api/v1/ask" in spec["paths"]
