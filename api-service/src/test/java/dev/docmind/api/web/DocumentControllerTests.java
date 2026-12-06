package dev.docmind.api.web;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import dev.docmind.api.domain.Document;
import dev.docmind.api.service.DocumentNotFoundException;
import dev.docmind.api.service.DocumentQueryService;
import dev.docmind.api.service.DocumentUploadService;
import dev.docmind.api.service.DocumentUploadService.UploadResult;
import dev.docmind.api.service.EmptyFileException;
import dev.docmind.api.service.UnsupportedFileTypeException;

/**
 * Web slice test: only MVC infrastructure, this controller and the exception handler start;
 * services are mocks. Checks the HTTP contract (statuses, headers, JSON shape), not the
 * upload logic, which DocumentUploadServiceTests covers.
 *
 * <p>MockMvc does not run the servlet container's multipart parser, so the real size limit
 * (413) is not exercised here; that needs a running server.
 */
@WebMvcTest(DocumentController.class)
class DocumentControllerTests {

	private static final String PDF = "application/pdf";

	@Autowired
	MockMvc mvc;

	@MockitoBean
	DocumentUploadService uploads;

	@MockitoBean
	DocumentQueryService queries;

	private static Document document() {
		UUID id = UUID.randomUUID();
		return new Document(id, "report.pdf", PDF, 5, "a".repeat(64), "file:///data/files/" + id + ".pdf");
	}

	private static MockMultipartFile pdfPart() {
		return new MockMultipartFile("file", "report.pdf", PDF, "hello".getBytes());
	}

	@Test
	void newUploadReturns201WithLocationAndSnakeCaseBody() throws Exception {
		Document doc = document();
		when(uploads.upload(eq("report.pdf"), eq(PDF), any())).thenReturn(new UploadResult(doc, true));

		mvc.perform(multipart("/api/v1/documents").file(pdfPart()))
			.andExpect(status().isCreated())
			.andExpect(header().string("Location", "http://localhost/api/v1/documents/" + doc.getId()))
			.andExpect(jsonPath("$.id").value(doc.getId().toString()))
			.andExpect(jsonPath("$.filename").value("report.pdf"))
			.andExpect(jsonPath("$.content_type").value(PDF))
			.andExpect(jsonPath("$.size_bytes").value(5))
			.andExpect(jsonPath("$.status").value("UPLOADED"))
			// Internal detail: never exposed to clients.
			.andExpect(jsonPath("$.storage_uri").doesNotExist());
	}

	@Test
	void duplicateUploadReturns200WithExistingDocument() throws Exception {
		Document existing = document();
		when(uploads.upload(any(), any(), any())).thenReturn(new UploadResult(existing, false));

		mvc.perform(multipart("/api/v1/documents").file(pdfPart()))
			.andExpect(status().isOk())
			.andExpect(header().doesNotExist("Location"))
			.andExpect(jsonPath("$.id").value(existing.getId().toString()));
	}

	@Test
	void missingFilePartReturns400() throws Exception {
		mvc.perform(multipart("/api/v1/documents")
				.file(new MockMultipartFile("wrong_name", "report.pdf", PDF, "hello".getBytes())))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("MISSING_FILE"));
		verifyNoInteractions(uploads);
	}

	@Test
	void unsupportedTypeReturns415() throws Exception {
		when(uploads.upload(any(), any(), any())).thenThrow(new UnsupportedFileTypeException("text/plain"));

		mvc.perform(multipart("/api/v1/documents")
				.file(new MockMultipartFile("file", "notes.txt", "text/plain", "hi".getBytes())))
			.andExpect(status().isUnsupportedMediaType())
			.andExpect(jsonPath("$.code").value("UNSUPPORTED_FILE_TYPE"));
		verify(uploads).upload(eq("notes.txt"), eq("text/plain"), any());
	}

	@Test
	void emptyFileReturns400() throws Exception {
		when(uploads.upload(any(), any(), any())).thenThrow(new EmptyFileException());

		mvc.perform(multipart("/api/v1/documents").file(new MockMultipartFile("file", "e.pdf", PDF, new byte[0])))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("EMPTY_FILE"));
	}

	@Test
	void getReturnsDocument() throws Exception {
		Document doc = document();
		when(queries.get(doc.getId())).thenReturn(doc);

		mvc.perform(get("/api/v1/documents/{id}", doc.getId()))
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.id").value(doc.getId().toString()))
			.andExpect(jsonPath("$.sha256").value("a".repeat(64)));
	}

	@Test
	void getUnknownDocumentReturns404() throws Exception {
		UUID id = UUID.randomUUID();
		when(queries.get(id)).thenThrow(new DocumentNotFoundException(id));

		mvc.perform(get("/api/v1/documents/{id}", id))
			.andExpect(status().isNotFound())
			.andExpect(jsonPath("$.code").value("DOCUMENT_NOT_FOUND"))
			// Every error carries the same id the response header does.
			.andExpect(header().exists(CorrelationId.HEADER))
			.andExpect(jsonPath("$.correlation_id").isNotEmpty());
	}

	@Test
	void malformedIdReturns400() throws Exception {
		mvc.perform(get("/api/v1/documents/not-a-uuid"))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("INVALID_PARAMETER"));
	}

	@Test
	void springWebErrorsKeepTheirStatusInOurErrorFormat() throws Exception {
		mvc.perform(delete("/api/v1/documents/{id}", UUID.randomUUID()))
			.andExpect(status().isMethodNotAllowed())
			.andExpect(jsonPath("$.code").value("HTTP_405"));
		mvc.perform(get("/api/v1/nothing-here"))
			.andExpect(status().isNotFound())
			.andExpect(jsonPath("$.code").value("HTTP_404"));
	}

	@Test
	void unexpectedFailureIs500WithoutInternals() throws Exception {
		UUID id = UUID.randomUUID();
		when(queries.get(id)).thenThrow(new IllegalStateException("secret internal detail"));

		mvc.perform(get("/api/v1/documents/{id}", id))
			.andExpect(status().isInternalServerError())
			.andExpect(jsonPath("$.code").value("INTERNAL_ERROR"))
			.andExpect(jsonPath("$.message").value("Unexpected error"));
	}

}
