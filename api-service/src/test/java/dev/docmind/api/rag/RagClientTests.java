package dev.docmind.api.rag;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withException;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import java.net.ConnectException;
import java.net.http.HttpConnectTimeoutException;
import java.net.http.HttpTimeoutException;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import dev.docmind.api.web.CorrelationId;

/**
 * RagClient against a scripted rag-service ({@link MockRestServiceServer} replaces the HTTP
 * layer): checks the wire format we send and how every kind of failure is translated.
 */
class RagClientTests {

	private static final String ASK_URL = "http://rag/api/v1/ask";

	MockRestServiceServer rag;

	RagClient client;

	@BeforeEach
	void setUp() {
		RestClient.Builder builder = RestClient.builder()
			.baseUrl("http://rag")
			.requestInterceptor(RagClientConfiguration.forwardCorrelationId());
		rag = MockRestServiceServer.bindTo(builder).build();
		client = new RagClient(builder.build());
	}

	@AfterEach
	void tearDown() {
		MDC.clear();
	}

	@Test
	void sendsSnakeCaseRequestAndReadsTheAnswer() {
		UUID doc = UUID.randomUUID();
		UUID chunk = UUID.randomUUID();
		rag.expect(requestTo(ASK_URL))
			.andExpect(method(HttpMethod.POST))
			.andExpect(content().json("""
					{"question": "Why overlap?", "top_k": 3, "document_ids": ["%s"]}""".formatted(doc)))
			.andRespond(withSuccess("""
					{"answer": "Because [1].", "citations": [{"number": 1, "document_id": "%s",
					 "filename": "a.pdf", "chunk_id": "%s", "chunk_index": 0, "page_from": 1,
					 "page_to": 2, "snippet": "Overlap...", "score": 0.8, "cited": true}]}"""
				.formatted(doc, chunk), MediaType.APPLICATION_JSON));

		AskResponse response = client.ask(new AskRequest("Why overlap?", 3, List.of(doc)));

		assertThat(response.answer()).isEqualTo("Because [1].");
		assertThat(response.citations()).singleElement().satisfies(c -> {
			assertThat(c.documentId()).isEqualTo(doc);
			assertThat(c.chunkId()).isEqualTo(chunk);
			assertThat(c.pageTo()).isEqualTo(2);
			assertThat(c.cited()).isTrue();
		});
		rag.verify();
	}

	@Test
	void forwardsTheCorrelationId() {
		MDC.put(CorrelationId.MDC_KEY, "req-42");
		rag.expect(requestTo(ASK_URL))
			.andExpect(header(CorrelationId.HEADER, "req-42"))
			.andRespond(withSuccess("{\"answer\": \"x\", \"citations\": []}", MediaType.APPLICATION_JSON));

		client.ask(new AskRequest("q", null, null));

		rag.verify();
	}

	@Test
	void modelOutageIsPassedThroughAs503WithItsCode() {
		rag.expect(requestTo(ASK_URL))
			.andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE).contentType(MediaType.APPLICATION_JSON)
				.body("{\"code\": \"MODEL_UNAVAILABLE\", \"message\": \"LM down\"}"));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
				assertThat(e.getCode()).isEqualTo("MODEL_UNAVAILABLE");
				assertThat(e.getMessage()).isEqualTo("LM down");
			});
	}

	@Test
	void clientErrorIsPassedThroughEvenWithExtraFields() {
		rag.expect(requestTo(ASK_URL))
			.andRespond(withStatus(HttpStatus.UNPROCESSABLE_CONTENT).contentType(MediaType.APPLICATION_JSON)
				.body("{\"code\": \"VALIDATION_ERROR\", \"message\": \"bad\", \"details\": [{}]}"));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.UNPROCESSABLE_CONTENT);
				assertThat(e.getCode()).isEqualTo("VALIDATION_ERROR");
			});
	}

	@Test
	void internalErrorBecomes502() {
		rag.expect(requestTo(ASK_URL)).andRespond(withStatus(HttpStatus.INTERNAL_SERVER_ERROR).body("<html>oops"));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.BAD_GATEWAY);
				assertThat(e.getCode()).isEqualTo("RAG_SERVICE_ERROR");
			});
	}

	@Test
	void unreachableServiceBecomes503() {
		rag.expect(requestTo(ASK_URL)).andRespond(withException(new ConnectException("Connection refused")));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
				assertThat(e.getCode()).isEqualTo("RAG_SERVICE_UNAVAILABLE");
			});
	}

	@Test
	void connectTimeoutMeansUnavailableNotSlow() {
		// What a stopped container looks like: nothing accepts the connection in time.
		rag.expect(requestTo(ASK_URL)).andRespond(withException(new HttpConnectTimeoutException("connect timed out")));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
				assertThat(e.getCode()).isEqualTo("RAG_SERVICE_UNAVAILABLE");
			});
	}

	@Test
	void timeoutBecomes504() {
		rag.expect(requestTo(ASK_URL)).andRespond(withException(new HttpTimeoutException("request timed out")));

		assertThatThrownBy(() -> client.ask(new AskRequest("q", null, null)))
			.isInstanceOfSatisfying(RagServiceException.class, e -> {
				assertThat(e.getStatus()).isEqualTo(HttpStatus.GATEWAY_TIMEOUT);
				assertThat(e.getCode()).isEqualTo("RAG_SERVICE_TIMEOUT");
			});
	}

}
