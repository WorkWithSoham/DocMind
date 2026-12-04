package dev.docmind.api.web;

/**
 * Error body for every API failure. {@code code} is stable and machine-readable (clients
 * branch on it); {@code message} is for humans and may change. A {@code correlation_id}
 * field joins this once the correlation-ID filter exists.
 */
public record ApiError(String code, String message) {
}
