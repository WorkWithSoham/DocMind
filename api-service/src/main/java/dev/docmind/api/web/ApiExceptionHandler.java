package dev.docmind.api.web;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;

import dev.docmind.api.service.DocumentNotFoundException;
import dev.docmind.api.service.EmptyFileException;
import dev.docmind.api.service.UnsupportedFileTypeException;

/**
 * Maps exceptions to HTTP statuses and the {@link ApiError} body in one place, so the
 * service layer throws domain exceptions and never needs to know about HTTP.
 *
 * <p>Covers the document endpoints' known failures for now; a catch-all and the
 * correlation id come with the error-format step.
 */
@RestControllerAdvice
class ApiExceptionHandler {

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

	private static ResponseEntity<ApiError> error(HttpStatus status, String code, String message) {
		return ResponseEntity.status(status).body(new ApiError(code, message));
	}

}
