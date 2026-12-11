"""The eval corpus: download it (hash-checked), ingest it through the real pipeline, and map
each document to its id in the database.

    uv run python -m docmind_eval.corpus download
    API_URL=http://api-service:8080 uv run python -m docmind_eval.corpus ingest
"""

import argparse
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import httpx
import psycopg

EVAL_DIR = Path(__file__).resolve().parents[2]
CORPUS_FILE = EVAL_DIR / "corpus.json"
CORPUS_DIR = EVAL_DIR / "corpus"


@dataclass(frozen=True)
class CorpusDocument:
    """One entry of corpus.json. ``slug`` is how the golden set refers to the document."""

    slug: str
    title: str
    url: str
    sha256: str

    @property
    def path(self) -> Path:
        return CORPUS_DIR / f"{self.slug}.pdf"


def load_corpus(path: Path = CORPUS_FILE) -> list[CorpusDocument]:
    """Reads corpus.json."""
    raw = json.loads(path.read_text())
    return [
        CorpusDocument(slug=d["slug"], title=d["title"], url=d["url"], sha256=d["sha256"])
        for d in raw["documents"]
    ]


def by_slug(slug: str) -> CorpusDocument:
    """Looks a document up by slug; exits with the valid slugs if it doesn't exist."""
    corpus = {d.slug: d for d in load_corpus()}
    if slug not in corpus:
        sys.exit(f"Unknown document {slug!r}; choose from: {', '.join(corpus)}")
    return corpus[slug]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(corpus: list[CorpusDocument]) -> None:
    """Fetches missing files and verifies every file's hash.

    The hash check is the point: gold labels say "the answer is on page 12", which is only
    true for one exact file. A changed file must stop the eval, not quietly skew it.
    """
    CORPUS_DIR.mkdir(exist_ok=True)
    for doc in corpus:
        if not doc.path.exists():
            print(f"downloading {doc.slug} from {doc.url}")
            response = httpx.get(doc.url, follow_redirects=True, timeout=120)
            response.raise_for_status()
            doc.path.write_bytes(response.content)
        actual = _sha256(doc.path)
        if actual != doc.sha256:
            sys.exit(
                f"{doc.slug}: sha256 is {actual}, corpus.json pins {doc.sha256}. The publisher "
                "changed the file; the golden set's page labels may no longer hold."
            )
        print(f"ok  {doc.slug:<14} {doc.path.name}")


def ingest(corpus: list[CorpusDocument], api_url: str, timeout_s: float = 600) -> None:
    """Uploads every file through the public API and waits until each one is INDEXED.

    Going through the API (not straight into the tables) means the eval measures the chunks
    the real worker produced, with the real chunker and settings.
    """
    with httpx.Client(base_url=api_url, timeout=60) as client:
        pending: dict[str, str] = {}
        for doc in corpus:
            with doc.path.open("rb") as f:
                response = client.post(
                    "/api/v1/documents", files={"file": (doc.path.name, f, "application/pdf")}
                )
            response.raise_for_status()
            body = response.json()
            created = "new" if response.status_code == 201 else "already uploaded"
            print(f"{doc.slug:<14} {body['id']} ({created}, {body['status']})")
            pending[doc.slug] = body["id"]

        deadline = time.monotonic() + timeout_s
        while pending:
            if time.monotonic() > deadline:
                sys.exit(f"Not indexed after {timeout_s:.0f}s: {', '.join(pending)}")
            for slug, doc_id in list(pending.items()):
                status = client.get(f"/api/v1/documents/{doc_id}").json()["status"]
                if status == "INDEXED":
                    print(f"{slug:<14} INDEXED")
                    del pending[slug]
                elif status == "FAILED":
                    sys.exit(f"{slug} FAILED: see `docker compose logs ingestion-worker`")
            time.sleep(2)


def document_ids(conn: psycopg.Connection, corpus: list[CorpusDocument]) -> dict[str, UUID]:
    """Maps slug -> document id, found by content hash (the same key upload dedupes on), so
    no id ever needs to be written down. Fails if a document isn't INDEXED yet."""
    rows = conn.execute(
        "SELECT sha256, id, status FROM documents WHERE sha256 = ANY(%s)",
        ([d.sha256 for d in corpus],),
    ).fetchall()
    found = {sha: (doc_id, status) for sha, doc_id, status in rows}
    missing = [d.slug for d in corpus if found.get(d.sha256, (None, None))[1] != "INDEXED"]
    if missing:
        sys.exit(f"Not indexed: {', '.join(missing)}. Run `python -m docmind_eval.corpus ingest`.")
    return {d.slug: found[d.sha256][0] for d in corpus}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("command", choices=["download", "ingest"])
    args = parser.parse_args()
    corpus = load_corpus()
    download(corpus)
    if args.command == "ingest":
        ingest(corpus, os.environ.get("API_URL", "http://localhost:8080"))


if __name__ == "__main__":
    main()
