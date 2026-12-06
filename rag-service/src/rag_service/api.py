"""HTTP routes. Thin: validation and orchestration only; retrieval and prompting live in
their own modules."""

import logging
from collections.abc import Callable, Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from langchain_core.documents import Document
from langchain_core.language_models import BaseChatModel
from langchain_core.retrievers import BaseRetriever

from rag_service.chat import MODEL_UNAVAILABLE_ERRORS
from rag_service.prompts import build_answer_chain, cited_numbers, format_context
from rag_service.schemas import AskRequest, AskResponse, Citation, ErrorResponse

log = logging.getLogger(__name__)

RetrieverFactory = Callable[[int | None, Sequence[UUID] | None], BaseRetriever]

NO_CONTEXT_ANSWER = "I couldn't find anything in the indexed documents to answer that."
SNIPPET_CHARS = 300

router = APIRouter(prefix="/api/v1", tags=["questions"])


class ModelUnavailableError(Exception):
    """The embedding or chat model server could not be reached (mapped to HTTP 503)."""


def get_retriever_factory(request: Request) -> RetrieverFactory:
    """Dependency, so tests can swap in a fake retriever via ``app.dependency_overrides``."""
    return request.app.state.retriever_factory


def get_chat_model(request: Request) -> BaseChatModel:
    """Dependency, so tests can swap in a fake chat model."""
    return request.app.state.chat_model


@router.post(
    "/ask",
    response_model=AskResponse,
    responses={503: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def ask(
    body: AskRequest,
    make_retriever: RetrieverFactory = Depends(get_retriever_factory),  # noqa: B008
    llm: BaseChatModel = Depends(get_chat_model),  # noqa: B008
) -> AskResponse:
    """Answers a question from the indexed documents, with citations.

    Retrieve first, and skip the LLM entirely when nothing was found: an LLM given no
    context tends to answer from its own memory, which is exactly what a grounded system
    must not do. Every citation is a chunk that was really retrieved.
    """
    try:
        docs = make_retriever(body.top_k, body.document_ids).invoke(body.question)
        if not docs:
            return AskResponse(answer=NO_CONTEXT_ANSWER, citations=[])
        answer = build_answer_chain(llm).invoke(
            {"context": format_context(docs), "question": body.question}
        )
    except MODEL_UNAVAILABLE_ERRORS as exc:
        raise ModelUnavailableError(str(exc)) from exc

    cited = cited_numbers(answer)
    log.info(
        "Answered question",
        extra={"retrieved": len(docs), "cited": sorted(cited), "top_score": _top_score(docs)},
    )
    return AskResponse(
        answer=answer,
        citations=[_citation(n, doc, n in cited) for n, doc in enumerate(docs, start=1)],
    )


def _citation(number: int, doc: Document, cited: bool) -> Citation:
    m = doc.metadata
    return Citation(
        number=number,
        document_id=m["document_id"],
        filename=m["filename"],
        chunk_id=m["chunk_id"],
        chunk_index=m["chunk_index"],
        page_from=m["page_from"],
        page_to=m["page_to"],
        snippet=doc.page_content[:SNIPPET_CHARS],
        score=round(m["score"], 4),
        cited=cited,
    )


def _top_score(docs: list[Document]) -> float:
    return round(max(d.metadata["score"] for d in docs), 4)
