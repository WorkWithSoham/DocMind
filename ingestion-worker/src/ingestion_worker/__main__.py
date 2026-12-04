"""``python -m ingestion_worker``: configure logging, load settings, start consuming."""

from ingestion_worker.consumer import run
from ingestion_worker.log_config import configure_logging
from ingestion_worker.settings import get_settings


def main() -> None:
    """Process entry point (also installed as the ``ingestion-worker`` script)."""
    settings = get_settings()
    configure_logging(settings.log_level)
    run(settings)


if __name__ == "__main__":
    main()
