-- One row per uploaded file. Written by api-service on upload; the worker
-- advances `status` as ingestion progresses.

-- Shared trigger function: keeps updated_at correct no matter which service
-- (Java or Python) performs the UPDATE.
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE documents (
    id           uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    filename     text        NOT NULL,
    content_type text        NOT NULL,
    size_bytes   bigint      NOT NULL CHECK (size_bytes > 0),
    -- Hex SHA-256 of the file bytes; UNIQUE dedupes identical re-uploads.
    sha256       char(64)    NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    -- Where the bytes live (file:///... today, s3://... later). The S3 seam.
    storage_uri  text        NOT NULL,
    -- text + CHECK instead of a Postgres ENUM: adding a state is a one-line migration.
    status       text        NOT NULL DEFAULT 'UPLOADED'
                 CHECK (status IN ('UPLOADED', 'PROCESSING', 'INDEXED', 'FAILED')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER documents_set_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
