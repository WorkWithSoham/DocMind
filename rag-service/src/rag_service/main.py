"""App factory: wires settings, pool, models and routes; maps errors to one JSON shape."""

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from uuid import UUID

import psycopg
from docmind_common import get_embeddings
from docmind_common.log_config import configure_logging
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langchain_core.retrievers import BaseRetriever
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from rag_service.api import ModelUnavailableError, router
from rag_service.chat import get_chat_model
from rag_service.correlation import CorrelationIdMiddleware
from rag_service.db import create_pool
from rag_service.rerank import CrossEncoderScorer, RerankingRetriever
from rag_service.retriever import HybridPgRetriever, PgRetriever
from rag_service.settings import Settings, get_settings

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Builds the app. A factory (``uvicorn --factory``) instead of a module-level ``app``,
    so importing the module never reads the environment or connects to anything."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    pool = create_pool(settings)
    embeddings = get_embeddings(settings)

    # Loaded once (seconds), shared by every request.
    scorer = (
        CrossEncoderScorer(settings.reranker_model, settings.reranker_cache_dir)
        if settings.reranker == "cross-encoder"
        else None
    )

    def make_retriever(k: int | None, document_ids: Sequence[UUID] | None) -> BaseRetriever:
        # Cheap: a retriever is just a config object around the shared pool and client.
        final_k = k or settings.retrieval_top_k
        common = {
            "pool": pool,
            "embeddings": embeddings,
            # With a reranker, retrieval fetches a longer shortlist for it to reorder.
            "k": max(settings.rerank_candidates, final_k) if scorer else final_k,
            "document_ids": document_ids,
        }
        base: BaseRetriever
        if settings.retrieval_mode == "hybrid":
            base = HybridPgRetriever(
                **common,
                candidates=settings.retrieval_candidates,
                keyword_match=settings.keyword_match,
            )
        else:
            base = PgRetriever(**common)
        return RerankingRetriever(base=base, scorer=scorer, k=final_k) if scorer else base

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Fail fast at startup if Postgres is unreachable, rather than on the first request.
        pool.open(wait=True, timeout=10)
        log.info("rag-service started", extra={"llm_provider": settings.llm_provider})
        yield
        pool.close()

    app = FastAPI(
        title="DocMind RAG service",
        version="0.1.0",
        description="Retrieves relevant chunks and answers questions with citations.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.pool = pool
    app.state.retriever_factory = make_retriever
    app.state.chat_model = get_chat_model(settings)
    app.include_router(router)
    app.add_middleware(CorrelationIdMiddleware)
    _register_error_handlers(app)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> JSONResponse:
        """Readiness: 200 only if the database answers, so an orchestrator holds traffic
        back from an instance that can't serve it."""
        try:
            with pool.connection(timeout=2) as conn:
                conn.execute("SELECT 1")
        except (psycopg.OperationalError, PoolTimeout):
            return _error(503, "DATABASE_UNAVAILABLE", "Database is not reachable")
        return JSONResponse({"status": "ok"})

    return app


def _error(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse(
        status_code=status, content=jsonable_encoder({"code": code, "message": message} | extra)
    )


def _register_error_handlers(app: FastAPI) -> None:
    """Every failure leaves as {code, message}, the same shape api-service uses, so the
    client sees one error format no matter which service failed."""

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(422, "VALIDATION_ERROR", "Request is invalid", details=exc.errors())

    @app.exception_handler(HTTPException)
    async def http(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.exception_handler(ModelUnavailableError)
    async def model_down(_: Request, exc: ModelUnavailableError) -> JSONResponse:
        log.error("Model server unavailable", extra={"error": str(exc)})
        return _error(503, "MODEL_UNAVAILABLE", "The language model server is not reachable")

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(PoolTimeout)
    async def db_down(_: Request, exc: Exception) -> JSONResponse:
        log.error("Database unavailable", extra={"error": str(exc)})
        return _error(503, "DATABASE_UNAVAILABLE", "Database is not reachable")

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error")
        return _error(500, "INTERNAL_ERROR", "Unexpected error")
