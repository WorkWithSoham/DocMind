"""File bytes to page-level LangChain Documents: the input to the chunker."""

import logging
from pathlib import Path

from langchain_core.documents import Document
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from ingestion_worker.errors import PermanentIngestionError

log = logging.getLogger(__name__)


def parse(path: Path, content_type: str) -> list[Document]:
    """Dispatches on content type, so a new format is one new branch and one new function.

    Raises:
        PermanentIngestionError: unsupported type, unreadable file, or no extractable text.
    """
    if content_type == "application/pdf":
        return parse_pdf(path)
    raise PermanentIngestionError(f"No parser for content type {content_type!r}")


def parse_pdf(path: Path) -> list[Document]:
    """One Document per page that has text, with ``metadata["page"]`` as a 1-based page number.

    Pages are the unit here because citations point at pages: the chunker carries each
    page number onto every chunk cut from that page. Numbering starts at 1 to match what a
    reader sees in a PDF viewer.

    Calls pypdf directly rather than LangChain's PyPDFLoader: that loader lives in the
    sunset ``langchain-community`` package and is only this loop around pypdf. The output
    is still LangChain ``Document``s, so the chunker interface is unchanged.

    Pages without text (blank, or images only) are skipped. If no page has text, the PDF
    is probably a scan; OCR is out of scope, so that is a permanent failure.
    """
    try:
        reader = PdfReader(path)
        texts = [page.extract_text() or "" for page in reader.pages]
    except PdfReadError as exc:
        raise PermanentIngestionError(f"Unreadable PDF {path.name}: {exc}") from exc

    pages = [
        Document(page_content=text, metadata={"page": number, "source": path.name})
        for number, text in enumerate(texts, start=1)
        if text.strip()
    ]
    if not pages:
        raise PermanentIngestionError(f"No extractable text in {path.name} (scanned PDF?)")

    log.info(
        "Parsed PDF",
        extra={"file": path.name, "pages_total": len(texts), "pages_with_text": len(pages)},
    )
    return pages
