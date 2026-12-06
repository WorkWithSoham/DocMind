"""Regenerates samples/docmind-handbook.pdf, the small document scripts/demo.sh uploads.

Kept as code so the sample's text is reviewable in diffs (a PDF is not).
Run: uv run --project ingestion-worker python scripts/make_sample_pdf.py
"""

from pathlib import Path

from fpdf import FPDF

PAGES = [
    (
        "DocMind Field Handbook",
        [
            "DocMind answers questions about documents you upload. Every answer cites the "
            "pages it came from, so a reader can check the claim instead of trusting it.",
            "Uploading. The API accepts PDF files up to 25 MB. Each file is identified by "
            "the SHA-256 hash of its bytes, so uploading the same file twice returns the "
            "existing document instead of indexing it again.",
            "Ingestion. After an upload, the API publishes a document.uploaded event. The "
            "ingestion worker consumes it, extracts the text page by page, cuts it into "
            "chunks of 500 tokens with an overlap of 50 tokens, embeds every chunk, and "
            "stores the chunks in Postgres with pgvector. The document status moves from "
            "UPLOADED to PROCESSING to INDEXED, or to FAILED with the error recorded.",
        ],
    ),
    (
        "Asking questions",
        [
            "Retrieval. A question is embedded with the same model as the chunks, and the "
            "five chunks with the smallest cosine distance to it are retrieved.",
            "Answering. The retrieved chunks are numbered and given to the language model, "
            "which must answer only from them and cite them as [1], [2] and so on. If the "
            "chunks do not contain the answer, the model is told to say it does not know.",
            "Support hours. The DocMind team answers support requests on weekdays between "
            "09:00 and 17:00 Central European Time. Urgent incidents are handled by the "
            "on-call engineer, whose rota changes every Monday at 10:00.",
            "Retention. Uploaded files are kept for 90 days after the last question that "
            "cited them, then deleted together with their chunks.",
        ],
    ),
]


def main() -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for title, paragraphs in PAGES:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.multi_cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=11)
        for paragraph in paragraphs:
            pdf.multi_cell(0, 6, paragraph, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)
    out = Path(__file__).resolve().parent.parent / "samples" / "docmind-handbook.pdf"
    pdf.output(str(out))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
