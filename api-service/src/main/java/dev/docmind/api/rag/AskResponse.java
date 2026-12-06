package dev.docmind.api.rag;

import java.util.List;
import java.util.UUID;

import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/**
 * rag-service's answer, passed through unchanged. Typed (rather than forwarding raw bytes)
 * so the contract appears in our OpenAPI docs and a breaking change in rag-service fails
 * loudly in api-service's tests instead of silently reaching clients.
 *
 * @param answer the model's answer, with {@code [n]} markers referring to citations
 * @param citations every retrieved passage, numbered as in the answer
 */
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record AskResponse(String answer, List<Citation> citations) {

	/**
	 * One retrieved passage.
	 *
	 * @param number matches {@code [n]} in the answer
	 * @param score cosine similarity to the question (higher is closer)
	 * @param cited whether the answer actually references this passage
	 */
	@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
	public record Citation(int number, UUID documentId, String filename, UUID chunkId, int chunkIndex, int pageFrom,
			int pageTo, String snippet, double score, boolean cited) {
	}

}
