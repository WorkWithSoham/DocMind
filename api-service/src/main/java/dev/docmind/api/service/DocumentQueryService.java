package dev.docmind.api.service;

import java.util.UUID;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import dev.docmind.api.domain.Document;
import dev.docmind.api.domain.DocumentRepository;

/**
 * Read side for documents. Kept apart from uploads so controllers never touch repositories
 * directly, and so "not found" is decided in one place.
 */
@Service
@Transactional(readOnly = true)
public class DocumentQueryService {

	private final DocumentRepository repository;

	public DocumentQueryService(DocumentRepository repository) {
		this.repository = repository;
	}

	/**
	 * Loads a document by id. Clients poll this to watch ingestion progress
	 * ({@code UPLOADED} to {@code INDEXED} or {@code FAILED}).
	 *
	 * @throws DocumentNotFoundException if no document has this id
	 */
	public Document get(UUID id) {
		return repository.findById(id).orElseThrow(() -> new DocumentNotFoundException(id));
	}

}
