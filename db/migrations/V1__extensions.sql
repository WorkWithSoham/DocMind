-- pgvector adds the `vector` column type and distance operators (<=>, <->, <#>)
-- used for semantic search over chunk embeddings.
CREATE EXTENSION IF NOT EXISTS vector;
