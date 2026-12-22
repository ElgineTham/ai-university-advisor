"""Agent constructor and AGENT_SYSTEM_PROMPT (spec: specs/advisor-agent.md, AC-12, AC-15, AC-7)."""
import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT, Agent
from advisor.knowledge.errors import LLMNotConfigured

from agent_helpers import (ScriptedClient, install_fake_anthropic, real_toolbox, resp, text)


# ------------------------------------------------------------------ AC-12

def test_ac12_prompt_is_a_nonempty_str():
    assert isinstance(AGENT_SYSTEM_PROMPT, str)
    assert len(AGENT_SYSTEM_PROMPT.strip()) > 100


@pytest.mark.parametrize("needle", ["REFUSE", "ASK", "AU2026"])
def test_ac12_literal_keywords(needle):
    assert needle.lower() in AGENT_SYSTEM_PROMPT.lower()
    assert needle in AGENT_SYSTEM_PROMPT  # the protocol words are uppercase


def test_ac12_mentions_uw_allen_cs_students():
    low = AGENT_SYSTEM_PROMPT.lower()
    assert "uw" in low or "university of washington" in low
    assert "allen" in low
    assert "computer science" in low or "cs" in low
    assert "student" in low


def test_ac12_tells_it_to_use_tools_not_memory():
    low = AGENT_SYSTEM_PROMPT.lower()
    assert "tool" in low
    assert "memory" in low or "own knowledge" in low or "prior knowledge" in low


def test_ac12_tells_it_to_answer_only_from_tool_results_and_cite_with_numbers():
    low = AGENT_SYSTEM_PROMPT.lower()
    assert "only" in low
    assert "cite" in low or "citation" in low
    assert "[" in AGENT_SYSTEM_PROMPT and "]" in AGENT_SYSTEM_PROMPT


def test_ac12_never_make_things_up():
    low = AGENT_SYSTEM_PROMPT.lower()
    assert any(w in low for w in ("make up", "made up", "invent", "fabricat", "never guess"))
    assert "never" in low


def test_ac12_refusal_examples_personal_records_and_adviser_actions():
    low = AGENT_SYSTEM_PROMPT.lower()
    for w in ("transcript", "gpa", "add code", "petition", "hold"):
        assert w in low, w


def test_ac12_offtopic_for_unrelated_questions():
    # specs/chat-page.md section 4: unrelated questions get OFFTOPIC, not REFUSE
    low = AGENT_SYSTEM_PROMPT.lower()
    assert "unrelated" in low or "not related" in low or "outside" in low or "off-topic" in low
    assert "OFFTOPIC" in AGENT_SYSTEM_PROMPT


def test_ac12_ask_clarify_instruction_mentions_plan_quarters():
    low = AGENT_SYSTEM_PROMPT.lower()
    assert "start" in low and "graduat" in low
    assert "question" in low


def test_ac12_make_plan_mentioned_with_au2026_format():
    assert "make_plan" in AGENT_SYSTEM_PROMPT


# ------------------------------------------------------------------ AC-15

def test_ac15_no_client_and_no_key_raises_llm_not_configured(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMNotConfigured):
        Agent(real_toolbox())


def test_ac15_empty_key_raises_llm_not_configured(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    with pytest.raises(LLMNotConfigured):
        Agent(real_toolbox())


def test_ac15_explicit_client_needs_no_key():
    agent = Agent(real_toolbox(), client=ScriptedClient([resp(text("REFUSE x"))]))
    assert agent.ask("hello?").status == "refused"


def test_ac15_key_set_and_no_client_builds_anthropic_client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE x"))])
    agent = Agent(real_toolbox())
    a = agent.ask("What is my GPA?")
    assert len(holder.instances) == 1  # the fake was actually used
    assert a.status == "refused" and a.refusal_reason == "llm"
    assert len(holder.calls()) == 1


@pytest.mark.parametrize("bad", [0, True, False, "5", -1, 1.5, None, [1]])
def test_ac15_invalid_max_steps(bad):
    with pytest.raises(ValueError):
        Agent(real_toolbox(), client=ScriptedClient(), max_steps=bad)


@pytest.mark.parametrize("bad", [0, True, False, "5", -1, 1.5, None, [1]])
def test_ac15_invalid_max_tokens(bad):
    with pytest.raises(ValueError):
        Agent(real_toolbox(), client=ScriptedClient(), max_tokens=bad)


@pytest.mark.parametrize("good", [1, 2, 5, 100])
def test_ac15_valid_boundaries_accepted(good):
    Agent(real_toolbox(), client=ScriptedClient(), max_steps=good, max_tokens=good)


def test_ac15_defaults_are_2048_tokens_and_5_steps():
    client = ScriptedClient([resp(tool_use_dummy(i)) for i in range(6)], repeat=True)
    agent = Agent(real_toolbox(), client=client)
    agent.ask("loop forever?")
    assert len(client.calls) == 6  # max_steps=5 -> at most 6 calls
    assert client.calls[0]["max_tokens"] == 2048


def tool_use_dummy(i):
    from agent_helpers import tool_use
    return tool_use(f"t{i}", "get_course", {"course_id": "CSE 332"})
