package dev.docmind.api;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.rabbitmq.RabbitMQContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * Throwaway Postgres and RabbitMQ for integration tests.
 *
 * <p>Images match docker-compose.yml so tests exercise the same versions as the
 * running stack. pgvector is required: plain {@code postgres} lacks the
 * {@code vector} extension that V1 creates. {@code @ServiceConnection} wires each
 * container's random host/port into Spring, overriding application.properties.
 */
@TestConfiguration(proxyBeanMethods = false)
class TestcontainersConfiguration {

	@Bean
	@ServiceConnection
	PostgreSQLContainer postgresContainer() {
		return new PostgreSQLContainer(
				DockerImageName.parse("pgvector/pgvector:pg16").asCompatibleSubstituteFor("postgres"));
	}

	@Bean
	@ServiceConnection
	RabbitMQContainer rabbitContainer() {
		return new RabbitMQContainer(
				DockerImageName.parse("rabbitmq:4.1-management").asCompatibleSubstituteFor("rabbitmq"));
	}

}
