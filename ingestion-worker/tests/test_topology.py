"""The retry topology against a real RabbitMQ: a failed message waits out its TTL in a wait
queue, comes back to the main queue with a higher attempt count, and ends in the DLQ."""

import json
import time

import pika
import pytest
from testcontainers.rabbitmq import RabbitMqContainer

from ingestion_worker.consumer import ATTEMPT_HEADER, declare_topology, on_message


@pytest.fixture(scope="module")
def channel():
    with RabbitMqContainer("rabbitmq:4.1-management") as rabbit:
        connection = pika.BlockingConnection(rabbit.get_connection_params())
        ch = connection.channel()
        ch.confirm_delivery()
        yield ch
        connection.close()


@pytest.fixture
def topology(channel, settings):
    settings = settings.model_copy(
        update={"ingestion_queue": "t.ingest", "retry_delays_s": [1]}  # 1 retry after 1 s
    )
    policy = declare_topology(channel, settings)
    yield settings, policy
    for queue in ["t.ingest", *policy.retry_queues, policy.dead_letter_queue]:
        channel.queue_delete(queue)


def get(channel, queue: str, timeout_s: float = 5.0):
    """Polls basic_get until a message arrives (TTL expiry is asynchronous)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        method, props, body = channel.basic_get(queue)
        if method:
            return method, props, body
        time.sleep(0.1)
    raise AssertionError(f"nothing arrived on {queue} within {timeout_s}s")


def test_failing_message_is_retried_after_its_delay_then_dead_lettered(
    channel, topology, uploaded_event
):
    settings, policy = topology
    channel.basic_publish(
        exchange=settings.events_exchange,
        routing_key=settings.document_uploaded_routing_key,
        body=json.dumps(uploaded_event).encode(),
        properties=pika.BasicProperties(message_id="e-1", delivery_mode=2),
    )
    attempts = []

    def always_fails(event, delivery):
        attempts.append(delivery.attempt)
        raise RuntimeError("model server down")

    # Attempt 1: fails, so a copy waits in the 1 s queue; the main queue is now empty.
    on_message(channel, *get(channel, "t.ingest"), process=always_fails, policy=policy)
    assert channel.basic_get("t.ingest")[0] is None
    started = time.monotonic()

    # The TTL dead-letters it back to the main queue: attempt 2 (the last of 2).
    method, props, body = get(channel, "t.ingest")
    assert time.monotonic() - started >= 0.5  # it really waited
    assert props.headers[ATTEMPT_HEADER] == 2 and props.message_id == "e-1"
    on_message(channel, method, props, body, process=always_fails, policy=policy)

    # Out of attempts: parked in the DLQ with the reason.
    _, props, _ = get(channel, policy.dead_letter_queue)
    assert props.headers["x-docmind-reason"] == "retries-exhausted"
    assert attempts == [1, 2]


def test_replay_moves_dlq_messages_back_with_a_fresh_attempt_count(channel, topology):
    from ingestion_worker.replay_dlq import replay

    settings, policy = topology
    for n in range(2):
        channel.basic_publish(
            exchange="",
            routing_key=policy.dead_letter_queue,
            body=b'{"n": %d}' % n,
            properties=pika.BasicProperties(
                message_id=f"m-{n}",
                headers={ATTEMPT_HEADER: 2, "x-docmind-reason": "retries-exhausted", "x": "kept"},
            ),
        )

    listed = replay(channel, settings, limit=None, dry_run=True)
    assert [m["message_id"] for m in listed] == ["m-0", "m-1"]
    channel.basic_recover(requeue=True)  # a dry run acks nothing: hand them back

    replayed = replay(channel, settings, limit=1, dry_run=False)

    assert [m["message_id"] for m in replayed] == ["m-0"]
    _, props, body = get(channel, "t.ingest")
    assert (props.message_id, body) == ("m-0", b'{"n": 0}')
    assert props.headers == {"x": "kept"}  # failure headers gone, attempt count reset
    assert get(channel, policy.dead_letter_queue)[1].message_id == "m-1"  # the rest wait
