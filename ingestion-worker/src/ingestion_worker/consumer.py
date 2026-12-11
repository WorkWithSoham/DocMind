"""Thin RabbitMQ adapter: receive a message, call the handler, then ack it, retry it later,
or park it in the dead-letter queue.

Delivery semantics are at-least-once: a message is acked only after the handler returns (or
after its retry copy is safely published), so a crash at any point means the broker
redelivers it. That is why the handler must be idempotent.

Topology (all declared here, all durable):

    docmind.events --document.uploaded--> ingestion.document-uploaded --> worker
                                               ^                           | transient error
                                               | TTL expires               v
                                     ingestion.document-uploaded.retry.{5,30,120}s
                                                                           | permanent error,
                                                                           v malformed, or
                                     ingestion.document-uploaded.dlq      retries exhausted

Why one wait queue per delay rather than per-message TTLs in one queue: RabbitMQ only
expires messages at the HEAD of a queue, so a 120 s message would hold back the 5 s ones
queued behind it. Why not ``basic_reject(requeue=True)``: the message comes straight back,
so a failing message hot-loops at full speed with no backoff and no attempt count.
"""

import json
import logging
import signal
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from types import FrameType
from typing import Any

import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import Basic, BasicProperties
from pydantic import ValidationError

from ingestion_worker.delivery import Delivery
from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.handler import handler
from ingestion_worker.settings import Settings

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any], Any], dict[str, Any]]

# Upper bound on how long a stop signal waits to be noticed when the queue is idle.
POLL_INTERVAL_S = 1.0

# Our own attempt counter. Not RabbitMQ's x-death header: a retry is a NEW publish, and
# RabbitMQ 4 does not let a publisher carry x-death over, so the count would reset.
ATTEMPT_HEADER = "x-docmind-attempt"
_ERROR_CHARS = 1000


@dataclass(frozen=True)
class RetryPolicy:
    """Where failed messages go. ``retry_queues[i]`` holds a message before attempt i+2."""

    retry_queues: tuple[str, ...]
    dead_letter_queue: str

    @property
    def max_attempts(self) -> int:
        return len(self.retry_queues) + 1

    @classmethod
    def from_settings(cls, settings: Settings) -> "RetryPolicy":
        queue = settings.ingestion_queue
        return cls(
            retry_queues=tuple(f"{queue}.retry.{d}s" for d in settings.retry_delays_s),
            dead_letter_queue=f"{queue}.dlq",
        )


NO_RETRIES = RetryPolicy(retry_queues=(), dead_letter_queue="")


def declare_topology(channel: BlockingChannel, settings: Settings) -> RetryPolicy:
    """Declares the worker's queues and binds the main one to the shared exchange.

    The consumer owns its queues: api-service only knows the exchange. Declarations are
    idempotent, so running this on every start is safe. Everything is durable and NOT
    auto-delete, so messages wait out a worker restart instead of being dropped.

    A wait queue's name contains its delay because a queue's arguments can't change once
    declared (redeclaring with a different TTL fails): a new delay is simply a new queue.
    """
    policy = RetryPolicy.from_settings(settings)
    channel.exchange_declare(settings.events_exchange, exchange_type="topic", durable=True)
    channel.queue_declare(settings.ingestion_queue, durable=True)
    channel.queue_bind(
        settings.ingestion_queue,
        settings.events_exchange,
        routing_key=settings.document_uploaded_routing_key,
    )
    for queue, delay in zip(policy.retry_queues, settings.retry_delays_s, strict=True):
        channel.queue_declare(
            queue,
            durable=True,
            arguments={
                # Nobody consumes a wait queue. When a message's TTL runs out, the broker
                # dead-letters it via the default exchange ("") straight back to the main
                # queue by name, where the worker picks it up again.
                "x-message-ttl": delay * 1000,
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": settings.ingestion_queue,
            },
        )
    channel.queue_declare(policy.dead_letter_queue, durable=True)
    return policy


def on_message(
    channel: BlockingChannel,
    method: Basic.Deliver,
    properties: BasicProperties,
    body: bytes,
    process: Handler = handler,
    policy: RetryPolicy = NO_RETRIES,
) -> None:
    """Handles one delivery and settles it exactly once.

    - Success: ack.
    - Malformed message (bad JSON, contract violation) or PermanentIngestionError (corrupt
      file, no text): retrying can't help, so it goes straight to the dead-letter queue.
    - Any other error is presumed transient: the message is republished to the next wait
      queue with its attempt count raised, or dead-lettered once attempts run out.

    Retrying and dead-lettering are "publish a copy, then ack the original". If the worker
    dies between the two, the original is redelivered and processed twice, which the
    handler's event-id dedupe absorbs. The opposite order could lose the message.
    """
    attempt = int((properties.headers or {}).get(ATTEMPT_HEADER, 1))
    log_extra = {
        "message_id": properties.message_id,
        "redelivered": method.redelivered,
        "attempt": attempt,
    }
    try:
        event = json.loads(body)
        result = process(event, Delivery(attempt, policy.max_attempts))
    except (json.JSONDecodeError, ValidationError) as exc:
        log.error("Malformed message, dead-lettering", extra=log_extra | {"error": str(exc)})
        _dead_letter(channel, method, properties, body, policy, "malformed", exc)
        return
    except PermanentIngestionError as exc:
        log.error("Permanent failure, dead-lettering", extra=log_extra | {"error": str(exc)})
        _dead_letter(channel, method, properties, body, policy, "permanent", exc)
        return
    except Exception as exc:
        if attempt < policy.max_attempts:
            queue = policy.retry_queues[attempt - 1]
            log.warning(
                "Transient failure, retrying later",
                extra=log_extra | {"retry_queue": queue, "error": str(exc)},
                exc_info=True,
            )
            _republish(channel, queue, properties, body, {ATTEMPT_HEADER: attempt + 1})
            channel.basic_ack(method.delivery_tag)
            return
        log.exception("Retries exhausted, dead-lettering", extra=log_extra)
        _dead_letter(channel, method, properties, body, policy, "retries-exhausted", exc)
        return
    channel.basic_ack(method.delivery_tag)
    log.info("Acked message", extra=log_extra | result)


def _dead_letter(
    channel: BlockingChannel,
    method: Basic.Deliver,
    properties: BasicProperties,
    body: bytes,
    policy: RetryPolicy,
    reason: str,
    exc: Exception,
) -> None:
    """Parks the message with why it failed, for a human to inspect and replay
    (scripts/replay-dlq.sh). Without a DLQ (no policy) it is rejected, as before."""
    if not policy.dead_letter_queue:
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    headers = {
        "x-docmind-reason": reason,
        "x-docmind-error": f"{type(exc).__name__}: {exc}"[:_ERROR_CHARS],
        "x-docmind-dead-lettered-at": datetime.now(UTC).isoformat(),
    }
    _republish(channel, policy.dead_letter_queue, properties, body, headers)
    channel.basic_ack(method.delivery_tag)


def _republish(
    channel: BlockingChannel,
    queue: str,
    properties: BasicProperties,
    body: bytes,
    extra_headers: dict[str, Any],
) -> None:
    """Publishes a copy straight to ``queue`` (default exchange), keeping the message id and
    the original headers. ``mandatory`` plus publisher confirms (enabled in :func:`run`)
    make this raise if the broker didn't take the copy, so the original is never acked
    unless its replacement is safely stored."""
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=body,
        properties=BasicProperties(
            content_type=properties.content_type,
            message_id=properties.message_id,
            delivery_mode=pika.DeliveryMode.Persistent,
            headers=(properties.headers or {}) | extra_headers,
        ),
        mandatory=True,
    )


def run(settings: Settings) -> None:
    """Connects, declares the topology, and consumes until SIGTERM/SIGINT (graceful: the
    in-flight message, if any, is finished and settled before the connection closes)."""
    credentials = pika.PlainCredentials(
        settings.rabbitmq_user, settings.rabbitmq_password.get_secret_value()
    )
    params = pika.ConnectionParameters(
        host=settings.rabbitmq_host,
        port=settings.rabbitmq_port,
        credentials=credentials,
        client_properties={"connection_name": "ingestion-worker"},  # shown in the RabbitMQ UI
    )
    connection = pika.BlockingConnection(params)
    channel = connection.channel()
    policy = declare_topology(channel, settings)
    # Publisher confirms: basic_publish blocks until the broker has the message (and raises
    # if it can't route or store it). Needed before acking an original after a republish.
    channel.confirm_delivery()
    # One unacked message at a time: work is spread across worker replicas instead of piling
    # up in one process's buffer, and a crash only puts one message back on the queue.
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(
        settings.ingestion_queue, on_message_callback=partial(on_message, policy=policy)
    )

    # The signal handler only sets a flag. Python runs handlers between any two bytecodes, so
    # calling pika from inside one can re-enter pika mid-operation (a second SIGTERM during
    # stop_consuming() crashed it). The loop below checks the flag between short slices.
    stop_requested = False

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, request_stop)  # docker stop sends SIGTERM
    signal.signal(signal.SIGINT, request_stop)  # Ctrl+C

    log.info(
        "Consuming",
        extra={"queue": settings.ingestion_queue, "max_attempts": policy.max_attempts},
    )
    try:
        while not stop_requested:
            # Dispatches deliveries to on_message; an in-flight message always completes
            # before this returns, so shutdown never abandons a half-processed message.
            connection.process_data_events(time_limit=POLL_INTERVAL_S)
        log.info("Stop requested, cancelling consumer")
        channel.stop_consuming()
    finally:
        connection.close()
        log.info("Connection closed")
