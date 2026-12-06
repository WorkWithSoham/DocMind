import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ingestion_worker.embed import DOCUMENT_PREFIX, embed_chunks


class RecordingEmbeddings(Embeddings):
    """Fake that records each embed_documents call, to check prefixes and batching."""

    def __init__(self, dim: int = 8) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[float(len(t))] * self.dim for t in texts]

    def embed_query(self, text: str) -> list[float]:
        raise AssertionError("documents must not be embedded as queries")


def chunks(n: int) -> list[Document]:
    return [Document(page_content=f"chunk {i}") for i in range(n)]


def test_adds_document_prefix_and_keeps_order():
    fake = RecordingEmbeddings()

    vectors = embed_chunks(chunks(3), fake, batch_size=10, expected_dim=8)

    assert fake.calls == [[DOCUMENT_PREFIX + f"chunk {i}" for i in range(3)]]
    assert len(vectors) == 3


def test_sends_batches_of_at_most_batch_size():
    fake = RecordingEmbeddings()

    vectors = embed_chunks(chunks(7), fake, batch_size=3, expected_dim=8)

    assert [len(c) for c in fake.calls] == [3, 3, 1]
    assert len(vectors) == 7


def test_wrong_dimension_fails_loudly():
    with pytest.raises(ValueError, match="dimensions"):
        embed_chunks(chunks(1), RecordingEmbeddings(dim=4), batch_size=10, expected_dim=768)


def test_no_chunks_makes_no_calls():
    fake = RecordingEmbeddings()

    assert embed_chunks([], fake, batch_size=10, expected_dim=8) == []
    assert fake.calls == []
