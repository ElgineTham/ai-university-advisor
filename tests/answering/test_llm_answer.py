"""AnthropicLLM and answer_question (spec: AC-7, AC-8, AC-9, AC-17, AC-18)."""
import dataclasses

import pytest

from advisor.knowledge import answer as answer_mod
from advisor.knowledge.answer import REFUSAL_MESSAGE, SYSTEM_PROMPT, Answer, answer_question
from advisor.knowledge.errors import KnowledgeError, LLMError, LLMNotConfigured
from advisor.knowledge.llm import DEFAULT_MODEL, AnthropicLLM

from answering_helpers import (FakeAnthropicClient, FakeLLM, FakeRetriever, expected_user_message,
                               other_block, text_block, three_retrieved)

REPLY = "You need MATH 126 [2] and CSE 122 [1][2]. See also [9]."


def run(reply, question="  What do I need?  ", items=None):
    items = three_retrieved() if items is None else items
    ret = FakeRetriever(items)
    llm = FakeLLM(reply)
    ans = answer_question(question, ret, llm)
    return ans, ret, llm, items


def assert_refusal(ans, reason, items):
    assert ans.refused is True
    assert ans.refusal_reason == reason
    assert ans.answer == REFUSAL_MESSAGE
    assert ans.citations == []
    assert ans.retrieved == items


# ------------------------------------------------------------------ constants

def test_refusal_message_exact():
    assert REFUSAL_MESSAGE == ("I can't answer that reliably from the information I have. "
                               "Please contact an Allen School academic adviser.")


def test_system_prompt_is_nonempty_str_with_required_instructions():
    assert isinstance(SYSTEM_PROMPT, str) and SYSTEM_PROMPT.strip()
    low = SYSTEM_PROMPT.lower()
    assert "REFUSE" in SYSTEM_PROMPT
    assert "source" in low
    assert "cit" in low
    assert "[" in SYSTEM_PROMPT  # a bracketed citation form such as [n] or [1]


def test_answer_is_frozen_dataclass_with_contract_fields():
    assert dataclasses.is_dataclass(Answer)
    assert [f.name for f in dataclasses.fields(Answer)] == [
        "question", "answer", "refused", "refusal_reason", "citations", "retrieved", "raw"]
    ans, *_ = run(REPLY)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ans.answer = "x"


# ------------------------------------------------------------------ AC-7

def test_ac7_cited_answer_fields():
    ans, ret, llm, items = run(REPLY, question="What do I need?")
    assert isinstance(ans, Answer)
    assert ans.refused is False
    assert ans.refusal_reason is None
    assert ans.answer == REPLY.strip()
    assert ans.citations == [items[1], items[0]]  # [2] then [1]; [9] ignored
    assert ans.retrieved == items
    assert len(ans.retrieved) == 3
    assert ans.raw == REPLY
    assert ans.question == "What do I need?"


def test_ac7_llm_called_once_with_exact_system_and_user_message():
    ans, ret, llm, items = run(REPLY, question="  What do I need?  ")
    assert len(llm.calls) == 1
    system, user = llm.calls[0]
    assert system is SYSTEM_PROMPT or system == SYSTEM_PROMPT
    assert user == expected_user_message("What do I need?", items)
    assert user.startswith("Question: What do I need?\n\nSources:\n[1] CSE 122 card (https://example.edu/a)\nCSE 122 text.\n\n[2] ")
    assert ret.calls == ["What do I need?"]


def test_ac7_user_message_exact_literal_for_two_sources():
    items = three_retrieved()[:2]
    _, _, llm, _ = run("Answer [1].", question="Q?", items=items)
    assert llm.calls[0][1] == (
        "Question: Q?\n\nSources:\n"
        "[1] CSE 122 card (https://example.edu/a)\nCSE 122 text.\n\n"
        "[2] Requirement two (https://example.edu/b)\nMATH 126 is required.")


def test_ac7_answer_is_stripped_but_raw_is_not():
    reply = "\n  Take MATH 126 [1].  \n\n"
    ans, *_ = run(reply)
    assert ans.answer == "Take MATH 126 [1]."
    assert ans.raw == reply
    assert ans.refused is False


def test_ac7_citations_deduplicated_in_first_appearance_order():
    ans, _, _, items = run("A [3] B [1] C [3] D [1] E [2]")
    assert ans.citations == [items[2], items[0], items[1]]


def test_ac7_boundary_citation_numbers_one_and_n_are_valid():
    ans, _, _, items = run("see [1]")
    assert ans.citations == [items[0]] and not ans.refused
    ans, _, _, items = run("see [3]")
    assert ans.citations == [items[2]] and not ans.refused


def test_ac7_out_of_range_numbers_ignored_when_a_valid_one_exists():
    ans, _, _, items = run("x [0] y [4] z [2] w [10]")
    assert ans.citations == [items[1]]
    assert ans.refused is False
    assert ans.answer == "x [0] y [4] z [2] w [10]"


def test_ac7_markers_kept_in_answer_text():
    ans, *_ = run("Yes [1].")
    assert "[1]" in ans.answer


# ------------------------------------------------------------------ AC-8

@pytest.mark.parametrize("reply", ["REFUSE: needs your transcript", "  REFUSE", "REFUSE",
                                   "\n\nREFUSE because personal", "REFUSE [1] cited anyway"])
def test_ac8_llm_refusals(reply):
    ans, _, llm, items = run(reply)
    assert_refusal(ans, "llm", items)
    assert ans.raw == reply
    assert len(llm.calls) == 1


@pytest.mark.parametrize("reply", ["There is no citation here.", "See [0] only", "See [4] only",
                                   "See [0] and [4] and [99]", "", "   ", "refuse: lower case [x]"])
def test_ac8_uncited_refusals(reply):
    ans, _, llm, items = run(reply)
    assert_refusal(ans, "uncited", items)
    assert ans.raw == reply


def test_ac8_no_sources_refusal_skips_llm():
    ans, ret, llm, items = run(REPLY, items=[])
    assert ans.refused is True
    assert ans.refusal_reason == "no_sources"
    assert ans.answer == REFUSAL_MESSAGE
    assert ans.citations == []
    assert ans.retrieved == []
    assert ans.raw is None
    assert llm.calls == []
    assert ret.calls == ["What do I need?"]


def test_ac8_answered_item_is_not_refusal_even_if_word_refuse_appears_later():
    ans, *_ = run("I do not REFUSE this [1]")
    assert ans.refused is False
    assert ans.refusal_reason is None


def test_ac8_llm_errors_propagate():
    ret = FakeRetriever(three_retrieved())

    def boom(system, user):
        raise LLMError("llm exploded")

    with pytest.raises(LLMError):
        answer_question("q?", ret, boom)

    def unconfigured(system, user):
        raise LLMNotConfigured("no key")

    with pytest.raises(LLMNotConfigured):
        answer_question("q?", ret, unconfigured)


# ------------------------------------------------------------------ AC-17

@pytest.mark.parametrize("q", ["", "  ", "\n", 5, None, ["q"], "x" * 1001, "  " + "x" * 1001 + "  "])
def test_ac17_answer_question_invalid_questions(q):
    ret = FakeRetriever(three_retrieved())
    llm = FakeLLM(REPLY)
    with pytest.raises(ValueError):
        answer_question(q, ret, llm)
    assert ret.calls == []
    assert llm.calls == []


def test_ac17_exactly_1000_chars_accepted():
    q = "x" * 1000
    ans, ret, llm, _ = run(REPLY, question=q)
    assert ret.calls == [q]
    assert ans.question == q
    assert q in llm.calls[0][1]


def test_ac17_length_limit_applies_after_strip():
    q = "x" * 1000
    ans, ret, _, _ = run(REPLY, question="   " + q + "\n ")
    assert ret.calls == [q]


# ------------------------------------------------------------------ AC-9

def test_ac9_create_called_once_with_exact_kwargs():
    client = FakeAnthropicClient([text_block("hi")])
    llm = AnthropicLLM(model="m-test", max_tokens=50, client=client)
    out = llm("SYS", "USER")
    assert out == "hi"
    assert client.calls == [dict(model="m-test", max_tokens=50, temperature=0, system="SYS",
                                 messages=[{"role": "user", "content": "USER"}])]


def test_ac9_default_max_tokens_is_1024():
    client = FakeAnthropicClient()
    AnthropicLLM(model="m", client=client)("s", "u")
    assert client.calls[0]["max_tokens"] == 1024


def test_ac9_concatenates_text_blocks_in_order_skipping_others():
    client = FakeAnthropicClient([text_block("A"), other_block("tool_use"), text_block("B"),
                                  other_block("thinking"), text_block("C")])
    assert AnthropicLLM(model="m", client=client)("s", "u") == "ABC"


def test_ac9_no_text_blocks_returns_empty_string():
    client = FakeAnthropicClient([other_block("tool_use")])
    assert AnthropicLLM(model="m", client=client)("s", "u") == ""


def test_ac9_model_from_env_when_not_given(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "m-env")
    llm = AnthropicLLM(model=None, client=FakeAnthropicClient())
    assert llm.model == "m-env"
    client = FakeAnthropicClient()
    AnthropicLLM(client=client)("s", "u")
    assert client.calls[0]["model"] == "m-env"


def test_ac9_explicit_model_beats_env(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "m-env")
    assert AnthropicLLM(model="explicit", client=FakeAnthropicClient()).model == "explicit"


def test_ac9_default_model_constant_when_nothing_set():
    assert isinstance(DEFAULT_MODEL, str) and DEFAULT_MODEL.strip()
    assert AnthropicLLM(client=FakeAnthropicClient()).model == DEFAULT_MODEL


def test_ac9_model_is_read_only():
    llm = AnthropicLLM(model="m", client=FakeAnthropicClient())
    with pytest.raises(AttributeError):
        llm.model = "other"
    assert llm.model == "m"


def test_ac9_injected_client_needs_no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    AnthropicLLM(model="m", client=FakeAnthropicClient())  # must not raise


def test_ac9_with_a_key_and_no_client_constructs_without_calling_the_network(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-a-real-key-for-tests")
    llm = AnthropicLLM(model="m")  # builds anthropic.Anthropic(); no request is made
    assert llm.model == "m"


# ------------------------------------------------------------------ AC-18

@pytest.mark.parametrize("setup", ["unset", "empty"])
def test_ac18_no_key_and_no_client_raises_not_configured(monkeypatch, setup):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    if setup == "empty":
        monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with pytest.raises(LLMNotConfigured):
        AnthropicLLM()
    with pytest.raises(LLMNotConfigured):
        AnthropicLLM(model="m", max_tokens=10)


@pytest.mark.parametrize("exc", [RuntimeError("boom"), ValueError("boom"), OSError("boom")])
def test_ac18_client_failure_becomes_llm_error_with_original_text(exc):
    client = FakeAnthropicClient(exc=exc)
    llm = AnthropicLLM(model="m", client=client)
    with pytest.raises(LLMError) as ei:
        llm("s", "u")
    assert "boom" in str(ei.value)
    assert len(client.calls) == 1


def test_ac18_error_class_hierarchy():
    assert issubclass(LLMNotConfigured, KnowledgeError)
    assert issubclass(LLMError, KnowledgeError)
    assert not issubclass(LLMError, LLMNotConfigured)
    assert not issubclass(LLMNotConfigured, LLMError)


def test_ac18_llm_error_surfaces_through_answer_question():
    client = FakeAnthropicClient(exc=RuntimeError("boom"))
    llm = AnthropicLLM(model="m", client=client)
    with pytest.raises(LLMError) as ei:
        answer_question("q?", FakeRetriever(three_retrieved()), llm)
    assert "boom" in str(ei.value)


def test_end_to_end_answer_question_with_fake_anthropic_client():
    client = FakeAnthropicClient([text_block("You need CSE 311 [1].")])
    llm = AnthropicLLM(model="m", client=client)
    items = three_retrieved()
    ans = answer_question("What comes first?", FakeRetriever(items), llm)
    assert ans.refused is False
    assert ans.citations == [items[0]]
    sent = client.calls[0]
    assert sent["system"] == SYSTEM_PROMPT
    assert sent["messages"] == [{"role": "user",
                                 "content": expected_user_message("What comes first?", items)}]


def test_answer_module_exports():
    for name in ("REFUSAL_MESSAGE", "SYSTEM_PROMPT", "Answer", "answer_question"):
        assert hasattr(answer_mod, name)
