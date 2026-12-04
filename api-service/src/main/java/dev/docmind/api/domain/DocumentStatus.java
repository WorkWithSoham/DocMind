package dev.docmind.api.domain;

/**
 * Lifecycle of a document through ingestion.
 *
 * <p>Must stay in sync with the CHECK constraint on {@code documents.status}
 * (V2__documents.sql). Stored by name, so constants may be reordered safely but
 * never renamed without a migration.
 */
public enum DocumentStatus {
	/** File stored and metadata written; waiting for the ingestion worker. */
	UPLOADED,
	/** Worker has picked it up and is parsing, chunking and embedding. */
	PROCESSING,
	/** Chunks and embeddings written; the document is searchable. */
	INDEXED,
	/** Ingestion gave up; see ingestion_events for the error. */
	FAILED
}
