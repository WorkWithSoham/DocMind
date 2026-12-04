package dev.docmind.api.storage;

import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.util.UUID;

/**
 * Where uploaded file bytes live: the seam between the app and its blob store.
 *
 * <p>Locally this is a directory on a shared Docker volume; on AWS it would be S3. Callers
 * only see a {@link URI} whose scheme names the backend ({@code file://}, {@code s3://}),
 * which is what gets stored in {@code documents.storage_uri} and sent to the worker.
 *
 * <p>Implementations only move bytes. Hashing and validation belong to the caller, so
 * every backend gets them identically and none has to reimplement them.
 */
public interface FileStorage {

	/**
	 * Streams {@code content} into storage under a name derived from {@code documentId},
	 * never from the user's filename (which could contain {@code ../} path traversal).
	 *
	 * <p>The write is all-or-nothing: if it fails part-way, nothing is visible at the
	 * returned location, so the worker can never read a truncated file.
	 *
	 * @param extension lowercase alphanumeric file extension without the dot, e.g. {@code pdf}
	 * @return where the bytes were stored and how many were written
	 */
	StoredFile store(UUID documentId, String extension, InputStream content) throws IOException;

	/**
	 * Removes a stored file; a no-op if it is already gone. Used to clean up after a failed
	 * upload (e.g. the DB insert failed, or the file turned out to be a duplicate).
	 */
	void delete(URI uri) throws IOException;

	/** Result of {@link #store}: the location to persist, plus the byte count actually written. */
	record StoredFile(URI uri, long sizeBytes) {
	}

}
