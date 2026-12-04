package dev.docmind.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.AmqpAdmin;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.transaction.support.TransactionTemplate;

import dev.docmind.api.service.DocumentUploadService;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * End to end inside api-service: HTTP upload, then the row in a real Postgres, then the
 * {@code document.uploaded} message on a real RabbitMQ. A throwaway queue is bound to the
 * exchange the same way the ingestion worker will bind its own.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class DocumentUploadFlowTests {

	private static final long RECEIVE_TIMEOUT_MS = 5_000;

	/** Long enough to be confident nothing is coming, short enough to keep the suite fast. */
	private static final long NOTHING_EXPECTED_TIMEOUT_MS = 1_000;

	@Autowired
	MockMvc mvc;

	@Autowired
	JdbcTemplate jdbc;

	@Autowired
	RabbitTemplate rabbit;

	@Autowired
	AmqpAdmin admin;

	@Autowired
	TopicExchange eventsExchange;

	@Autowired
	JsonMapper json;

	@Autowired
	DocumentUploadService uploads;

	@Autowired
	TransactionTemplate transactions;

	Queue queue;

	@BeforeEach
	void bindTestQueue() {
		// Not AnonymousQueue: that is auto-delete, so the broker drops it as soon as the first
		// receive() stops consuming, and a second receive() fails with 404 NOT_FOUND.
		queue = new Queue("test.document-uploaded." + UUID.randomUUID(), false, false, false);
		admin.declareQueue(queue);
		admin.declareBinding(BindingBuilder.bind(queue).to(eventsExchange).with("document.uploaded"));
	}

	@AfterEach
	void deleteTestQueue() {
		admin.deleteQueue(queue.getName());
	}

	/** Unique bytes per test, so the sha256 dedupe never links tests sharing this database. */
	private static MockMultipartFile uniquePdf() {
		return new MockMultipartFile("file", "report.pdf", "application/pdf",
				("%PDF-1.4 " + UUID.randomUUID()).getBytes(StandardCharsets.UTF_8));
	}

	private JsonNode upload(MockMultipartFile file, int expectedStatus) throws Exception {
		String body = mvc.perform(multipart("/api/v1/documents").file(file))
			.andExpect(status().is(expectedStatus))
			.andReturn()
			.getResponse()
			.getContentAsString();
		return json.readTree(body);
	}

	@Test
	void newUploadIsCommittedAndAnnounced() throws Exception {
		JsonNode doc = upload(uniquePdf(), 201);
		String id = doc.get("id").asString();

		assertThat(jdbc.queryForObject("select status from documents where id = ?::uuid", String.class, id))
			.isEqualTo("UPLOADED");

		Message message = rabbit.receive(queue.getName(), RECEIVE_TIMEOUT_MS);
		assertThat(message).as("document.uploaded message").isNotNull();

		JsonNode event = json.readTree(message.getBody());
		assertThat(event.get("document_id").asString()).isEqualTo(id);
		assertThat(event.get("sha256").asString()).isEqualTo(doc.get("sha256").asString());
		assertThat(event.get("content_type").asString()).isEqualTo("application/pdf");
		assertThat(event.get("storage_uri").asString()).startsWith("file:").endsWith(id + ".pdf");
		assertThat(event.get("occurred_at").asString()).isNotBlank();

		var props = message.getMessageProperties();
		assertThat(props.getContentType()).isEqualTo("application/json");
		assertThat(props.getMessageId()).isEqualTo(event.get("event_id").asString());
		assertThat(props.getReceivedDeliveryMode()).isEqualTo(MessageDeliveryMode.PERSISTENT);
		// No Java type hints leak to the Python consumer.
		assertThat(props.getHeaders()).doesNotContainKey("__TypeId__");
	}

	@Test
	void duplicateUploadPublishesNothing() throws Exception {
		MockMultipartFile file = uniquePdf();
		upload(file, 201);
		assertThat(rabbit.receive(queue.getName(), RECEIVE_TIMEOUT_MS)).isNotNull();

		upload(file, 200);

		assertThat(rabbit.receive(queue.getName(), NOTHING_EXPECTED_TIMEOUT_MS)).isNull();
	}

	@Test
	void rolledBackInsertIsNeverAnnounced() {
		byte[] bytes = ("%PDF-1.4 " + UUID.randomUUID()).getBytes(StandardCharsets.UTF_8);

		// The service's transaction joins this outer one, which then rolls back. The event was
		// raised, but AFTER_COMMIT listeners only run on commit, so nothing may be published.
		UUID id = transactions.execute(tx -> {
			UUID inserted = uploads.upload("r.pdf", "application/pdf", new ByteArrayInputStream(bytes))
				.document()
				.getId();
			tx.setRollbackOnly();
			return inserted;
		});

		assertThat(jdbc.queryForObject("select count(*) from documents where id = ?", Integer.class, id))
			.isZero();
		assertThat(rabbit.receive(queue.getName(), NOTHING_EXPECTED_TIMEOUT_MS)).isNull();
	}

}
