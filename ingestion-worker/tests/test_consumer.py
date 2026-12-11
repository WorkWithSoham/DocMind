"""on_message's settlement decisions, with a mock channel (no broker)."""

import json
from unittest.mock import Mock

import pytest
from pika.spec import Basic, BasicProperties

from ingestion_worker.consumer import ATTEMPT_HEADER, RetryPolicy, on_message
from ingestion_worker.delivery import Delivery
from ingestion_worker.errors import PermanentIngestionError

TAG = 42
POLICY = RetryPolicy(retry_queues=("q.retry.5s", "q.retry.30s"), dead_letter_queue="q.dlq")


def deliver(body: bytes, process, attempt: int | None = None, policy=POLICY) -> Mock:
    channel = Mock()
    headers = {ATTEMPT_HEADER: attempt} if attempt else None
    props = BasicProperties(message_id="m-1", content_type="application/json", headers=headers)
    on_message(
        channel, Basic.Deliver(delivery_tag=TAG), props, body, process=process, policy=policy
    )
    return channel


def published(channel: Mock) -> tuple[str, dict]:
    """(queue, headers) of the single republished copy."""
    channel.basic_publish.assert_called_once()
    kwargs = channel.basic_publish.call_args.kwargs
    assert kwargs["exchange"] == "" and kwargs["mandatory"] is True
    assert kwargs["properties"].message_id == "m-1"  # identity survives the republish
    return kwargs["routing_key"], kwargs["properties"].headers


def failing(exc: Exception):
    def process(event, context):
        raise exc

    return process


@pytest.fixture
def body(uploaded_event) -> bytes:
    return json.dumps(uploaded_event).encode()


def test_success_is_acked_and_handler_learns_its_attempt(body):
    seen = []

    channel = deliver(body, lambda e, ctx: seen.append(ctx) or {"status": "OK"}, attempt=2)

    channel.basic_ack.assert_called_once_with(TAG)
    channel.basic_publish.assert_not_called()
    assert seen == [Delivery(attempt=2, max_attempts=3)]


def test_first_delivery_without_header_is_attempt_one(body):
    seen = []

    deliver(body, lambda e, ctx: seen.append(ctx) or {})

    assert seen[0].attempt == 1


def test_transient_failure_goes_to_the_first_wait_queue_with_attempt_two(body):
    channel = deliver(body, failing(RuntimeError("LM Studio down")))

    assert published(channel) == ("q.retry.5s", {ATTEMPT_HEADER: 2})
    channel.basic_ack.assert_called_once_with(TAG)


def test_each_retry_waits_in_the_next_queue(body):
    channel = deliver(body, failing(RuntimeError("still down")), attempt=2)

    assert published(channel) == ("q.retry.30s", {ATTEMPT_HEADER: 3})


def test_exhausted_retries_are_dead_lettered_with_the_reason(body):
    channel = deliver(body, failing(RuntimeError("down for good")), attempt=3)

    queue, headers = published(channel)
    assert queue == "q.dlq"
    assert headers["x-docmind-reason"] == "retries-exhausted"
    assert headers["x-docmind-error"] == "RuntimeError: down for good"
    assert headers[ATTEMPT_HEADER] == 3  # history kept
    channel.basic_ack.assert_called_once_with(TAG)


def test_permanent_failure_skips_retries(body):
    channel = deliver(body, failing(PermanentIngestionError("no text")))

    queue, headers = published(channel)
    assert (queue, headers["x-docmind-reason"]) == ("q.dlq", "permanent")


def test_invalid_json_is_dead_lettered_without_calling_the_handler():
    process = Mock()

    channel = deliver(b"{not json", process)

    process.assert_not_called()
    queue, headers = published(channel)
    assert (queue, headers["x-docmind-reason"]) == ("q.dlq", "malformed")


def test_contract_violation_is_dead_lettered():
    from ingestion_worker.handler import handler

    channel = deliver(json.dumps({"document_id": "x"}).encode(), handler)

    assert published(channel)[1]["x-docmind-reason"] == "malformed"


def test_failed_publish_leaves_the_original_unacked(body):
    channel = Mock()
    channel.basic_publish.side_effect = RuntimeError("broker gone")

    with pytest.raises(RuntimeError, match="broker gone"):
        on_message(
            channel,
            Basic.Deliver(delivery_tag=TAG),
            BasicProperties(message_id="m-1"),
            body,
            process=failing(RuntimeError("x")),
            policy=POLICY,
        )

    channel.basic_ack.assert_not_called()  # the broker will redeliver it


def test_without_a_policy_failures_are_rejected(body):
    channel = deliver(body, failing(RuntimeError("x")), policy=RetryPolicy((), ""))

    channel.basic_reject.assert_called_once_with(TAG, requeue=False)
