package dev.docmind.api.rag;

import java.net.SocketTimeoutException;
import java.net.http.HttpConnectTimeoutException;
import java.net.http.HttpTimeoutException;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

/**
 * Calls rag-service's {@code POST /api/v1/ask}. api-service is the only public entry point,
 * so clients see one host, one error format and one place for auth and rate limits later.
 *
 * <p>The interesting part is error translation. rag-service's statuses describe its own
 * situation; ours must tell the client what to do:
 * <ul>
 * <li>rag-service 4xx: the client's mistake, passed through with its code.</li>
 * <li>rag-service 503 (model or database down): passed through; the client should retry later.</li>
 * <li>rag-service other 5xx: {@code 502 RAG_SERVICE_ERROR}, a gateway saying "the service
 * behind me failed".</li>
 * <li>rag-service unreachable: {@code 503 RAG_SERVICE_UNAVAILABLE}; no answer in time:
 * {@code 504 RAG_SERVICE_TIMEOUT}.</li>
 * </ul>
 */
public class RagClient {

	private static final Logger log = LoggerFactory.getLogger(RagClient.class);

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private final RestClient http;

	public RagClient(RestClient http) {
		this.http = http;
	}

	/** Asks rag-service a question; blocks until the full answer arrives (streaming is Week 3). */
	public AskResponse ask(AskRequest request) {
		try {
			return http.post()
				.uri("/api/v1/ask")
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.APPLICATION_JSON)
				.body(request)
				.retrieve()
				.onStatus(HttpStatusCode::isError, (req, res) -> {
					throw translate(res.getStatusCode(), res.getBody().readAllBytes());
				})
				.body(AskResponse.class);
		}
		catch (ResourceAccessException e) {
			// Connection refused, DNS failure, or no response within the read timeout.
			if (isTimeout(e)) {
				log.error("rag-service did not answer in time", e);
				throw new RagServiceException(HttpStatus.GATEWAY_TIMEOUT, "RAG_SERVICE_TIMEOUT",
						"The question service did not answer in time", e);
			}
			log.error("rag-service is unreachable", e);
			throw new RagServiceException(HttpStatus.SERVICE_UNAVAILABLE, "RAG_SERVICE_UNAVAILABLE",
					"The question service is not reachable", e);
		}
	}

	static RagServiceException translate(HttpStatusCode status, byte[] body) {
		UpstreamError upstream = parse(body);
		if (status.is4xxClientError() || status.value() == HttpStatus.SERVICE_UNAVAILABLE.value()) {
			HttpStatus passThrough = HttpStatus.valueOf(status.value());
			String code = upstream.code() != null ? upstream.code() : "HTTP_" + status.value();
			String message = upstream.message() != null ? upstream.message() : passThrough.getReasonPhrase();
			log.warn("rag-service rejected the question: {} {}", status.value(), code);
			return new RagServiceException(passThrough, code, message);
		}
		log.error("rag-service failed: {} {}", status.value(), upstream.code());
		return new RagServiceException(HttpStatus.BAD_GATEWAY, "RAG_SERVICE_ERROR",
				"The question service failed to answer");
	}

	private static UpstreamError parse(byte[] body) {
		try {
			return JSON.readValue(body, UpstreamError.class);
		}
		catch (JacksonException e) {
			return new UpstreamError(null, null); // not our JSON (e.g. a proxy's HTML page)
		}
	}

	/**
	 * True only if rag-service accepted the connection but didn't answer in time. A connect
	 * timeout means it is down or unreachable (503), even though the JDK models
	 * {@link HttpConnectTimeoutException} as a kind of {@link HttpTimeoutException}.
	 */
	private static boolean isTimeout(Throwable e) {
		for (Throwable t = e; t != null; t = t.getCause()) {
			if (t instanceof HttpConnectTimeoutException) {
				return false;
			}
			if (t instanceof HttpTimeoutException || t instanceof SocketTimeoutException) {
				return true;
			}
		}
		return false;
	}

	/** rag-service's {code, message} error body; any extra fields (e.g. details) are ignored. */
	@JsonIgnoreProperties(ignoreUnknown = true)
	record UpstreamError(String code, String message) {
	}

}
