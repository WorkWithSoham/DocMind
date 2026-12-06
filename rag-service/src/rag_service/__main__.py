"""``python -m rag_service``: serve the app with uvicorn."""

import os

import uvicorn


def main() -> None:
    """``log_config=None`` stops uvicorn installing its own text handlers, so its logs go
    through our JSON root logger like everything else."""
    uvicorn.run(
        "rag_service.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=int(os.environ.get("RAG_PORT", "8000")),
        log_config=None,
    )


if __name__ == "__main__":
    main()
