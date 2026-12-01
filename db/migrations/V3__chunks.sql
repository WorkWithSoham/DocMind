-- Retrieval units produced by the ingestion worker: text + its embedding +
-- page range (for citations).
CREATE TABLE chunks (
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    -- Deleting a document removes its chunks; no orphans to clean up.
    document_id uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    chunk_index int         NOT NULL CHECK (chunk_index >= 0),
    content     text        NOT NULL,
    token_count int         NOT NULL CHECK (token_count > 0),
    page_from   int         NOT NULL CHECK (page_from >= 1),
    page_to     int         NOT NULL,
    -- 768 = nomic-embed-text-v1.5 output size. Changing embedding models means
    -- a new migration AND re-embedding every chunk.
    embedding   vector(768) NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (page_to >= page_from),
    -- Natural key of a chunk. Makes re-ingestion idempotent (upsert/replace target)
    -- and, as a side effect, indexes lookups by document_id.
    UNIQUE (document_id, chunk_index)
);
-- Vector (HNSW/IVFFlat) and full-text indexes are deliberately deferred to
-- Phase 3, so their effect can be measured with EXPLAIN ANALYZE.
