package dev.docmind.api.rag;

import java.util.List;
import java.util.UUID;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/**
 * A question for {@code POST /api/v1/ask}. Mirrors rag-service's {@code AskRequest}; the
 * limits are checked here too, so bad input is rejected at the edge without a network hop.
 *
 * <p>Naming is pinned on the record (like the event contract) because this is a wire
 * format shared with a Python service, not just our own REST style.
 *
 * @param question the question, in natural language
 * @param topK passages to retrieve; {@code null} means rag-service's default
 * @param documentIds restrict the search to these documents; {@code null} searches all
 */
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record AskRequest(@NotBlank @Size(max = 2000) String question, @Min(1) @Max(20) Integer topK,
		@Size(max = 100) List<UUID> documentIds) {
}
