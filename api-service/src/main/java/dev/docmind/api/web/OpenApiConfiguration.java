package dev.docmind.api.web;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;

/**
 * Title and description for the generated OpenAPI document. The endpoints themselves are
 * discovered by springdoc from the controllers, so the docs can't drift from the code.
 * Served at {@code /v3/api-docs}; browsable at {@code /swagger-ui}.
 */
@Configuration(proxyBeanMethods = false)
class OpenApiConfiguration {

	@Bean
	OpenAPI docmindOpenApi() {
		return new OpenAPI().info(new Info().title("DocMind API")
			.version("v1")
			.description("Upload documents, track their ingestion, and ask questions answered with citations. "
					+ "Every error is {code, message, correlation_id}; send X-Correlation-Id to set your own id."));
	}

}
