"""The correlation id reaches the response and the code handling the request (and so its logs)."""

from docmind_common.log_config import correlation_id
from fastapi.testclient import TestClient

from rag_service.api import get_chat_model, get_retriever_factory
from rag_service.main import create_app
from tests.test_api import FixedRetriever, RecordingChat


def _client(settings, seen: list) -> TestClient:
    app = create_app(settings)

    def factory(k, document_ids):
        seen.append(correlation_id.get())  # runs inside the (sync) endpoint's thread
        return FixedRetriever(docs=[])

    app.dependency_overrides[get_retriever_factory] = lambda: factory
    app.dependency_overrides[get_chat_model] = lambda: RecordingChat(responses=["x"], prompts=[])
    return TestClient(app)


def test_forwarded_id_is_used_and_echoed(settings):
    seen: list = []

    response = _client(settings, seen).post(
        "/api/v1/ask", json={"question": "q"}, headers={"X-Correlation-Id": "req-42"}
    )

    assert response.headers["x-correlation-id"] == "req-42"
    assert seen == ["req-42"]


def test_missing_or_unsafe_id_is_replaced_with_a_fresh_one(settings):
    seen: list = []
    client = _client(settings, seen)

    first = client.post("/api/v1/ask", json={"question": "q"})
    second = client.post(
        "/api/v1/ask", json={"question": "q"}, headers={"X-Correlation-Id": "bad id\twith tab"}
    )

    ids = [first.headers["x-correlation-id"], second.headers["x-correlation-id"]]
    assert len(set(ids)) == 2 and all(len(i) == 36 for i in ids)
    assert seen == ids


def test_errors_carry_the_id_header_too(settings):
    response = _client(settings, []).post("/api/v1/ask", json={})

    assert response.status_code == 422
    assert "x-correlation-id" in response.headers
