package dev.docmind.api.domain;

import java.time.Instant;
import java.util.UUID;

/**
 * In-process signal that a new document row was inserted. Raised inside the insert's
 * transaction; listeners that send it off-process must wait for the commit
 * ({@code @TransactionalEventListener(AFTER_COMMIT)}), so a rolled-back row is never announced.
 *
 * <p>Carries plain values, not the entity, so listeners can't lazily touch the database after
 * the transaction is gone.
 */
public record DocumentCreated(UUID documentId, String storageUri, String contentType, String sha256,
		Instant createdAt) {

	public static DocumentCreated of(Document doc) {
		return new DocumentCreated(doc.getId(), doc.getStorageUri(), doc.getContentType(), doc.getSha256(),
				doc.getCreatedAt());
	}

}
