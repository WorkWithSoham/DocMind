package dev.docmind.api.service;

/**
 * The upload contained zero bytes. Checked here rather than left to the
 * {@code size_bytes > 0} CHECK constraint so the client gets a clear 400, not a 500.
 */
public class EmptyFileException extends RuntimeException {

	public EmptyFileException() {
		super("Uploaded file is empty");
	}

}
