package dev.docmind.api.web;

import java.util.stream.Collectors;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.ErrorResponse;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;

import dev.docmind.api.rag.RagServiceException;
import dev.docmind.api.service.DocumentNotFoundException;
import dev.docmind.api.service.EmptyFileException;
import dev.docmind.api.service.UnsupportedFileTypeException;

/**
 * Maps exceptions to HTTP statuses and the {@link ApiError} body in one place, so the
 * service layer throws domain exceptions and never needs to know about HTTP.
 *
 * <p>The catch-all at the bottom guarantees that no failure, however unexpected, leaks a
 * stack trace or a different JSON shape to the client: it always gets
 * {@code {code, message, correlation_id}}, and the details go to the log under that id.
 */
@RestControllerAdvice
class ApiExceptionHandler {

	private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);

	@ExceptionHandler
	ResponseEntity<ApiError> unsupportedType(UnsupportedFileTypeException e) {
		return error(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_FILE_TYPE", e.getMessage());
	}

	@ExceptionHandler
	ResponseEntity<ApiError> emptyFile(EmptyFileException e) {
		return error(HttpStatus.BAD_REQUEST, "EMPTY_FILE", e.getMessage());
	}

	/** Raised by the servlet container while parsing the request, before the controller runs. */
	@ExceptionHandler
	ResponseEntity<ApiError> tooLarge(MaxUploadSizeExceededException e) {
		return error(HttpStatus.CONTENT_TOO_LARGE, "FILE_TOO_LARGE", "Uploaded file exceeds the size limit");
	}

	@ExceptionHandler
	ResponseEntity<ApiError> missingFile(MissingServletRequestPartException e) {
		return error(HttpStatus.BAD_REQUEST, "MISSING_FILE", "Multipart part 'file' is required");
	}

	@ExceptionHandler
	ResponseEntity<ApiError> notFound(DocumentNotFoundException e) {
		return error(HttpStatus.NOT_FOUND, "DOCUMENT_NOT_FOUND", e.getMessage());
	}

	/** A {@code @Valid} body failed its constraints; lists every bad field at once. */
	@ExceptionHandler
	ResponseEntity<ApiError> invalidBody(MethodArgumentNotValidException e) {
		String fields = e.getBindingResult()
			.getFieldErrors()
			.stream()
			.map(f -> f.getField() + " " + f.getDefaultMessage())
			.sorted()
			.collect(Collectors.joining("; "));
		return error(HttpStatus.BAD_REQUEST, "VALIDATION_ERROR", "Request is invalid: " + fields);
	}

	/** Body is not valid JSON, or a field has the wrong type. */
	@ExceptionHandler
	ResponseEntity<ApiError> unreadableBody(HttpMessageNotReadableException e) {
		return error(HttpStatus.BAD_REQUEST, "MALFORMED_REQUEST", "Request body is not valid JSON for this endpoint");
	}

	/** e.g. {@code /documents/not-a-uuid}. */
	@ExceptionHandler
	ResponseEntity<ApiError> badParameter(MethodArgumentTypeMismatchException e) {
		return error(HttpStatus.BAD_REQUEST, "INVALID_PARAMETER", "Invalid value for '" + e.getName() + "'");
	}

	@ExceptionHandler
	ResponseEntity<ApiError> ragService(RagServiceException e) {
		return error(e.getStatus(), e.getCode(), e.getMessage());
	}

	/**
	 * Everything else. Spring's own web exceptions (unknown path, wrong method, unsupported
	 * Content-Type...) carry their proper status, so they keep it with a generic
	 * {@code HTTP_<status>} code; anything left is a bug and becomes a logged 500.
	 */
	@ExceptionHandler
	ResponseEntity<ApiError> unexpected(Exception e) {
		if (e instanceof ErrorResponse spring) {
			HttpStatusCode status = spring.getStatusCode();
			String detail = spring.getBody().getDetail();
			return error(status, "HTTP_" + status.value(), detail != null ? detail : "Request failed");
		}
		log.error("Unhandled error", e);
		return error(HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", "Unexpected error");
	}

	private static ResponseEntity<ApiError> error(HttpStatusCode status, String code, String message) {
		return ResponseEntity.status(status).body(ApiError.of(code, message));
	}

}
