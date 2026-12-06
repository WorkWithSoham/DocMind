package dev.docmind.api.web;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import dev.docmind.api.rag.AskRequest;
import dev.docmind.api.rag.AskResponse;
import dev.docmind.api.rag.RagClient;

import jakarta.validation.Valid;

/**
 * Question answering, proxied to rag-service. Clients only ever talk to api-service: one
 * host, one error format, and (later) one place for auth and rate limiting.
 */
@RestController
@RequestMapping("/api/v1/ask")
public class AskController {

	private final RagClient rag;

	public AskController(RagClient rag) {
		this.rag = rag;
	}

	/**
	 * Answers a question from the indexed documents, with citations. Validated here first,
	 * so malformed questions never cost a call to rag-service.
	 */
	@PostMapping
	public AskResponse ask(@Valid @RequestBody AskRequest request) {
		return rag.ask(request);
	}

}
