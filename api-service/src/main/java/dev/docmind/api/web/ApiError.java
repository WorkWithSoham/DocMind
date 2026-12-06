package dev.docmind.api.web;

/**
 * Error body for every API failure. {@code code} is stable and machine-readable (clients
 * branch on it); {@code message} is for humans and may change; {@code correlation_id}
 * matches the response header and the log lines, so a user reporting an error gives
 * support everything needed to find what happened.
 */
public record ApiError(String code, String message, String correlationId) {

	/** Builds an error for the current request, picking up its correlation id. */
	public static ApiError of(String code, String message) {
		return new ApiError(code, message, CorrelationId.current());
	}

}
