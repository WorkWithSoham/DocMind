# syntax=docker/dockerfile:1
# rag-service runtime image. Build from the repo root (it needs ../docmind-common):
#   docker build -f rag-service/Dockerfile .
#
# Multi-stage: uv resolves and installs into a virtualenv in the build stage; the final
# image gets only that virtualenv, with no uv, no build tools and no dev dependencies.

FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
# Compile .pyc now (faster start), copy files out of the cache (it is a mount, gone later),
# and use the image's Python rather than downloading one.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
COPY docmind-common /src/docmind-common
WORKDIR /src/rag-service
# Third-party dependencies first, as their own layer: a code change doesn't reinstall them.
# --frozen: install exactly uv.lock, fail if it is out of date. --no-editable: copy
# docmind-common and this project into the venv instead of linking to /src.
COPY rag-service/pyproject.toml rag-service/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --no-install-project
COPY rag-service/src src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable
# Bake the reranker model (~90 MB, ONNX) into the image: a container must not depend on a
# model hub being reachable at startup, and every replica gets identical weights.
RUN /app/.venv/bin/python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/app/models')"

FROM python:3.12-slim-bookworm
# Non-root, uid 1000 like every DocMind container (see api-service/Dockerfile).
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --no-create-home app
COPY --from=build /app/.venv /app/.venv
COPY --from=build /app/models /app/models
# HF_HUB_OFFLINE: use the baked files, never try the network.
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 \
    RERANKER_CACHE_DIR=/app/models HF_HUB_OFFLINE=1
USER app
EXPOSE 8000
CMD ["python", "-m", "rag_service"]
