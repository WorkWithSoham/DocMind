"""Moves dead-lettered messages back to the ingestion queue, after the cause is fixed.

    python -m ingestion_worker.replay_dlq --dry-run      # list what is parked, change nothing
    python -m ingestion_worker.replay_dlq                # replay everything
    python -m ingestion_worker.replay_dlq --limit 1      # replay one, watch it, then the rest

(Or scripts/replay-dlq.sh, which runs this inside the worker container.)

A replayed message starts over at attempt 1 with its failure headers removed but its
message id and event id kept. Replaying is safe even if a message did succeed in the
meantime: the worker's event-id dedupe skips it.
"""

import argparse
import logging

import pika
from pika.adapters.blocking_connection import BlockingChannel

from ingestion_worker.consumer import ATTEMPT_HEADER, RetryPolicy
from ingestion_worker.settings import Settings, get_settings

log = logging.getLogger(__name__)

_FAILURE_HEADERS = (
    ATTEMPT_HEADER,
    "x-docmind-reason",
    "x-docmind-error",
    "x-docmind-dead-lettered-at",
)


def replay(
    channel: BlockingChannel, settings: Settings, *, limit: int | None, dry_run: bool
) -> list[dict]:
    """Replays (or, with ``dry_run``, only lists) up to ``limit`` DLQ messages, oldest first.

    Each message is acked only after its copy is confirmed on the main queue, so a crash
    mid-replay can duplicate a message (absorbed by dedupe) but never lose one. In a dry run
    nothing is acked: closing the channel returns every message to the DLQ in order.
    """
    dlq = RetryPolicy.from_settings(settings).dead_letter_queue
    seen: list[dict] = []
    while limit is None or len(seen) < limit:
        method, props, body = channel.basic_get(dlq)
        if method is None:
            break
        headers = props.headers or {}
        seen.append(
            {
                "message_id": props.message_id,
                "reason": headers.get("x-docmind-reason"),
                "error": headers.get("x-docmind-error"),
                "dead_lettered_at": headers.get("x-docmind-dead-lettered-at"),
            }
        )
        if dry_run:
            continue
        clean = {k: v for k, v in headers.items() if k not in _FAILURE_HEADERS}
        channel.basic_publish(
            exchange="",
            routing_key=settings.ingestion_queue,
            body=body,
            properties=pika.BasicProperties(
                content_type=props.content_type,
                message_id=props.message_id,
                delivery_mode=pika.DeliveryMode.Persistent,
                headers=clean or None,
            ),
            mandatory=True,
        )
        channel.basic_ack(method.delivery_tag)
    return seen


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--dry-run", action="store_true", help="list messages, move nothing")
    parser.add_argument("--limit", type=int, help="replay at most this many")
    args = parser.parse_args()
    settings = get_settings()
    params = pika.ConnectionParameters(
        host=settings.rabbitmq_host,
        port=settings.rabbitmq_port,
        credentials=pika.PlainCredentials(
            settings.rabbitmq_user, settings.rabbitmq_password.get_secret_value()
        ),
        client_properties={"connection_name": "replay-dlq"},
    )
    connection = pika.BlockingConnection(params)
    channel = connection.channel()
    channel.confirm_delivery()
    try:
        messages = replay(channel, settings, limit=args.limit, dry_run=args.dry_run)
    finally:
        connection.close()  # in a dry run, this is what puts the messages back
    verb = "parked" if args.dry_run else "replayed"
    for m in messages:
        print(f"{verb}: {m['message_id']}  reason={m['reason']}  error={m['error']}")
    print(f"{len(messages)} message(s) {verb}")


if __name__ == "__main__":
    main()
