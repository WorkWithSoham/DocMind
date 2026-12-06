"""Failure categories that decide what happens to a message."""


class PermanentIngestionError(Exception):
    """Retrying cannot fix this: the file is corrupt, unreadable, has no text, or is an
    unsupported type. The consumer gives up on the message immediately (and in Week 2 sends
    it to the dead-letter queue) instead of burning retries. Anything NOT of this type is
    assumed transient (database or LLM server briefly down) and worth retrying.
    """
