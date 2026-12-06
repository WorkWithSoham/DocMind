"""Splits page Documents into overlapping, token-sized chunks: the units that get embedded
and retrieved.

The contract is in :func:`chunk_pages`'s docstring and is pinned by tests/test_chunk.py.
"""

import bisect

from langchain_core.documents import Document

from ingestion_worker.tokens import load_tokenizer

# Joins pages into one text. Whitespace produces no tokens, so the separator never ends up
# inside a token; it only keeps the last word of one page from fusing with the first word
# of the next ("end" + "Start" must not become "endStart").
PAGE_SEPARATOR = "\n\n"


def chunk_pages(pages: list[Document], chunk_size: int, chunk_overlap: int) -> list[Document]:
    """Cuts a document's pages into fixed-size token windows that overlap.

    Why overlap exists: a fact that straddles a boundary would otherwise be split across
    two chunks, and neither half might match the question well enough to be retrieved.
    Repeating the last ``chunk_overlap`` tokens at the start of the next chunk gives every
    span of up to ``chunk_overlap`` tokens a chunk that contains it whole.

    Contract (tests/test_chunk.py checks each point):

    - Input: page Documents in page order, each with ``metadata["page"]`` (1-based; numbers
      may skip, e.g. 1, 3 when page 2 was blank). Output: chunk Documents.
    - The document is ONE token stream: pages are joined in order, so a chunk may span a
      page break. Count tokens with the bundled tokenizer, without special tokens.
    - Windows start at token 0 and advance by ``chunk_size - chunk_overlap`` tokens. Every
      window has exactly ``chunk_size`` tokens except possibly the last, which ends on the
      final token. Stop as soon as a window reaches the final token, so no chunk lies
      entirely inside the previous one.
    - Each chunk's ``page_content`` is a slice of the ORIGINAL text (case and punctuation
      preserved), from the start of its first token to the end of its last token.
    - Each chunk's metadata:
        - ``chunk_index``: 0, 1, 2, ... (the ``unique(document_id, chunk_index)`` key)
        - ``token_start``: index of its first token in the document's token stream
        - ``token_count``: number of tokens in the window
        - ``page_from`` / ``page_to``: ``metadata["page"]`` of the pages holding its first
          and last tokens (these become the citation)
    - No pages, or no tokens at all: return ``[]``.
    - Raise ``ValueError`` unless ``chunk_size > 0`` and ``0 <= chunk_overlap < chunk_size``
      (with overlap >= size the window would never advance).

    How it works: join the pages into one string, remembering where each page starts;
    tokenize it once, keeping each token's character span (``offsets``); slide a window over
    the token list; map each window back to characters to cut its text (so the original
    casing survives, though the tokenizer lowercases), and back to pages for the citation.

    Args:
        pages: page Documents from parse.py.
        chunk_size: maximum tokens per chunk (Week 2 experiments: 200 / 500 / 1000).
        chunk_overlap: tokens shared by consecutive chunks.

    Returns:
        Chunk Documents in order, with the metadata above.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    if not 0 <= chunk_overlap < chunk_size:
        # overlap == size would make the step zero: the window would never move.
        raise ValueError(f"chunk_overlap must be in [0, {chunk_size}), got {chunk_overlap}")
    if not pages:
        return []

    text, page_starts = _join_pages(pages)
    encoding = load_tokenizer().encode(text, add_special_tokens=False)
    offsets = encoding.offsets  # offsets[i] = (start_char, end_char) of token i in `text`
    total = len(offsets)
    if total == 0:
        return []

    def page_of(token: int) -> int:
        # The page holding a token is the last page that starts at or before its first char.
        index = bisect.bisect_right(page_starts, offsets[token][0]) - 1
        return pages[index].metadata["page"]

    chunks: list[Document] = []
    step = chunk_size - chunk_overlap
    start = 0
    while True:
        end = min(start + chunk_size, total)  # window is tokens [start, end)
        chunks.append(
            Document(
                page_content=text[offsets[start][0] : offsets[end - 1][1]],
                metadata={
                    "chunk_index": len(chunks),
                    "token_start": start,
                    "token_count": end - start,
                    "page_from": page_of(start),
                    "page_to": page_of(end - 1),
                },
            )
        )
        if end == total:  # this window reached the last token: anything more is a repeat
            return chunks
        start += step


def _join_pages(pages: list[Document]) -> tuple[str, list[int]]:
    """Concatenates page texts and returns the character offset where each page begins.

    The offsets are ascending, which is what lets :func:`bisect.bisect_right` find a
    token's page in O(log pages) instead of scanning every page for every token.
    """
    starts: list[int] = []
    position = 0
    for page in pages:
        starts.append(position)
        position += len(page.page_content) + len(PAGE_SEPARATOR)
    return PAGE_SEPARATOR.join(p.page_content for p in pages), starts
