"""Thin RabbitMQ adapter: receive a message, call the handler, ack or reject.

Delivery semantics are at-least-once: a message is acked only after the handler returns, so
a crash mid-processing means the broker redelivers it. That is why the handler must be
idempotent.
"""

import json
import logging
import signal
from collections.abc import Callable
from types import FrameType
from typing import Any

import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import Basic, BasicProperties
from pydantic import ValidationError

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.handler import handler
from ingestion_worker.settings import Settings

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any], Any], dict[str, Any]]

# Upper bound on how long a stop signal waits to be noticed when the queue is idle.
POLL_INTERVAL_S = 1.0


def declare_topology(channel: BlockingChannel, settings: Settings) -> None:
    """Declares the worker's queue and binds it to the shared exchange.

    The consumer owns its queue: api-service only knows the exchange. Declarations are
    idempotent, so running this on every start is safe. The queue is durable and NOT
    auto-delete, so events published while the worker is down wait for it instead of
    being dropped.
    """
    channel.exchange_declare(settings.events_exchange, exchange_type="topic", durable=True)
    channel.queue_declare(settings.ingestion_queue, durable=True)
    channel.queue_bind(
        settings.ingestion_queue,
        settings.events_exchange,
        routing_key=settings.document_uploaded_routing_key,
    )


def on_message(
    channel: BlockingChannel,
    method: Basic.Deliver,
    properties: BasicProperties,
    body: bytes,
    process: Handler = handler,
) -> None:
    """Handles one delivery and settles it exactly once (ack or reject).

    - Success: ack, so the broker forgets the message.
    - Malformed message (bad JSON, contract violation) or PermanentIngestionError (corrupt
      file, no text): retrying would fail forever, so it is rejected without requeue.
    - Any other error: for now also rejected without requeue, so one failure can't loop
      forever. Week 2 replaces this with retries + backoff and a dead-letter queue, so failed
      messages are kept instead of dropped.
    """
    log_extra = {"message_id": properties.message_id, "redelivered": method.redelivered}
    try:
        event = json.loads(body)
        result = process(event, None)
    except (json.JSONDecodeError, ValidationError) as exc:
        log.error("Rejecting malformed message", extra=log_extra | {"error": str(exc)})
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    except PermanentIngestionError as exc:
        log.error("Permanent ingestion failure", extra=log_extra | {"error": str(exc)})
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    except Exception:
        log.exception("Handler failed; rejecting message", extra=log_extra)
        channel.basic_reject(method.delivery_tag, requeue=False)
        return
    channel.basic_ack(method.delivery_tag)
    log.info("Acked message", extra=log_extra | result)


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
    declare_topology(channel, settings)
    # One unacked message at a time: work is spread across worker replicas instead of piling
    # up in one process's buffer, and a crash only puts one message back on the queue.
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(settings.ingestion_queue, on_message_callback=on_message)

    # The signal handler only sets a flag. Python runs handlers between any two bytecodes, so
    # calling pika from inside one can re-enter pika mid-operation (a second SIGTERM during
    # stop_consuming() crashed it). The loop below checks the flag between short slices.
    stop_requested = False

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, request_stop)  # docker stop sends SIGTERM
    signal.signal(signal.SIGINT, request_stop)  # Ctrl+C

    log.info("Consuming", extra={"queue": settings.ingestion_queue})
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
