# docmind-common

Shared Python code for `ingestion-worker` and `rag-service`. Kept deliberately small:
only what the two services **must** agree on.

- `ModelSettings`: provider, base URL, embedding model and dimension (env vars).
- `get_embeddings()`: the embeddings half of the `LlmClient` abstraction.
- `log_config`: one JSON log format for every Python service.
- `as_document()` / `as_query()`: nomic-embed-text task prefixes. Documents and
  questions must be embedded with matching prefixes, or retrieval silently degrades;
  sharing them makes that structural instead of a convention.

Consumed as a path dependency (`docmind-common = { path = "../docmind-common", editable = true }`),
so each service keeps its own lockfile and virtualenv. Docker builds of the services
therefore use the repo root as build context.
