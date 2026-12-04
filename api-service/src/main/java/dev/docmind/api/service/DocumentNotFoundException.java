package dev.docmind.api.service;

import java.util.UUID;

/** No document has this id. Maps to HTTP 404. */
public class DocumentNotFoundException extends RuntimeException {

	public DocumentNotFoundException(UUID id) {
		super("Document not found: " + id);
	}

}
