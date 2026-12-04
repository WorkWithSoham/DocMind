package dev.docmind.api.domain;

import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;

/** Data access for {@link Document}; Spring Data generates the implementation. */
public interface DocumentRepository extends JpaRepository<Document, UUID> {

	/**
	 * Finds an earlier upload of the same bytes, so a re-upload can return the existing
	 * document instead of tripping the unique constraint. This is the fast path only: two
	 * concurrent identical uploads can both miss here, and the constraint decides the winner.
	 */
	Optional<Document> findBySha256(String sha256);

}
