package dev.docmind.api.web;

import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.util.UUID;

import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.support.ServletUriComponentsBuilder;

import dev.docmind.api.service.DocumentQueryService;
import dev.docmind.api.service.DocumentUploadService;
import dev.docmind.api.service.DocumentUploadService.UploadResult;

/**
 * HTTP entry point for documents. Deliberately thin: it translates between HTTP and the
 * service layer and holds no business rules, so those stay testable without a web server.
 */
@RestController
@RequestMapping("/api/v1/documents")
public class DocumentController {

	private final DocumentUploadService uploads;

	private final DocumentQueryService queries;

	public DocumentController(DocumentUploadService uploads, DocumentQueryService queries) {
		this.uploads = uploads;
		this.queries = queries;
	}

	/**
	 * Uploads a file for ingestion. Idempotent by content: {@code 201 Created} (with a
	 * {@code Location} header) for new content, {@code 200 OK} with the existing document if
	 * the same bytes were uploaded before, so a client can safely retry.
	 */
	@PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
	public ResponseEntity<DocumentResponse> upload(@RequestPart("file") MultipartFile file) throws IOException {
		UploadResult result;
		try (InputStream content = file.getInputStream()) {
			result = uploads.upload(file.getOriginalFilename(), file.getContentType(), content);
		}
		DocumentResponse body = DocumentResponse.from(result.document());
		if (!result.created()) {
			return ResponseEntity.ok(body);
		}
		URI location = ServletUriComponentsBuilder.fromCurrentRequest()
			.path("/{id}")
			.buildAndExpand(body.id())
			.toUri();
		return ResponseEntity.created(location).body(body);
	}

	/** Returns a document's metadata and ingestion status; clients poll it after uploading. */
	@GetMapping("/{id}")
	public DocumentResponse get(@PathVariable UUID id) {
		return DocumentResponse.from(queries.get(id));
	}

}
