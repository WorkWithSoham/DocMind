package dev.docmind.api.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;

import dev.docmind.api.PostgresTestConfiguration;

/**
 * JPA slice test: only entities, repositories and the datasource start, against a real
 * Postgres with the real migrations. Each test runs in a transaction that is rolled back.
 */
@DataJpaTest
@Import(PostgresTestConfiguration.class)
@ActiveProfiles("test")
class DocumentRepositoryTests {

	@Autowired
	DocumentRepository repository;

	@Autowired
	JdbcTemplate jdbc;

	private static Document newDocument(String sha256) {
		UUID id = UUID.randomUUID();
		return new Document(id, "report.pdf", "application/pdf", 1234, sha256,
				"file:///data/files/" + id + ".pdf");
	}

	@Test
	void savesWithJavaAssignedIdAndReadsBackDatabaseTimestamps() {
		Document doc = newDocument("a".repeat(64));

		Document saved = repository.saveAndFlush(doc);

		assertThat(saved.getId()).isEqualTo(doc.getId());
		assertThat(saved.getStatus()).isEqualTo(DocumentStatus.UPLOADED);
		// Filled by Postgres (DEFAULT / trigger) and read back by Hibernate after INSERT.
		assertThat(saved.getCreatedAt()).isNotNull();
		assertThat(saved.getUpdatedAt()).isNotNull();
	}

	@Test
	void storesStatusByNameNotOrdinal() {
		Document doc = repository.saveAndFlush(newDocument("b".repeat(64)));

		String raw = jdbc.queryForObject("select status from documents where id = ?", String.class,
				doc.getId());
		assertThat(raw).isEqualTo("UPLOADED");
	}

	@Test
	void findsExistingUploadBySha256() {
		Document doc = repository.saveAndFlush(newDocument("c".repeat(64)));

		assertThat(repository.findBySha256("c".repeat(64))).contains(doc);
		assertThat(repository.findBySha256("d".repeat(64))).isEmpty();
	}

	@Test
	void databaseRejectsSecondDocumentWithSameSha256() {
		repository.saveAndFlush(newDocument("e".repeat(64)));

		assertThatThrownBy(() -> repository.saveAndFlush(newDocument("e".repeat(64))))
				.isInstanceOf(DataIntegrityViolationException.class);
	}

}
