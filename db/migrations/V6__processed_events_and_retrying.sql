-- Reliable ingestion (Week 2.5).

-- 1. Idempotent consumer. Delivery is at-least-once: the broker may hand the worker the
--    same message twice (redelivery after a crash, a retry racing a slow attempt). The
--    worker inserts the event's id here IN THE SAME TRANSACTION that swaps the chunks, so
--    "chunks written" and "event recorded" commit together or not at all. A second
--    delivery finds its event_id and is skipped: the effect happens exactly once.
--    Keyed by event, not by document: a NEW event for an indexed document (a re-index with
--    different chunking) is real work and must not be skipped.
CREATE TABLE processed_events (
    event_id     uuid        PRIMARY KEY,
    document_id  uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    processed_at timestamptz NOT NULL DEFAULT now()
);

-- 2. RETRYING: an attempt failed with a transient error and a retry is scheduled. Without
--    it, a document would show FAILED during the backoff and clients would give up on a
--    document that is about to succeed. FAILED now means "gave up".
ALTER TABLE documents DROP CONSTRAINT documents_status_check;
ALTER TABLE documents ADD CONSTRAINT documents_status_check
    CHECK (status IN ('UPLOADED', 'PROCESSING', 'RETRYING', 'INDEXED', 'FAILED'));

ALTER TABLE ingestion_events DROP CONSTRAINT ingestion_events_status_check;
ALTER TABLE ingestion_events ADD CONSTRAINT ingestion_events_status_check
    CHECK (status IN ('UPLOADED', 'PROCESSING', 'RETRYING', 'INDEXED', 'FAILED'));
