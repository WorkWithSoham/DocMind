package dev.docmind.api.rag;

import java.net.URI;
import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Where rag-service lives and how long to wait for it ({@code docmind.rag.*}).
 *
 * @param baseUrl rag-service root, e.g. {@code http://rag-service:8000}
 * @param connectTimeout fail fast when rag-service is down
 * @param readTimeout generous: a local LLM can take tens of seconds per answer, and must
 * exceed rag-service's own model timeout so its 503 reaches us rather than our timeout firing
 */
@ConfigurationProperties("docmind.rag")
public record RagProperties(URI baseUrl, Duration connectTimeout, Duration readTimeout) {
}
