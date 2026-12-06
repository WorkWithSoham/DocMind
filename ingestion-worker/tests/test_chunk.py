"""The chunker's contract. These tests are the spec for chunk_pages; make them pass."""

import pytest
from langchain_core.documents import Document

from ingestion_worker.chunk import chunk_pages
from ingestion_worker.tokens import count_tokens

# One sentence = exactly 10 tokens with the bundled tokenizer (checked in the first test).
SENTENCE = "The quick brown fox jumps over the lazy dog. "


def page(text: str, number: int) -> Document:
    return Document(page_content=text, metadata={"page": number})


def long_page(sentences: int = 30) -> Document:
    return page(SENTENCE * sentences, 1)


def test_fixture_sentence_is_ten_tokens():
    # Guards the arithmetic below: if this fails, the other tests' numbers are wrong.
    assert count_tokens(SENTENCE) == 10


# --- Edge cases -------------------------------------------------------------------------


def test_no_pages_gives_no_chunks():
    assert chunk_pages([], chunk_size=100, chunk_overlap=10) == []


def test_short_document_is_a_single_chunk_with_original_text():
    text = "Hello World. DocMind Keeps Case."

    chunks = chunk_pages([page(text, 1)], chunk_size=100, chunk_overlap=10)

    assert len(chunks) == 1
    assert chunks[0].page_content == text  # case and punctuation preserved
    assert chunks[0].metadata == {
        "chunk_index": 0,
        "token_start": 0,
        "token_count": count_tokens(text),
        "page_from": 1,
        "page_to": 1,
    }


@pytest.mark.parametrize(
    ("size", "overlap"),
    [(0, 0), (-5, 0), (10, -1), (10, 10), (10, 11)],
)
def test_invalid_sizes_are_rejected(size, overlap):
    with pytest.raises(ValueError):
        chunk_pages([long_page()], chunk_size=size, chunk_overlap=overlap)


# --- Window arithmetic (300 tokens, size 50, overlap 10 -> step 40) ---------------------


@pytest.fixture
def windows() -> list[Document]:
    return chunk_pages([long_page(30)], chunk_size=50, chunk_overlap=10)


def test_windows_start_every_size_minus_overlap_tokens(windows):
    starts = [c.metadata["token_start"] for c in windows]

    # 300 tokens: [0,50) [40,90) ... [240,290) [280,300). Stops once a window hits 300.
    assert starts == [0, 40, 80, 120, 160, 200, 240, 280]


def test_every_window_is_full_except_the_last(windows):
    counts = [c.metadata["token_count"] for c in windows]

    assert counts[:-1] == [50] * (len(windows) - 1)
    assert counts[-1] == 20


def test_windows_cover_every_token_and_end_on_the_last(windows):
    last = windows[-1].metadata

    assert windows[0].metadata["token_start"] == 0
    assert last["token_start"] + last["token_count"] == count_tokens(SENTENCE * 30)


def test_no_window_lies_inside_the_previous_one():
    # 100 tokens, size 60, overlap 20 -> [0,60) [40,100). A third window [80,100) would
    # be entirely inside the second one and must not exist.
    chunks = chunk_pages([long_page(10)], chunk_size=60, chunk_overlap=20)

    assert [c.metadata["token_start"] for c in chunks] == [0, 40]


def test_chunk_index_counts_up_from_zero(windows):
    assert [c.metadata["chunk_index"] for c in windows] == list(range(len(windows)))


def test_overlapping_text_repeats_at_the_start_of_the_next_chunk():
    # Overlap of exactly one sentence (10 tokens) at sentence boundaries: easy to read.
    chunks = chunk_pages([long_page(5)], chunk_size=20, chunk_overlap=10)

    first_tail = chunks[0].page_content.split(". ")[-1]
    assert chunks[1].page_content.startswith(first_tail)
    assert all(c.page_content in SENTENCE * 5 for c in chunks)  # slices of the original


def test_zero_overlap_gives_back_to_back_chunks():
    chunks = chunk_pages([long_page(10)], chunk_size=25, chunk_overlap=0)

    assert [c.metadata["token_start"] for c in chunks] == [0, 25, 50, 75]


# --- Pages and citations -----------------------------------------------------------------


def test_chunk_spanning_a_page_break_cites_both_pages():
    # 30 tokens on page 1, 30 on page 3 (page 2 was blank). Size 40, no overlap:
    # chunk 0 = tokens 0-39 (pages 1 and 3), chunk 1 = tokens 40-59 (page 3 only).
    pages = [page("apple " * 30, 1), page("banana " * 30, 3)]

    chunks = chunk_pages(pages, chunk_size=40, chunk_overlap=0)

    assert [(c.metadata["page_from"], c.metadata["page_to"]) for c in chunks] == [(1, 3), (3, 3)]
    assert "apple" in chunks[0].page_content
    assert "banana" in chunks[0].page_content
    assert "apple" not in chunks[1].page_content


def test_pages_are_one_token_stream_not_chunked_separately():
    # Two 15-token pages with size 20: one stream of 30 tokens -> 2 chunks, not 2 per page.
    pages = [page("apple " * 15, 1), page("banana " * 15, 2)]

    chunks = chunk_pages(pages, chunk_size=20, chunk_overlap=0)

    assert [c.metadata["token_count"] for c in chunks] == [20, 10]


def test_page_numbers_come_from_metadata_not_position():
    pages = [page("apple " * 5, 7), page("banana " * 5, 9)]

    (only,) = chunk_pages(pages, chunk_size=100, chunk_overlap=0)

    assert (only.metadata["page_from"], only.metadata["page_to"]) == (7, 9)
