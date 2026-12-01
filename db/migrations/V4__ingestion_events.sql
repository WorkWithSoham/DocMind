-- Append-only history of ingestion attempts. documents.status is the current
-- state; this table explains how it got there (retries, errors, timings).
CREATE TABLE ingestion_events (
    -- bigint identity, not uuid: rows are only ever appended, and a monotonic
    -- id gives a cheap, stable ordering.
    id          bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    status      text        NOT NULL
                CHECK (status IN ('UPLOADED', 'PROCESSING', 'INDEXED', 'FAILED')),
    attempt     int         NOT NULL DEFAULT 1 CHECK (attempt >= 1),
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Access pattern: "show the history for document X, in order".
CREATE INDEX ingestion_events_document_id_created_at_idx
    ON ingestion_events (document_id, created_at);
