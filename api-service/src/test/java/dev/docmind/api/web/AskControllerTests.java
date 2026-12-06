package dev.docmind.api.web;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import dev.docmind.api.rag.AskRequest;
import dev.docmind.api.rag.AskResponse;
import dev.docmind.api.rag.AskResponse.Citation;
import dev.docmind.api.rag.RagClient;
import dev.docmind.api.rag.RagServiceException;

/** Web slice for the /ask proxy: validation at the edge and error mapping; RagClient is a mock. */
@WebMvcTest(AskController.class)
class AskControllerTests {

	@Autowired
	MockMvc mvc;

	@MockitoBean
	RagClient rag;

	private static MockHttpServletRequestBuilder ask(String json) {
		return post("/api/v1/ask").contentType(MediaType.APPLICATION_JSON).content(json);
	}

	@Test
	void validQuestionIsForwardedAndAnswerReturnedInSnakeCase() throws Exception {
		UUID doc = UUID.randomUUID();
		when(rag.ask(new AskRequest("Why overlap?", 3, null))).thenReturn(new AskResponse("Because [1].",
				List.of(new Citation(1, doc, "a.pdf", UUID.randomUUID(), 0, 1, 2, "Overlap...", 0.8, true))));

		mvc.perform(ask("{\"question\": \"Why overlap?\", \"top_k\": 3}"))
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.answer").value("Because [1]."))
			.andExpect(jsonPath("$.citations[0].document_id").value(doc.toString()))
			.andExpect(jsonPath("$.citations[0].page_from").value(1))
			.andExpect(jsonPath("$.citations[0].cited").value(true));
	}

	@Test
	void blankQuestionIsRejectedWithoutCallingRagService() throws Exception {
		mvc.perform(ask("{\"question\": \"  \"}"))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("VALIDATION_ERROR"))
			.andExpect(jsonPath("$.message").value(org.hamcrest.Matchers.containsString("question")));
		verifyNoInteractions(rag);
	}

	@Test
	void outOfRangeTopKIsRejected() throws Exception {
		mvc.perform(ask("{\"question\": \"q\", \"top_k\": 50}"))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("VALIDATION_ERROR"));
		verifyNoInteractions(rag);
	}

	@Test
	void malformedJsonIsRejected() throws Exception {
		mvc.perform(ask("{not json"))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.code").value("MALFORMED_REQUEST"));
	}

	@Test
	void ragServiceFailureKeepsItsStatusAndCode() throws Exception {
		when(rag.ask(any())).thenThrow(
				new RagServiceException(HttpStatus.SERVICE_UNAVAILABLE, "MODEL_UNAVAILABLE", "LM down"));

		mvc.perform(ask("{\"question\": \"q\"}"))
			.andExpect(status().isServiceUnavailable())
			.andExpect(jsonPath("$.code").value("MODEL_UNAVAILABLE"))
			.andExpect(jsonPath("$.message").value("LM down"));
	}

	@Test
	void clientCorrelationIdIsEchoedInHeaderAndErrorBody() throws Exception {
		when(rag.ask(any())).thenThrow(
				new RagServiceException(HttpStatus.BAD_GATEWAY, "RAG_SERVICE_ERROR", "failed"));

		mvc.perform(ask("{\"question\": \"q\"}").header(CorrelationId.HEADER, "client-123"))
			.andExpect(header().string(CorrelationId.HEADER, "client-123"))
			.andExpect(jsonPath("$.correlation_id").value("client-123"));
		verify(rag).ask(any());
	}

	@Test
	void unsafeCorrelationIdIsReplaced() throws Exception {
		mvc.perform(ask("{}").header(CorrelationId.HEADER, "evil\nINFO fake log line"))
			.andExpect(header().string(CorrelationId.HEADER,
					org.hamcrest.Matchers.matchesPattern("[0-9a-f-]{36}")))
			.andExpect(jsonPath("$.correlation_id").value(org.hamcrest.Matchers.matchesPattern("[0-9a-f-]{36}")));
	}

}
