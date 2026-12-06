import json
from unittest.mock import Mock

from pika.spec import Basic, BasicProperties

from ingestion_worker.consumer import on_message

TAG = 42


def _deliver(body: bytes, process) -> Mock:
    channel = Mock()
    method = Basic.Deliver(delivery_tag=TAG, redelivered=False)
    on_message(channel, method, BasicProperties(message_id="m-1"), body, process=process)
    return channel


def test_successful_handling_is_acked(uploaded_event):
    channel = _deliver(json.dumps(uploaded_event).encode(), lambda e, c: {"status": "OK"})

    channel.basic_ack.assert_called_once_with(TAG)
    channel.basic_reject.assert_not_called()


def test_invalid_json_is_rejected_without_requeue():
    process = Mock()

    channel = _deliver(b"{not json", process)

    process.assert_not_called()
    channel.basic_reject.assert_called_once_with(TAG, requeue=False)
    channel.basic_ack.assert_not_called()


def test_contract_violation_is_rejected_without_requeue():
    from ingestion_worker.handler import handler

    channel = _deliver(json.dumps({"document_id": "x"}).encode(), handler)

    channel.basic_reject.assert_called_once_with(TAG, requeue=False)
    channel.basic_ack.assert_not_called()


def test_handler_crash_is_rejected_not_acked(uploaded_event):
    def boom(event, context):
        raise RuntimeError("db down")

    channel = _deliver(json.dumps(uploaded_event).encode(), boom)

    channel.basic_reject.assert_called_once_with(TAG, requeue=False)
    channel.basic_ack.assert_not_called()


def test_permanent_failure_is_rejected_without_requeue(uploaded_event):
    from ingestion_worker.errors import PermanentIngestionError

    def corrupt(event, context):
        raise PermanentIngestionError("no text")

    channel = _deliver(json.dumps(uploaded_event).encode(), corrupt)

    channel.basic_reject.assert_called_once_with(TAG, requeue=False)
    channel.basic_ack.assert_not_called()
