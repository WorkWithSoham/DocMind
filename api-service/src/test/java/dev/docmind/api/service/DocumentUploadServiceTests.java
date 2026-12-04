package dev.docmind.api.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Stream;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.support.TransactionOperations;

import dev.docmind.api.domain.Document;
import dev.docmind.api.domain.DocumentCreated;
import dev.docmind.api.domain.DocumentRepository;
import dev.docmind.api.domain.DocumentStatus;
import dev.docmind.api.service.DocumentUploadService.UploadResult;
import dev.docmind.api.storage.LocalDiskFileStorage;

/**
 * Unit tests: real disk storage in a temp directory (so cleanup is checked on an actual
 * filesystem), mocked repository (so races and DB failures can be staged on demand). The
 * real unique constraint is covered by DocumentRepositoryTests.
 */
class DocumentUploadServiceTests {

	private static final String PDF = "application/pdf";

	private static final String HELLO = "hello";

	/** {@code printf hello | sha256sum} */
	private static final String HELLO_SHA256 = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";

	@TempDir
	Path root;

	DocumentRepository repository;

	ApplicationEventPublisher events;

	DocumentUploadService service;

	@BeforeEach
	void setUp() throws IOException {
		repository = mock(DocumentRepository.class);
		events = mock(ApplicationEventPublisher.class);
		// Runs the callback without a real transaction; commit timing is covered by the
		// integration test (DocumentUploadFlowTests).
		service = new DocumentUploadService(new LocalDiskFileStorage(root), repository,
				TransactionOperations.withoutTransaction(), events);
	}

	private static InputStream bytes(String s) {
		return new ByteArrayInputStream(s.getBytes(StandardCharsets.UTF_8));
	}

	private static Document existingDocument() {
		UUID id = UUID.randomUUID();
		return new Document(id, "old.pdf", PDF, 5, HELLO_SHA256, "file:///data/files/" + id + ".pdf");
	}

	private void assertStorageEmpty() throws IOException {
		try (Stream<Path> files = Files.list(root)) {
			assertThat(files).as("no stored or temp files left behind").isEmpty();
		}
	}

	@Test
	void newUploadIsStoredHashedAndSaved() throws IOException {
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.empty());
		when(repository.saveAndFlush(any())).thenAnswer(inv -> inv.getArgument(0));

		UploadResult result = service.upload("report.pdf", PDF, bytes(HELLO));

		assertThat(result.created()).isTrue();
		Document doc = result.document();
		assertThat(doc.getSha256()).isEqualTo(HELLO_SHA256);
		assertThat(doc.getSizeBytes()).isEqualTo(5);
		assertThat(doc.getFilename()).isEqualTo("report.pdf");
		assertThat(doc.getContentType()).isEqualTo(PDF);
		assertThat(doc.getStatus()).isEqualTo(DocumentStatus.UPLOADED);
		// Stored under the document id, not the client's filename.
		Path stored = Path.of(URI.create(doc.getStorageUri()));
		assertThat(stored.getFileName()).hasToString(doc.getId() + ".pdf");
		assertThat(Files.readString(stored)).isEqualTo(HELLO);
		verify(events).publishEvent(DocumentCreated.of(doc));
	}

	@Test
	void duplicateUploadReturnsExistingDocumentAndDiscardsNewCopy() throws IOException {
		Document existing = existingDocument();
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.of(existing));

		UploadResult result = service.upload("again.pdf", PDF, bytes(HELLO));

		assertThat(result.created()).isFalse();
		assertThat(result.document()).isSameAs(existing);
		verify(repository, never()).saveAndFlush(any());
		verifyNoInteractions(events);
		assertStorageEmpty();
	}

	@Test
	void concurrentDuplicateThatWinsTheRaceIsReturned() throws IOException {
		Document winner = existingDocument();
		// Lookup misses, INSERT hits the unique constraint, re-lookup finds the winner.
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.empty(), Optional.of(winner));
		when(repository.saveAndFlush(any())).thenThrow(new DataIntegrityViolationException("sha256 unique"));

		UploadResult result = service.upload("report.pdf", PDF, bytes(HELLO));

		assertThat(result.created()).isFalse();
		assertThat(result.document()).isSameAs(winner);
		verifyNoInteractions(events);
		assertStorageEmpty();
	}

	@Test
	void constraintViolationWithoutAWinnerIsRethrown() throws IOException {
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.empty());
		when(repository.saveAndFlush(any())).thenThrow(new DataIntegrityViolationException("some other check"));

		assertThatThrownBy(() -> service.upload("report.pdf", PDF, bytes(HELLO)))
			.isInstanceOf(DataIntegrityViolationException.class);
		assertStorageEmpty();
	}

	@Test
	void databaseFailureDeletesTheStoredFile() throws IOException {
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.empty());
		when(repository.saveAndFlush(any())).thenThrow(new QueryTimeoutException("db down"));

		assertThatThrownBy(() -> service.upload("report.pdf", PDF, bytes(HELLO)))
			.isInstanceOf(QueryTimeoutException.class);
		verifyNoInteractions(events);
		assertStorageEmpty();
	}

	@Test
	void emptyFileIsRejectedAndNotKept() throws IOException {
		assertThatThrownBy(() -> service.upload("empty.pdf", PDF, bytes("")))
			.isInstanceOf(EmptyFileException.class);
		verifyNoInteractions(repository);
		assertStorageEmpty();
	}

	@ParameterizedTest
	@NullAndEmptySource
	@ValueSource(strings = { "text/plain", "image/png", "not a mime type", "application/pdfx" })
	void unsupportedContentTypeIsRejectedBeforeStoring(String contentType) throws IOException {
		assertThatThrownBy(() -> service.upload("x.pdf", contentType, bytes(HELLO)))
			.isInstanceOf(UnsupportedFileTypeException.class);
		verifyNoInteractions(repository);
		assertStorageEmpty();
	}

	@Test
	void contentTypeIsNormalizedBeforeCheckingAndSaving() {
		when(repository.findBySha256(HELLO_SHA256)).thenReturn(Optional.empty());
		when(repository.saveAndFlush(any())).thenAnswer(inv -> inv.getArgument(0));

		UploadResult result = service.upload("report.pdf", "Application/PDF; charset=binary", bytes(HELLO));

		assertThat(result.document().getContentType()).isEqualTo(PDF);
	}

	@ParameterizedTest
	@CsvSource(nullValues = "NULL", value = {
			"report.pdf, report.pdf",
			"../../etc/passwd, passwd",
			"'C:\\Users\\me\\report.pdf', report.pdf",
			"'  spaced.pdf  ', spaced.pdf",
			"dir/, upload",
			"'', upload",
			"NULL, upload" })
	void filenameKeepsOnlyTheLastPathSegment(String input, String expected) {
		assertThat(DocumentUploadService.sanitizeFilename(input)).isEqualTo(expected);
	}

}
