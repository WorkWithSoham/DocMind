# DocMind

An event-driven RAG platform: upload documents, they are ingested asynchronously, and you can ask questions over them and get cited answers.

**Stack:** Java 21 / Spring Boot (API) · Python 3.12 / FastAPI + LangChain (RAG + ingestion) · Postgres 16 + pgvector · RabbitMQ · LM Studio (local LLM, OpenAI-compatible API)

> 🚧 Work in progress.

## Prerequisites
- Docker (Docker Desktop or OrbStack)
- VS Code with the Dev Containers extension
- [LM Studio](https://lmstudio.ai) with its local server running on port 1234

## Run it
1. Start LM Studio's server (port 1234) with the chat and embedding models loaded; put their exact IDs in `.env` (`LLM_MODEL`, `EMBED_MODEL`).
2. `cp .env.example .env` (the dev container does this for you).
3. `docker compose up -d --build`. This starts Postgres, migrations, RabbitMQ, api-service, rag-service and ingestion-worker.
4. `scripts/demo.sh` uploads `samples/docmind-handbook.pdf`, waits for it to be indexed, and asks a question. Pass your own: `scripts/demo.sh file.pdf "question?"`.

| URL | What |
|---|---|
| http://localhost:8080/swagger-ui | Public API (upload, status, ask) |
| http://localhost:8000/docs | rag-service's own OpenAPI docs (internal service) |
| http://localhost:15672 | RabbitMQ management UI |

Every error is `{code, message, correlation_id}`. Send `X-Correlation-Id` to choose your own id. It is echoed back, forwarded to rag-service, and printed on every JSON log line, so `docker compose logs | grep <id>` shows the whole request.

## Ingestion reliability
- **Retries.** A transient failure (model server or database blip) waits in a retry queue (5 s, 30 s, then 2 min) and is retried; meanwhile the document's status is `RETRYING`.
- **Dead-letter queue.** Permanent errors (corrupt PDF, no text), malformed messages and exhausted retries are parked in `ingestion.document-uploaded.dlq` with the reason attached. Status: `FAILED`.
- **Replay.** Inspect with `scripts/replay-dlq.sh --dry-run`; after fixing the cause, replay with `scripts/replay-dlq.sh`.
- **Exactly-once effect.** Delivery is at-least-once, but processing is deduplicated by event id, recorded in the same transaction as the chunks. A redelivered message changes nothing.

## Development
1. Open this folder in VS Code → **Reopen in Container**.
2. The dev container (Java 21, Maven wrapper, Python 3.12, uv) starts along with Postgres, Flyway migrations, and RabbitMQ.
3. RabbitMQ UI: http://localhost:15672 · Postgres: `localhost:5432` (credentials in `.env`).
4. Tests: `./mvnw test` in `api-service/`; `uv run pytest` in each Python project (Testcontainers needs Docker, which the dev container reaches on the host).
5. Inside the dev container, the app containers are reachable by service name (`API_URL=http://api-service:8080 scripts/demo.sh`). To (re)start them from there, use `docker compose up -d --build --no-deps api-service rag-service ingestion-worker`. Without `--no-deps`, Compose would try to bind-mount `db/migrations` using the container's `/workspace` path, which the Docker host doesn't have.
