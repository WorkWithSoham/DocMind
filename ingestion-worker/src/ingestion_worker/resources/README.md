# Bundled resources

`nomic-embed-text-v1.5.tokenizer.json` is the tokenizer of the embedding model
(BERT WordPiece, lowercase, 30,522-token vocab), downloaded from
`https://huggingface.co/nomic-ai/nomic-embed-text-v1.5/resolve/main/tokenizer.json`
(Apache-2.0).

It is committed so token counts in the chunker match what the embedding model sees,
and so tests and CI run offline with no Hugging Face download. If `EMBED_MODEL`
changes, replace this file (and the `vector(768)` column) together.
