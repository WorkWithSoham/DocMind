from rag_service.prompts import PROMPT, cited_numbers, format_context
from tests.conftest import make_doc


def test_context_is_numbered_with_source_and_pages():
    docs = [make_doc(1), make_doc(2, page_from=2, page_to=3)]

    context = format_context(docs)

    assert context == (
        "[1] (concepts.pdf, page 1)\nPassage 1 text.\n\n"
        "[2] (concepts.pdf, pages 2-3)\nPassage 2 text."
    )


def test_prompt_puts_rules_in_system_and_material_in_human_message():
    messages = PROMPT.format_messages(context="[1] stuff", question="why?")

    assert messages[0].type == "system"
    assert "ONLY the numbered context" in messages[0].content
    assert messages[1].type == "human"
    assert "[1] stuff" in messages[1].content
    assert "why?" in messages[1].content


def test_cited_numbers_reads_single_and_grouped_markers():
    answer = "Overlap helps [1]. Commit first [2, 3]. Again [1,4]. Not a cite: [x], [ 5 ]."

    assert cited_numbers(answer) == {1, 2, 3, 4}


def test_no_markers_means_nothing_cited():
    assert cited_numbers("I don't know.") == set()
