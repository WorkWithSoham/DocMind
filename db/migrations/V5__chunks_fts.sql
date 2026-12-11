-- Full-text search over chunks: the keyword half of hybrid retrieval.
--
-- A GENERATED column: Postgres computes the tsvector from `content` on every insert or
-- update, so the worker needs no change and the two can never drift apart. STORED (the
-- only kind Postgres has) costs disk but makes it indexable.
--
-- 'english' config: lowercases, drops stopwords ("the", "of") and stems ("rates" ->
-- "rate", "mileage" -> "mileag"), so a question and a passage match on word roots.
-- Exact strings such as "2106" or "problem+json" still survive as tokens, which is
-- precisely what embeddings tend to blur and why keyword search is worth adding.
ALTER TABLE chunks
    ADD COLUMN content_tsv tsvector
        GENERATED ALWAYS AS (to_tsvector('english', content)) STORED;

-- GIN = "generalized inverted index": lexeme -> chunks containing it, the same structure as
-- a search engine's posting lists. Makes `content_tsv @@ query` an index lookup instead of
-- re-parsing every chunk. (The vector index stays deferred to Week 3, to be measured.)
CREATE INDEX chunks_content_tsv_idx ON chunks USING gin (content_tsv);
