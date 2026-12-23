"""The advisor agent (specs/orchestrator.md, section 1)."""
import copy
import dataclasses
import inspect
import json

import pytest

from advisor.agent import Source, ToolCall
from advisor.knowledge.errors import LLMError, LLMNotConfigured, StoreError

from agent_helpers import (FakeRetriever, SpyToolbox, redacted_thinking, resp, text, thinking,
                           tool_use)
from orch_helpers import (Claude, adv_mod, agent_answer, course, done_gathering, patch_anthropic,
                          plan, prompt, search, toolbox, unlocks)

MSGS = [{"role": "user", "content": "What is CSE 332?"}]


def gather(responses, tb=None, messages=None, **kw):
    claude = Claude(gather=responses)
    agent = adv_mod().AdvisorAgent(tb or toolbox(), client=claude, **kw)
    items = list(agent.gather(copy.deepcopy(MSGS) if messages is None else messages))
    return items[:-1], items[-1], claude


def test_contract_signature_and_class_attributes():
    cls = adv_mod().AdvisorAgent
    params = inspect.signature(cls).parameters
    assert list(params) == ["toolbox", "client", "model", "max_tokens", "max_steps"]
    assert [params[n].default for n in list(params)[1:]] == [None, None, 4096, 5]
    assert cls.name == "advisor"
    assert isinstance(cls.description, str) and cls.description.strip()


def test_contract_findings_is_a_frozen_dataclass():
    Findings = adv_mod().Findings
    assert dataclasses.is_dataclass(Findings)
    assert [f.name for f in dataclasses.fields(Findings)] == ["sources", "tool_calls",
                                                              "step_limit",
                                                              "ask_student"]  # direct-from-code
    f = Findings(sources=[], tool_calls=[], step_limit=False)
    assert f.ask_student is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        f.step_limit = True


def test_ac4_advisor_call_arguments_are_exact():
    tb = toolbox()
    stages, findings, claude = gather([resp(course()), done_gathering()], tb=tb)
    assert claude.kinds() == ["gather", "gather"]
    for kw in claude.calls("gather"):
        assert set(kw) == {"model", "max_tokens", "system", "tools", "messages", "output_config"}
        assert kw["model"] == "claude-sonnet-5-6"
        assert kw["max_tokens"] == 4096
        assert kw["system"] == prompt("ADVISOR_PROMPT")
        assert kw["tools"] == tb.schemas()
        assert kw["output_config"] == {"effort": "low"}
    assert claude.calls("gather")[0]["messages"] == MSGS


def test_contract_custom_max_tokens_and_model_are_sent():
    _, _, claude = gather([done_gathering()], max_tokens=99, model="m-arg")
    assert (claude.calls("gather")[0]["max_tokens"], claude.calls("gather")[0]["model"]) == (
        99, "m-arg")


def test_contract_gather_yields_stages_then_findings_last_and_ignores_the_text():
    stages, findings, _ = gather([resp(course()), resp(text("SECRET DRAFT CSE 332 [1]."))])
    assert stages == ["course"]
    assert isinstance(findings, adv_mod().Findings)
    assert findings.step_limit is False
    assert all(isinstance(s, Source) for s in findings.sources)
    assert all(isinstance(t, ToolCall) for t in findings.tool_calls)
    assert "SECRET DRAFT" not in repr(findings)


def test_ac19_sources_are_numbered_across_rounds_exactly_like_today():
    rounds = [resp(search()), resp(course("c1"), unlocks("u1")), resp(search("s2", "again")),
              resp(plan())]
    _, findings, _ = gather(rounds + [done_gathering()])
    expected = agent_answer("Fine [1].", gather=rounds, question=MSGS[0]["content"])
    assert [s.n for s in findings.sources] == list(range(1, 8))
    assert findings.sources == expected.sources
    assert findings.tool_calls == expected.tool_calls


def test_ac19_content_blocks_including_thinking_are_sent_back_unchanged():
    blocks = [thinking("plan it"), redacted_thinking(), text("Looking."), course("c1")]
    _, _, claude = gather([resp(*copy.deepcopy(blocks)), done_gathering()])
    msgs = claude.calls("gather")[1]["messages"]
    assert msgs[1]["role"] == "assistant"
    assert list(msgs[1]["content"]) == blocks
    (result,) = msgs[2]["content"]
    assert msgs[2]["role"] == "user"
    assert (result["type"], result["tool_use_id"], result["is_error"]) == (
        "tool_result", "c1", False)


def test_ac18_tool_error_goes_back_with_is_error_and_is_recorded_not_ok():
    tb = toolbox()
    _, findings, claude = gather(
        [resp(course("bad", "CSE 999")), resp(course("good")), done_gathering()], tb=tb)
    err = tb.run("get_course", {"course_id": "CSE 999"}).content
    result = claude.calls("gather")[1]["messages"][2]["content"][0]
    assert result["is_error"] is True
    assert json.loads(result["content"]) == err
    assert findings.tool_calls[0] == ToolCall(name="get_course",
                                              input={"course_id": "CSE 999"}, ok=False,
                                              content=err)
    assert [s.n for s in findings.sources] == [1]


def test_ac18_failed_search_is_a_tool_error():
    tb = toolbox(retriever=FakeRetriever(exc=StoreError("down")))
    _, findings, claude = gather([resp(search()), done_gathering()], tb=tb)
    assert claude.calls("gather")[1]["messages"][2]["content"][0]["is_error"] is True
    assert findings.sources == [] and findings.tool_calls[0].ok is False


def test_ac18_no_tools_gives_empty_findings_and_no_stages():
    stages, findings, claude = gather([done_gathering()])
    assert stages == []
    assert (findings.sources, findings.tool_calls, findings.step_limit) == ([], [], False)
    assert len(claude.log) == 1


@pytest.mark.parametrize("block,stage", [(plan(), "plan"), (course(), "course"),
                                         (unlocks(), "course"), (search(), "search")],
                         ids=["make_plan", "get_course", "get_unlocks", "search_knowledge"])
def test_contract_stage_per_tool_is_yielded_before_the_tool_runs(block, stage):
    spy = SpyToolbox(toolbox())
    claude = Claude(gather=[resp(block), done_gathering()])
    it = adv_mod().AdvisorAgent(spy, client=claude).gather(copy.deepcopy(MSGS))
    assert next(it) == stage
    assert spy.runs == []
    findings = next(it)
    assert [r[0] for r in spy.runs] == [block.name]
    assert findings.step_limit is False


def test_ac24_a_stage_equal_to_the_last_one_is_not_repeated():
    stages, _, _ = gather([resp(course("c1"), unlocks("u1")), resp(course("c2"), search("s1")),
                           resp(course("c3")), done_gathering()])
    assert stages == ["course", "search", "course"]


@pytest.mark.parametrize("max_steps", [1, 2, 5])
def test_ac17_exactly_max_steps_rounds_are_allowed(max_steps):
    spy = SpyToolbox(toolbox())
    rounds = [resp(course(f"c{i}")) for i in range(max_steps)]
    kw = {} if max_steps == 5 else {"max_steps": max_steps}
    _, findings, claude = gather(rounds + [done_gathering()], tb=spy, **kw)
    assert findings.step_limit is False
    assert len(spy.runs) == max_steps and len(claude.log) == max_steps + 1


@pytest.mark.parametrize("max_steps", [1, 2, 5])
def test_ac17_one_more_round_sets_step_limit_and_does_not_run_its_tools(max_steps):
    spy = SpyToolbox(toolbox())
    rounds = [resp(course(f"c{i}")) for i in range(max_steps)] + [resp(search("late"))]
    kw = {} if max_steps == 5 else {"max_steps": max_steps}
    stages, findings, claude = gather(rounds, tb=spy, **kw)
    assert findings.step_limit is True
    assert [r[0] for r in spy.runs] == ["get_course"] * max_steps
    assert len(findings.tool_calls) == max_steps and len(claude.log) == max_steps + 1
    assert stages == ["course"]  # no stage for a tool that never runs


@pytest.mark.parametrize("responses", [[done_gathering()],
                                       [resp(course()), done_gathering()]],
                         ids=["no_tools", "tools"])
def test_ac19_gather_does_not_mutate_messages(responses):
    messages = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                {"role": "user", "content": "c"}]
    before = copy.deepcopy(messages)
    gather(responses, messages=messages)
    assert messages == before


@pytest.mark.parametrize("script", [
    [RuntimeError("boom")],
    [resp(course()), RuntimeError("boom")],
], ids=["first_call", "second_call"])
def test_ac14_api_failure_in_gather_raises_llm_error(script):
    with pytest.raises(LLMError):
        gather(script)


def test_contract_no_client_and_no_key_raises_llm_not_configured(monkeypatch):
    fake = patch_anthropic(monkeypatch, Claude())
    with pytest.raises(LLMNotConfigured):
        adv_mod().AdvisorAgent(toolbox())
    assert fake.built == []


def test_contract_with_key_and_no_client_builds_one_from_the_patch_point(monkeypatch):
    claude = Claude(gather=[done_gathering()])
    fake = patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    list(adv_mod().AdvisorAgent(toolbox()).gather(copy.deepcopy(MSGS)))
    assert len(fake.built) == 1 and claude.kinds() == ["gather"]
