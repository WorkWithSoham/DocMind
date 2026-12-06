"""Postgres connection pool."""

import psycopg
from pgvector.psycopg import register_vector
from psycopg.conninfo import make_conninfo
from psycopg_pool import ConnectionPool

from rag_service.settings import Settings


def create_pool(settings: Settings) -> ConnectionPool:
    """A pool, not a connection per request: a web service handles many short concurrent
    requests, and opening a Postgres connection costs a few milliseconds and a server
    process each time. Every pooled connection gets the pgvector type registered.

    Opened with ``open=False`` so the app's lifespan decides when to connect (and tests can
    build an app without a database).
    """
    conninfo = make_conninfo(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        application_name="rag-service",
    )

    def configure(conn: psycopg.Connection) -> None:
        register_vector(conn)

    return ConnectionPool(conninfo, min_size=1, max_size=10, configure=configure, open=False)
