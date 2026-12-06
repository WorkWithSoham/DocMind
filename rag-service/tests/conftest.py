from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest
from docmind_common import as_query, get_embeddings
from langchain_core.documents import Document
from pydantic import SecretStr

from rag_service.settings import Settings

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        llm_provider="fake",
        postgres_db="test",
        postgres_user="test",
        postgres_password="test",
        embed_dim=768,
    )


def make_doc(number: int = 1, **overrides) -> Document:
    """A retrieved-chunk Document shaped like PgRetriever's output."""
    metadata = {
        "chunk_id": uuid4(),
        "document_id": uuid4(),
        "filename": "concepts.pdf",
        "chunk_index": number - 1,
        "page_from": number,
        "page_to": number,
        "score": 0.9 - number / 100,
    } | overrides
    return Document(page_content=f"Passage {number} text.", metadata=metadata)


# --- Real Postgres -------------------------------------------------------------------------


def _migration_version(path: Path) -> int:
    return int(path.name[1:].split("__", 1)[0])


@pytest.fixture(scope="session")
def postgres_container():
    """pgvector Postgres with the real Flyway migrations, once per session."""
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
        }
    )


@pytest.fixture
def pool(db_settings: Settings):
    from rag_service.db import create_pool

    p = create_pool(db_settings)
    p.open(wait=True, timeout=10)
    with p.connection() as conn:  # isolate tests: each starts from empty tables
        conn.execute("TRUNCATE documents CASCADE")
    yield p
    p.close()


@pytest.fixture
def seed(pool, db_settings):
    """Inserts a document with chunks. ``near`` gives a chunk the exact vector of that
    question (as the retriever will embed it), so it must come back first with score 1.0.
    Fake embeddings are random but deterministic per text, so other chunks land anywhere."""
    embeddings = get_embeddings(db_settings)

    def _seed(chunks: list[str], near: dict[int, str] | None = None, filename="a.pdf") -> UUID:
        near = near or {}
        doc_id = uuid4()
        with pool.connection() as conn:
            conn.execute(
                "INSERT INTO documents (id, filename, content_type, size_bytes, sha256, "
                "storage_uri, status) VALUES (%s, %s, 'application/pdf', 1, %s, 'file:///x', "
                "'INDEXED')",
                (doc_id, filename, uuid4().hex + uuid4().hex),
            )
            for i, text in enumerate(chunks):
                source = as_query(near[i]) if i in near else text
                vector = np.asarray(embeddings.embed_query(source), dtype=np.float32)
                conn.execute(
                    "INSERT INTO chunks (document_id, chunk_index, content, token_count, "
                    "page_from, page_to, embedding) VALUES (%s, %s, %s, 5, %s, %s, %s)",
                    (doc_id, i, text, i + 1, i + 1, vector),
                )
        return doc_id

    return _seed
