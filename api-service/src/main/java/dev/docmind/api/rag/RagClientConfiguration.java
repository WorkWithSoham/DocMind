package dev.docmind.api.rag;

import java.net.http.HttpClient;

import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.ClientHttpRequestInterceptor;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

import dev.docmind.api.web.CorrelationId;

/**
 * Builds the {@link RestClient} for rag-service. Starts from Boot's auto-configured builder,
 * so it shares the app's JSON settings, and adds the base URL, timeouts and correlation id.
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(RagProperties.class)
class RagClientConfiguration {

	@Bean
	RagClient ragClient(RestClient.Builder builder, RagProperties props) {
		HttpClient http = HttpClient.newBuilder()
			// The JDK client defaults to HTTP/2 and, over plain http://, first asks the server
			// to upgrade (an "Upgrade: h2c" header). uvicorn doesn't support that and answers
			// 400 before FastAPI sees the request. Found in the live run, not by the mocked
			// tests: MockRestServiceServer replaces the HTTP layer where this happens.
			.version(HttpClient.Version.HTTP_1_1)
			.connectTimeout(props.connectTimeout())
			.build();
		JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(http);
		requestFactory.setReadTimeout(props.readTimeout());
		RestClient client = builder.baseUrl(props.baseUrl().toString())
			.requestFactory(requestFactory)
			.requestInterceptor(forwardCorrelationId())
			.build();
		return new RagClient(client);
	}

	/**
	 * Sends the current request's correlation id to rag-service, so its log lines for this
	 * question carry the same id as ours: one search finds the whole request.
	 */
	static ClientHttpRequestInterceptor forwardCorrelationId() {
		return (request, body, execution) -> {
			String id = CorrelationId.current();
			if (id != null) {
				request.getHeaders().set(CorrelationId.HEADER, id);
			}
			return execution.execute(request, body);
		};
	}

}
