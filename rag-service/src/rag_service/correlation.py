"""Correlation IDs: one id per request, shared with api-service, printed on every log line."""

import re
import uuid

from docmind_common.log_config import correlation_id
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADER = "x-correlation-id"

# Same rule as api-service: a client-chosen id lands in our logs, so only harmless
# characters are accepted (no newlines or quotes that could forge log lines).
_SAFE = re.compile(r"[A-Za-z0-9._-]{1,64}")


class CorrelationIdMiddleware:
    """Reads ``X-Correlation-Id`` (api-service forwards its own) or makes a new one, stores it
    in the ``correlation_id`` ContextVar for the logger, and echoes it in the response.

    A plain ASGI middleware rather than ``@app.middleware("http")``: it wraps the whole
    request in one context, so the value is visible to the endpoint (including sync
    endpoints, which Starlette runs in a thread with a copy of the context) and to the
    error handlers.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = dict(scope["headers"]).get(HEADER.encode(), b"").decode("latin-1")
        cid = supplied if _SAFE.fullmatch(supplied) else str(uuid.uuid4())

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"].append((HEADER.encode(), cid.encode()))
            await send(message)

        token = correlation_id.set(cid)
        try:
            await self.app(scope, receive, send_with_header)
        finally:
            correlation_id.reset(token)
