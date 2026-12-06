package dev.docmind.api.web;

import java.util.UUID;
import java.util.regex.Pattern;

import org.slf4j.MDC;

/**
 * The request's correlation id: one value that ties together every log line, error body
 * and downstream call made for one client request, across api-service and rag-service.
 *
 * <p>Kept in the SLF4J {@link MDC} (a per-thread map that the JSON log layout prints on
 * every line), so code anywhere in the request can read it without passing it around.
 */
public final class CorrelationId {

	/** Header read from the client, echoed in the response and forwarded to rag-service. */
	public static final String HEADER = "X-Correlation-Id";

	/** MDC key; also the field name in the JSON logs. */
	public static final String MDC_KEY = "correlation_id";

	// A client-supplied id ends up in our logs, so only accept harmless characters:
	// anything else (newlines, quotes, huge strings) is replaced, preventing log injection.
	private static final Pattern SAFE = Pattern.compile("[A-Za-z0-9._-]{1,64}");

	private CorrelationId() {
	}

	/** Returns the client's id if it is safe to log, otherwise a fresh random one. */
	static String acceptOrGenerate(String fromClient) {
		if (fromClient != null && SAFE.matcher(fromClient).matches()) {
			return fromClient;
		}
		return UUID.randomUUID().toString();
	}

	/** The current request's id, or {@code null} outside a request (e.g. at startup). */
	public static String current() {
		return MDC.get(MDC_KEY);
	}

}
