# DocMind

An event-driven RAG platform: upload documents, they are ingested asynchronously, and you can ask questions over them and get cited answers.

**Stack:** Java 21 / Spring Boot (API) · Python 3.12 / FastAPI + LangChain (RAG + ingestion) · Postgres 16 + pgvector · RabbitMQ · LM Studio (local LLM, OpenAI-compatible API)

> 🚧 Work in progress.

## Prerequisites
- Docker (Docker Desktop or OrbStack)
- VS Code with the Dev Containers extension
- [LM Studio](https://lmstudio.ai) with its local server running on port 1234

## Development
1. Open this folder in VS Code → **Reopen in Container**.
2. The dev container (Java 21, Maven wrapper, Python 3.12, uv) starts along with Postgres, Flyway migrations, and RabbitMQ.
3. RabbitMQ UI: http://localhost:15672 · Postgres: `localhost:5432` (credentials in `.env`).
