"""Helps you write the golden set: read a page, or find which pages mention a phrase.

    uv run python -m docmind_eval.pages show irs-pub-463 12
    uv run python -m docmind_eval.pages find "standard mileage rate"
    uv run python -m docmind_eval.pages find "problem type" --doc rfc-9457

Page numbers here are the ones citations use: the 1-based position of the page in the PDF
file, extracted exactly as the ingestion worker does (pypdf ``extract_text``). They are NOT
the numbers printed on the pages: IRS Pub 463's printed "page 1" is file page 2 or 3.
Always label gold pages with the number this tool shows.
"""

import argparse
import logging
import re
from functools import cache

from pypdf import PdfReader

from docmind_eval.corpus import by_slug, load_corpus

# pypdf warns about fonts it can't fully decode (IRS PDFs); the extracted text is still what
# the worker indexes, so the warnings are noise here.
logging.getLogger("pypdf").setLevel(logging.ERROR)


@cache
def page_texts(slug: str) -> list[str]:
    """All pages' text, index 0 = page 1. Same extraction call as the worker's parse.py."""
    reader = PdfReader(by_slug(slug).path)
    return [page.extract_text() or "" for page in reader.pages]


def show(slug: str, page: int) -> None:
    texts = page_texts(slug)
    if not 1 <= page <= len(texts):
        raise SystemExit(f"{slug} has pages 1-{len(texts)}")
    print(f"===== {slug} page {page} of {len(texts)} =====\n{texts[page - 1]}")


def find(phrase: str, slug: str | None) -> None:
    """Case-insensitive search, whitespace-tolerant (PDF text wraps lines unpredictably)."""
    pattern = re.compile(r"\s+".join(map(re.escape, phrase.split())), re.IGNORECASE)
    slugs = [slug] if slug else [d.slug for d in load_corpus()]
    hits = 0
    for s in slugs:
        for number, text in enumerate(page_texts(s), start=1):
            for match in pattern.finditer(text):
                hits += 1
                start, end = max(0, match.start() - 80), match.end() + 80
                context = " ".join(text[start:end].split())
                print(f"{s:<14} p.{number:<3} ...{context}...")
    print(f"\n{hits} match(es)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    show_p = sub.add_parser("show", help="print one page")
    show_p.add_argument("doc")
    show_p.add_argument("page", type=int)
    find_p = sub.add_parser("find", help="list pages containing a phrase")
    find_p.add_argument("phrase")
    find_p.add_argument("--doc")
    args = parser.parse_args()
    if args.command == "show":
        show(args.doc, args.page)
    else:
        find(args.phrase, args.doc)


if __name__ == "__main__":
    main()
