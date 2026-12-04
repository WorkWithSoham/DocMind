package dev.docmind.api.web;

import java.time.Instant;
import java.util.UUID;

import dev.docmind.api.domain.Document;
import dev.docmind.api.domain.DocumentStatus;

/**
 * Public view of a document. A separate DTO, not the entity, so the API contract doesn't
 * change by accident when the table does, and internal fields stay internal: the
 * {@code storage_uri} is a server-side path that clients have no use for.
 */
public record DocumentResponse(UUID id, String filename, String contentType, long sizeBytes, String sha256,
		DocumentStatus status, Instant createdAt, Instant updatedAt) {

	static DocumentResponse from(Document doc) {
		return new DocumentResponse(doc.getId(), doc.getFilename(), doc.getContentType(), doc.getSizeBytes(),
				doc.getSha256(), doc.getStatus(), doc.getCreatedAt(), doc.getUpdatedAt());
	}

}
