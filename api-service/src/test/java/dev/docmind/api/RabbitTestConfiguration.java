package dev.docmind.api;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.testcontainers.rabbitmq.RabbitMQContainer;
import org.testcontainers.utility.DockerImageName;

/** Throwaway RabbitMQ for tests, same image as docker-compose.yml. */
@TestConfiguration(proxyBeanMethods = false)
public class RabbitTestConfiguration {

	@Bean
	@ServiceConnection
	RabbitMQContainer rabbitContainer() {
		return new RabbitMQContainer(
				DockerImageName.parse("rabbitmq:4.1-management").asCompatibleSubstituteFor("rabbitmq"));
	}

}
