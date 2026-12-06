# syntax=docker/dockerfile:1
# ingestion-worker runtime image. Build from the repo root (it needs ../docmind-common):
#   docker build -f ingestion-worker/Dockerfile .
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
WORKDIR /src/ingestion-worker
# Third-party dependencies first, as their own layer: a code change doesn't reinstall them.
# --frozen: install exactly uv.lock, fail if it is out of date. --no-editable: copy
# docmind-common and this project into the venv instead of linking to /src.
COPY ingestion-worker/pyproject.toml ingestion-worker/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --no-install-project
COPY ingestion-worker/src src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm
# Non-root, uid 1000 like every DocMind container (see api-service/Dockerfile).
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --no-create-home app \
    && mkdir -p /data/files && chown app:app /data/files
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER app
CMD ["python", "-m", "ingestion_worker"]
