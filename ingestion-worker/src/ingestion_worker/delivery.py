"""What the handler knows about the delivery it is processing."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Delivery:
    """Attempt number of this delivery, passed to ``handler`` as its ``context``.

    The handler needs it for one decision: after a transient failure, is a retry coming
    (status RETRYING) or was this the last attempt (FAILED)? It mirrors what AWS gives a
    Lambda behind SQS (``ApproximateReceiveCount`` against the queue's ``maxReceiveCount``),
    so the handler stays Lambda-shaped. The default, one attempt of one, means "no retries":
    any failure is final.
    """

    attempt: int = 1
    max_attempts: int = 1

    @property
    def is_last(self) -> bool:
        return self.attempt >= self.max_attempts
