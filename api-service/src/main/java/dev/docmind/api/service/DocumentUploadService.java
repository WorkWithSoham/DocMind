package dev.docmind.api.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.net.URI;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionOperations;
import org.springframework.util.InvalidMimeTypeException;
import org.springframework.util.MimeType;
import org.springframework.util.MimeTypeUtils;

import dev.docmind.api.domain.Document;
import dev.docmind.api.domain.DocumentCreated;
import dev.docmind.api.domain.DocumentRepository;
import dev.docmind.api.storage.FileStorage;
import dev.docmind.api.storage.FileStorage.StoredFile;

/**
 * Turns an incoming file into a stored file plus a {@code documents} row, exactly once per
 * distinct content.
 *
 * <p><b>Single pass.</b> The bytes are hashed while they stream to storage (via a
 * {@link DigestInputStream}), so the upload is read once no matter how large it is. The cost:
 * we only learn the file is a duplicate after writing it, so the new copy has to be deleted.
 *
 * <p><b>Compensation, not a transaction.</b> The file store and Postgres can't share a
 * transaction. If anything fails after the file is stored, the file is deleted by hand, so no
 * orphan is left behind without a row pointing at it.
 *
 * <p><b>No surrounding {@code @Transactional}.</b> A transaction would hold a pooled DB
 * connection for the whole (slow, client-paced) upload. Only the INSERT and the
 * {@link DocumentCreated} event run in one, opened by hand with {@link TransactionOperations}.
 */
@Service
public class DocumentUploadService {

	private static final Logger log = LoggerFactory.getLogger(DocumentUploadService.class);

	/**
	 * Content types the ingestion worker can parse, mapped to the extension the file is stored
	 * under. An allowlist, so adding a format is a deliberate change on both sides.
	 */
	private static final Map<String, String> SUPPORTED_TYPES = Map.of("application/pdf", "pdf");

	private static final String FALLBACK_FILENAME = "upload";

	private final FileStorage storage;

	private final DocumentRepository repository;

	private final TransactionOperations transactions;

	private final ApplicationEventPublisher events;

	public DocumentUploadService(FileStorage storage, DocumentRepository repository,
			TransactionOperations transactions, ApplicationEventPublisher events) {
		this.storage = storage;
		this.repository = repository;
		this.transactions = transactions;
		this.events = events;
	}

	/**
	 * Stores the file and records it, or returns the existing document if the same bytes were
	 * uploaded before. Idempotent by content: a client that retries after a timeout gets the
	 * same document back instead of a duplicate (and, later, a duplicate ingestion).
	 *
	 * @param originalFilename the client's filename; kept for display only, never used as a path
	 * @param contentType the client-declared content type
	 * @return the document, and whether this call created it
	 * @throws UnsupportedFileTypeException if the type is not in the allowlist
	 * @throws EmptyFileException if the content has zero bytes
	 */
	public UploadResult upload(String originalFilename, String contentType, InputStream content) {
		String mimeType = normalizeContentType(contentType);
		String extension = SUPPORTED_TYPES.get(mimeType);
		if (extension == null) {
			throw new UnsupportedFileTypeException(contentType);
		}

		UUID id = UUID.randomUUID();
		MessageDigest digest = sha256();
		StoredFile stored;
		try {
			stored = storage.store(id, extension, new DigestInputStream(content, digest));
		}
		catch (IOException e) {
			throw new UncheckedIOException("Failed to store upload " + id, e);
		}
		String sha256 = HexFormat.of().formatHex(digest.digest());

		try {
			if (stored.sizeBytes() == 0) {
				throw new EmptyFileException();
			}

			// Fast path: the same bytes were uploaded earlier.
			Optional<Document> existing = repository.findBySha256(sha256);
			if (existing.isPresent()) {
				deleteQuietly(stored.uri());
				log.info("Duplicate upload of document {} (sha256 {})", existing.get().getId(), sha256);
				return new UploadResult(existing.get(), false);
			}

			Document document = new Document(id, sanitizeFilename(originalFilename), mimeType,
					stored.sizeBytes(), sha256, stored.uri().toString());
			// The event must be raised INSIDE a transaction: an AFTER_COMMIT listener only fires
			// for events published while one is active, and otherwise drops them silently.
			Document saved = transactions.execute(tx -> {
				Document inserted = repository.saveAndFlush(document);
				events.publishEvent(DocumentCreated.of(inserted));
				return inserted;
			});
			log.info("Stored new document {} ({} bytes, sha256 {})", id, stored.sizeBytes(), sha256);
			return new UploadResult(saved, true);
		}
		catch (DataIntegrityViolationException e) {
			// Slow path: a concurrent identical upload won the race between our lookup and our
			// INSERT. The unique constraint is the real guard; findBySha256 was only a shortcut.
			deleteQuietly(stored.uri());
			return repository.findBySha256(sha256)
				.map(winner -> new UploadResult(winner, false))
				.orElseThrow(() -> e); // a different constraint failed: a genuine error
		}
		catch (RuntimeException e) {
			deleteQuietly(stored.uri());
			throw e;
		}
	}

	/**
	 * Lowercases and drops parameters ({@code "Application/PDF; charset=x"} becomes
	 * {@code "application/pdf"}), so the allowlist check isn't fooled by formatting.
	 */
	private static String normalizeContentType(String contentType) {
		if (contentType == null || contentType.isBlank()) {
			throw new UnsupportedFileTypeException(contentType);
		}
		// Drop parameters before parsing: Spring validates a charset parameter, and an unknown
		// one (e.g. "charset=binary") would otherwise reject an otherwise valid type.
		int semicolon = contentType.indexOf(';');
		String withoutParams = semicolon < 0 ? contentType : contentType.substring(0, semicolon);
		try {
			MimeType parsed = MimeTypeUtils.parseMimeType(withoutParams);
			return (parsed.getType() + "/" + parsed.getSubtype()).toLowerCase();
		}
		catch (InvalidMimeTypeException e) {
			throw new UnsupportedFileTypeException(contentType);
		}
	}

	/**
	 * Keeps only the last path segment: some browsers send {@code C:\Users\me\report.pdf}. The
	 * name is display metadata; the stored file is always named by document id.
	 */
	static String sanitizeFilename(String originalFilename) {
		if (originalFilename == null) {
			return FALLBACK_FILENAME;
		}
		String name = originalFilename.substring(
				Math.max(originalFilename.lastIndexOf('/'), originalFilename.lastIndexOf('\\')) + 1)
			.strip();
		return name.isEmpty() ? FALLBACK_FILENAME : name;
	}

	/**
	 * Best-effort cleanup. A failed delete is logged, not thrown, so it never hides the error
	 * that triggered it; the worst case is an orphaned file, which a sweep job could reclaim.
	 */
	private void deleteQuietly(URI uri) {
		try {
			storage.delete(uri);
		}
		catch (IOException | RuntimeException e) {
			log.warn("Could not delete orphaned upload {}", uri, e);
		}
	}

	private static MessageDigest sha256() {
		try {
			return MessageDigest.getInstance("SHA-256");
		}
		catch (NoSuchAlgorithmException e) {
			throw new IllegalStateException("Every JVM must provide SHA-256", e);
		}
	}

	/**
	 * Outcome of {@link #upload}. {@code created} lets the caller decide what to do next:
	 * only a newly created document gets a {@code document.uploaded} event.
	 */
	public record UploadResult(Document document, boolean created) {
	}

}
