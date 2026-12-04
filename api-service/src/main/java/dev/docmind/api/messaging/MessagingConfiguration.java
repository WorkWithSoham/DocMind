package dev.docmind.api.messaging;

import org.springframework.amqp.core.ExchangeBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * RabbitMQ topology owned by api-service: only the exchange it publishes to.
 *
 * <p>Consumers own their queues (and dead-letter queues) and bind them to routing keys
 * themselves. The publisher never knows who listens, so a new consumer needs no change
 * here: the SNS/EventBridge fan-out pattern, where each subscriber brings its own SQS queue.
 * Spring's {@code RabbitAdmin} declares this bean on first connection; declaring is
 * idempotent, so every service may safely declare the same durable exchange.
 */
@Configuration(proxyBeanMethods = false)
class MessagingConfiguration {

	/** All DocMind domain events; routing keys name the event, e.g. {@code document.uploaded}. */
	static final String EVENTS_EXCHANGE = "docmind.events";

	static final String DOCUMENT_UPLOADED = "document.uploaded";

	/** Durable, so the exchange survives a broker restart. */
	@Bean
	TopicExchange eventsExchange() {
		return ExchangeBuilder.topicExchange(EVENTS_EXCHANGE).durable(true).build();
	}

}
