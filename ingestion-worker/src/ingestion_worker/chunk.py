"""Splits page Documents into overlapping, token-sized chunks: the units that get embedded
and retrieved.

✍️ This module is yours to write (see docs/PLAN.md). The interface, the contract below and
tests/test_chunk.py are fixed; replace the ``NotImplementedError`` with your implementation
and run ``uv run pytest tests/test_chunk.py`` until it is green.
"""

from langchain_core.documents import Document

from ingestion_worker.tokens import load_tokenizer  # noqa: F401  (you will need it)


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

    Hints, in the order you will probably need them:

    1. ``load_tokenizer().encode(text, add_special_tokens=False)`` returns an Encoding with
       ``.ids`` and ``.offsets``. ``offsets[i]`` is the ``(start, end)`` character span of
       token i in ``text``, in the original casing, even though the tokenizer lowercases.
       So ``text[offsets[i][0]:offsets[j][1]]`` is the original text of tokens i..j. That is
       how you get case-preserving chunk text without ``decode()``, which would lowercase.
    2. Simplest way to build one stream: join the page texts with a separator such as
       ``"\\n\\n"`` (whitespace yields no tokens), remembering the character offset where each
       page starts. Encode the joined text once.
    3. Mapping a token to its page: the page whose start offset is the last one <= the
       token's start character. ``bisect.bisect_right`` on the list of page start offsets
       finds it in O(log pages).
    4. The window loop is a few lines: ``start = 0``, take ``[start, min(start + size,
       total))``, emit, stop if the end reached ``total``, else ``start += size - overlap``.
       Draw it on paper for total=10, size=6, overlap=2 first: you should get [0,6) and
       [4,10), and nothing else.

    Args:
        pages: page Documents from parse.py.
        chunk_size: maximum tokens per chunk (Week 2 experiments: 200 / 500 / 1000).
        chunk_overlap: tokens shared by consecutive chunks.

    Returns:
        Chunk Documents in order, with the metadata above.
    """
    raise NotImplementedError("chunk_pages is yours to write: see the docstring and tests")
