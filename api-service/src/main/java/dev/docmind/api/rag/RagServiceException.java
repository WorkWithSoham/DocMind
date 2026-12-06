package dev.docmind.api.rag;

import org.springframework.http.HttpStatus;

/**
 * rag-service could not produce an answer. Carries the HTTP status and error code to show
 * the client, already translated from "what happened between the services" into "what the
 * client should do" (see {@link RagClient}).
 */
public class RagServiceException extends RuntimeException {

	private final HttpStatus status;

	private final String code;

	public RagServiceException(HttpStatus status, String code, String message) {
		super(message);
		this.status = status;
		this.code = code;
	}

	public RagServiceException(HttpStatus status, String code, String message, Throwable cause) {
		super(message, cause);
		this.status = status;
		this.code = code;
	}

	public HttpStatus getStatus() {
		return status;
	}

	public String getCode() {
		return code;
	}

}
