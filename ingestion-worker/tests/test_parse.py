import pytest
from fpdf import FPDF

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.parse import parse


def test_one_document_per_page_with_one_based_page_numbers(make_pdf):
    path = make_pdf(["First page text.", "Second page text."])

    pages = parse(path, "application/pdf")

    assert [p.metadata["page"] for p in pages] == [1, 2]
    assert "First page text." in pages[0].page_content
    assert "Second page text." in pages[1].page_content
    assert pages[0].metadata["source"] == "doc.pdf"


def test_blank_pages_are_skipped_but_numbering_is_preserved(make_pdf):
    path = make_pdf(["Intro.", "", "Conclusion."])

    pages = parse(path, "application/pdf")

    # Page 3 must stay page 3, or citations after a blank page would be off by one.
    assert [p.metadata["page"] for p in pages] == [1, 3]


def test_pdf_without_any_text_is_a_permanent_failure(make_pdf):
    path = make_pdf(["", ""])

    with pytest.raises(PermanentIngestionError, match="No extractable text"):
        parse(path, "application/pdf")


def test_image_only_pdf_is_a_permanent_failure(storage_root):
    # Simulates a scan: the page has a drawn shape but no text layer.
    pdf = FPDF()
    pdf.add_page()
    pdf.rect(10, 10, 100, 100, style="F")
    path = storage_root / "scan.pdf"
    pdf.output(str(path))

    with pytest.raises(PermanentIngestionError, match="No extractable text"):
        parse(path, "application/pdf")


def test_corrupt_pdf_is_a_permanent_failure(storage_root):
    path = storage_root / "broken.pdf"
    path.write_bytes(b"this is not a pdf at all")

    with pytest.raises(PermanentIngestionError):
        parse(path, "application/pdf")


def test_unsupported_content_type_is_a_permanent_failure(make_pdf):
    with pytest.raises(PermanentIngestionError, match="No parser"):
        parse(make_pdf(["x"]), "text/plain")
