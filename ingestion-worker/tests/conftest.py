import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fpdf import FPDF
from pydantic import SecretStr

from ingestion_worker.settings import Settings

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "events" / "document.uploaded.json"


@pytest.fixture
def uploaded_event() -> dict:
    """The example from the shared event contract: the same file api-service is held to."""
    return dict(json.loads(CONTRACT.read_text())["examples"][0])


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    root = tmp_path / "files"
    root.mkdir()
    return root


@pytest.fixture
def settings(storage_root: Path) -> Settings:
    return Settings(
        rabbitmq_user="test",
        rabbitmq_password="test",
        postgres_db="test",
        postgres_user="test",
        postgres_password="test",
        file_storage_path=storage_root,
    )


@pytest.fixture
def make_pdf(storage_root: Path) -> Callable[..., Path]:
    """Writes a real PDF with one page per entry; an empty string makes a page with no text."""

    def _make(pages: list[str], name: str = "doc.pdf") -> Path:
        pdf = FPDF()
        pdf.set_font("Helvetica", size=12)
        for text in pages:
            pdf.add_page()
            if text:
                pdf.multi_cell(0, 10, text)
        path = storage_root / name
        pdf.output(str(path))
        return path

    return _make


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def event_for(uploaded_event: dict) -> Callable[[Path], dict]:
    """A contract-valid event pointing at a real file, with its real hash. Each call gets a
    fresh event_id, as every real upload does: processed_events outlives a single test."""

    def _event(path: Path) -> dict:
        return uploaded_event | {
            "event_id": str(uuid4()),
            "storage_uri": path.as_uri(),
            "sha256": sha256_of(path),
        }

    return _event


# --- Real Postgres for repo and pipeline tests -------------------------------------------

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"


def _migration_version(path: Path) -> int:
    """V12__x.sql -> 12; sorting by name would put V10 before V2."""
    return int(path.name[1:].split("__", 1)[0])


@pytest.fixture(scope="session")
def postgres_container():
    """One pgvector Postgres per test session, with the real Flyway migrations applied.

    Same image as docker-compose.yml. The migrations are plain SQL, so they are executed in
    version order directly: the schema under test is exactly the production schema.
    """
    import psycopg
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("pgvector/pgvector:pg16", driver=None) as pg:
        conninfo = (
            f"host={pg.get_container_host_ip()} port={pg.get_exposed_port(5432)} "
            f"dbname={pg.dbname} user={pg.username} password={pg.password}"
        )
        with psycopg.connect(conninfo, autocommit=True) as conn:
            for migration in sorted(MIGRATIONS.glob("V*__*.sql"), key=_migration_version):
                conn.execute(migration.read_text())
        yield pg


@pytest.fixture
def db_settings(settings: Settings, postgres_container) -> Settings:
    pg = postgres_container
    return settings.model_copy(
        update={
            "postgres_host": pg.get_container_host_ip(),
            "postgres_port": int(pg.get_exposed_port(5432)),
            "postgres_db": pg.dbname,
            "postgres_user": pg.username,
            "postgres_password": SecretStr(pg.password),
            "llm_provider": "fake",
        }
    )


@pytest.fixture
def conn(db_settings: Settings):
    from ingestion_worker.repo import connect

    with connect(db_settings) as connection:
        yield connection


@pytest.fixture
def insert_document(conn) -> Callable[..., UUID]:
    """Inserts a documents row as api-service would (status UPLOADED)."""

    def _insert(path: Path | None = None, status: str = "UPLOADED") -> UUID:
        doc_id = uuid4()
        sha = sha256_of(path) if path else uuid4().hex + uuid4().hex
        uri = path.as_uri() if path else f"file:///data/files/{doc_id}.pdf"
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO documents (id, filename, content_type, size_bytes, sha256,
                                       storage_uri, status)
                VALUES (%s, 'doc.pdf', 'application/pdf', 1, %s, %s, %s)
                """,
                (doc_id, sha, uri, status),
            )
        return doc_id

    return _insert
