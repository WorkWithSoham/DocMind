"""The real app (lifespan, pool, PgRetriever) over real Postgres; only the models are fakes."""

from fastapi.testclient import TestClient

from rag_service.chat import FAKE_ANSWER
from rag_service.main import create_app


def test_ask_retrieves_from_postgres_and_cites_real_chunks(db_settings, pool, seed):
    doc_id = seed(["Overlap repeats tokens.", "Unrelated."], near={0: "why overlap?"})

    with TestClient(create_app(db_settings)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        body = client.post("/api/v1/ask", json={"question": "why overlap?", "top_k": 2}).json()

    assert body["answer"] == FAKE_ANSWER
    first = body["citations"][0]
    assert first["document_id"] == str(doc_id)
    assert first["snippet"] == "Overlap repeats tokens."
    assert first["cited"] is True  # the fake answer cites [1]
