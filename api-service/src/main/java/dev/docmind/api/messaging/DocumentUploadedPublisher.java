package dev.docmind.api.messaging;

import java.time.Instant;
import java.util.Date;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.AmqpException;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageBuilder;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import dev.docmind.api.domain.DocumentCreated;
import tools.jackson.databind.json.JsonMapper;

/**
 * Announces new documents on RabbitMQ so the ingestion worker can pick them up.
 *
 * <p><b>Why after commit.</b> Publishing before the commit could announce a row that then
 * rolls back: the worker would look for a document that doesn't exist.
 *
 * <p><b>The gap that remains (dual write).</b> The commit and the publish are two systems
 * and can't be atomic. If the process dies, or the broker is down, between them, the row
 * stays {@code UPLOADED} and no event is ever sent. That failure is logged loudly here.
 * The standard fix is a transactional outbox: insert the event into an outbox table in the
 * same transaction as the row, and have a relay publish from that table.
 */
@Component
class DocumentUploadedPublisher {

	private static final Logger log = LoggerFactory.getLogger(DocumentUploadedPublisher.class);

	private final RabbitTemplate rabbit;

	private final JsonMapper json;

	DocumentUploadedPublisher(RabbitTemplate rabbit, JsonMapper json) {
		this.rabbit = rabbit;
		this.json = json;
	}

	/** Runs on the request thread once the insert has committed. */
	@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
	void onDocumentCreated(DocumentCreated created) {
		Instant occurredAt = created.createdAt() != null ? created.createdAt() : Instant.now();
		var payload = new DocumentUploadedMessage(UUID.randomUUID(), created.documentId(), created.storageUri(),
				created.contentType(), created.sha256(), occurredAt);
		try {
			rabbit.send(MessagingConfiguration.EVENTS_EXCHANGE, MessagingConfiguration.DOCUMENT_UPLOADED,
					toMessage(payload));
			log.info("Published {} event {} for document {}", MessagingConfiguration.DOCUMENT_UPLOADED,
					payload.eventId(), payload.documentId());
		}
		catch (AmqpException e) {
			// The row is already committed, so there is nothing to roll back and the client
			// still gets its 201. Logged at ERROR so the stranded document can be found.
			log.error("Failed to publish {} for document {}; it will stay UPLOADED until re-published",
					MessagingConfiguration.DOCUMENT_UPLOADED, payload.documentId(), e);
		}
	}

	/**
	 * Builds the AMQP message by hand rather than through a message converter, so the only
	 * metadata on the wire is standard AMQP properties a Python consumer understands (no
	 * Java class-name {@code __TypeId__} header).
	 */
	private Message toMessage(DocumentUploadedMessage payload) {
		return MessageBuilder.withBody(json.writeValueAsBytes(payload))
			.setContentType(MessageProperties.CONTENT_TYPE_JSON)
			.setContentEncoding("utf-8")
			.setMessageId(payload.eventId().toString())
			.setType(MessagingConfiguration.DOCUMENT_UPLOADED)
			.setTimestamp(Date.from(payload.occurredAt()))
			// Persistent: written to disk by the broker, so it survives a broker restart once queued.
			.setDeliveryMode(MessageDeliveryMode.PERSISTENT)
			.build();
	}

}
