# Polyglot dev image: Python 3.12 base + uv here; Java 21 is added by the
# devcontainer "java" feature (see devcontainer.json).
FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# The base image ships a Yarn apt source with a stale signing key, which breaks
# `apt-get update`. We don't use Yarn, so drop that source.
RUN rm -f /etc/apt/sources.list.d/yarn.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

# Pinned uv (Python package/project manager)
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /usr/local/bin/

# Pre-create mount points so the named volumes mount with vscode ownership
# (a new, empty named volume copies the ownership of the directory it mounts over)
RUN mkdir -p /home/vscode/.m2 /home/vscode/.cache/uv /data/files \
    && chown -R vscode:vscode /home/vscode/.m2 /home/vscode/.cache /data/files
