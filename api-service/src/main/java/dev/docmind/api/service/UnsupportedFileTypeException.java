package dev.docmind.api.service;

/**
 * The upload's content type is not one the ingestion worker can parse. Rejected before any
 * bytes are stored, so an unusable file never reaches the queue. Maps to HTTP 415.
 */
public class UnsupportedFileTypeException extends RuntimeException {

	public UnsupportedFileTypeException(String contentType) {
		super("Unsupported file type: " + contentType);
	}

}
