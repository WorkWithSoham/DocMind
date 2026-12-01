package dev.docmind.api;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;

/**
 * Proves the app boots against the real schema: Testcontainers starts Postgres and
 * RabbitMQ, Flyway replays db/migrations, and Hibernate's {@code validate} passes.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest
@ActiveProfiles("test")
class ApiServiceApplicationTests {

	@Autowired
	JdbcTemplate jdbc;

	@Test
	void contextLoadsAgainstMigratedSchema() {
		var tables = jdbc.queryForList(
				"select table_name from information_schema.tables where table_schema = 'public'",
				String.class);
		assertThat(tables).contains("documents", "chunks", "ingestion_events");

		String vector = jdbc.queryForObject(
				"select extname from pg_extension where extname = 'vector'", String.class);
		assertThat(vector).isEqualTo("vector");
	}

}
