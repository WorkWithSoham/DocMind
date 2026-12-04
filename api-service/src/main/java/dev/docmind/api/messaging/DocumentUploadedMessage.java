package dev.docmind.api.messaging;

import java.time.Instant;
import java.util.UUID;

import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/**
 * Wire format of the {@code document.uploaded} event; must match
 * {@code docs/events/document.uploaded.json}, which the Python worker codes against.
 *
 * <p>Naming is pinned on the record rather than inherited from global Jackson config, so a
 * change to the REST API's JSON style can never silently break the event contract.
 */
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record DocumentUploadedMessage(UUID eventId, UUID documentId, String storageUri, String contentType,
		String sha256, Instant occurredAt) {
}
