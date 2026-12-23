"""AC-14 (system prompt), AC-15 (argument accuracy) and AC-27 for specs/starting-course.md.

AC-25 is replaced by specs/plan-facts.md AC-8, tested in tests/plan_facts/test_pf_prompt.py."""
import json
import re
from types import SimpleNamespace

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT, Agent, AgentAnswer, ToolCall
from advisor.agent.evaluate import evaluate_agent, load_tool_gold
from advisor.tools import Toolbox
from sc_helpers import start_data, write

PROMPT = " ".join(AGENT_SYSTEM_PROMPT.split())
SENTENCES = [s.lower() for s in re.split(r"(?<=[.!?;])\s+|\n", AGENT_SYSTEM_PROMPT)]


def test_ac14_mentions_starting_points():
    assert "starting_points" in PROMPT


def test_ac14_mentions_assumed_starting_course():
    low = PROMPT.lower()
    assert "assumed" in low
    assert re.search(r"(higher|later)", low)


def test_ac14_recommended_versus_required():
    low = PROMPT.lower()
    assert re.search(
        r"recommend.{0,200}?\b(never|not|n't)\b.{0,60}?requir|"
        r"\b(never|not|don't|do not)\b.{0,60}?requir.{0,200}?recommend|"
        r"requir\w+.{0,80}?\b(versus|vs\.?|rather than|instead of)\b.{0,80}?recommend", low), PROMPT


def test_ac14_does_not_ask_only_because_experience_is_unstated():
    """A negated ASK, about the student's programming experience (same or preceding sentence)."""
    parts = [" ".join(p.split()) for p in
             re.split(r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", AGENT_SYSTEM_PROMPT)]
    negated_ask = re.compile(
        r"(?i:\b(?:not|never|don't|no need to|without|rather than|instead of)\b)[^.;:]{0,40}?\bASK\b")
    topic = re.compile(r"(?i)programming|experience|placed|placement|starting")
    assert any(negated_ask.search(s) and topic.search(" ".join(parts[max(i - 1, 0):i + 1]))
               for i, s in enumerate(parts)), AGENT_SYSTEM_PROMPT


# ---------------------------------------------------------------- AC-15

@pytest.fixture(scope="module")
def tb():
    return Toolbox()


class NoStartingPoints:
    """A toolbox that has no starting_points() method."""

    def __init__(self, inner):
        self.inner = inner

    def schemas(self):
        return self.inner.schemas()

    def run(self, name, input):
        return self.inner.run(name, input)


BASE = {"start": "AU2026", "graduate_by": "SP2030"}
ABSENT = object()


def judge_args(tmp_path, toolbox, expected, given, pid_base=BASE):
    exp = dict(pid_base)
    if expected is not ABSENT:
        exp["starting_points"] = expected
    row = {"id": "t1", "question": "plan please", "category": "fact", "relevant": [],
           "must_mention": ["x"], "expected_call": {"name": "make_plan", "input": exp},
           "answer_must_mention": ["x"]}
    path = tmp_path / "gold.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    inp = dict(pid_base)
    if given is not ABSENT:
        inp["starting_points"] = given

    def ask(q):
        return AgentAnswer(question=q, answer="x", status="answered", refusal_reason=None,
                           citations=[], sources=[],
                           tool_calls=[ToolCall(name="make_plan", input=inp, ok=True, content={})],
                           raw="x")

    d = evaluate_agent([], load_tool_gold(path), ask, toolbox).to_dict()
    got = d["items"][0]["arguments_correct"]
    assert d["tools"]["argument_accuracy"] == (1.0 if got else 0.0)
    return got


P122 = {"programming": "CSE 122"}
P121 = {"programming": "CSE 121"}


@pytest.mark.parametrize("given,correct", [
    ({"programming": "cse 122"}, True), ({"programming": "CSE-122"}, True),
    ({"programming": "CSE122"}, True), ({"programming": "CSE 121"}, False),
    ({"programming": "CSE 123"}, False), (ABSENT, False), (None, False), ({}, False),
], ids=repr)
def test_ac15_expected_non_default(tmp_path, tb, given, correct):
    assert judge_args(tmp_path, tb, P122, given) is correct


@pytest.mark.parametrize("given,correct", [
    (ABSENT, True), (None, True), ({}, True), ({"programming": "cse121"}, True),
    (P121, True), (P122, False),
], ids=["absent", "null", "empty", "compact", "same", "other"])
def test_ac15_expected_default_matches_omitted(tmp_path, tb, given, correct):
    assert judge_args(tmp_path, tb, P121, given) is correct


@pytest.mark.parametrize("given", [
    [], "", 0, False, "CSE 121", ["programming"], 5, {"programming": 5},
    {"programming": None}, {"programming": ["CSE 121"]}, {"programming": {}},
], ids=repr)
def test_ac15_malformed_value_never_matches_or_raises(tmp_path, tb, given):
    assert judge_args(tmp_path, tb, P121, given) is False


def test_ac15_empty_expected_object_is_filled_with_defaults(tmp_path, tb):
    assert judge_args(tmp_path, tb, {}, ABSENT) is True
    assert judge_args(tmp_path, tb, {}, P121) is True
    assert judge_args(tmp_path, tb, {}, P122) is False


def test_ac15_defaults_come_from_the_given_toolbox(tmp_path):
    d = start_data()
    d["degree"]["starting_points"][0]["default"] = "P 102"
    t = Toolbox(catalog_path=write(tmp_path, d))
    assert judge_args(tmp_path, t, {"prog": "P 102"}, ABSENT) is True
    assert judge_args(tmp_path, t, {"prog": "P 101"}, ABSENT) is False


@pytest.mark.parametrize("given,correct", [
    (P121, True), ({"programming": "cse 121"}, True), (ABSENT, False), (None, False),
], ids=["same", "lower", "absent", "null"])
def test_ac15_toolbox_without_the_method_fills_no_defaults(tmp_path, tb, given, correct):
    assert judge_args(tmp_path, NoStartingPoints(tb), P121, given) is correct


@pytest.mark.parametrize("given", [ABSENT, P122, "junk"], ids=["absent", "other", "junk"])
def test_ac15_call_only_key_is_ignored_when_not_expected(tmp_path, tb, given):
    assert judge_args(tmp_path, tb, ABSENT, given) is True


# ---------------------------------------------------------------- answer key

def key_items():
    from sc_helpers import ROOT
    lines = (ROOT / "eval" / "tool_questions.jsonl").read_text(encoding="utf-8").split("\n")
    return {d["id"]: d for d in (json.loads(line) for line in lines if line.strip())}


def test_answer_key_tool11_mentions_cse122():
    item = key_items()["tool-11"]
    assert "CSE 122" in item["answer_must_mention"]


@pytest.mark.parametrize("qid,start", [("tool-20", "CSE 121"), ("tool-21", "CSE 122")])
def test_answer_key_plan_questions_by_experience(tb, qid, start):
    item = key_items()[qid]
    call = item["expected_call"]
    assert call["name"] == "make_plan"
    assert call["input"]["starting_points"] == {"programming": start}
    content = tb.run(call["name"], dict(call["input"], total_credits_earned=None)).content
    assert content["feasible"] is True
    assert content["starting_points"] == [{"id": "programming", "start": start, "assumed": False}]
    planned = [c for q in content["plan"]["quarters"] for c in q["courses"]]
    assert set(item["answer_must_mention"]) <= set(planned)
    assert planned[0] == start


# ---------------------------------------------------------------- AC-27: reply limit

@pytest.mark.parametrize("kwargs,limit", [({}, 2048), ({"max_tokens": 77}, 77),
                                          ({"max_tokens": 1024}, 1024)],
                         ids=["default", "custom", "old-default"])
def test_ac27_every_api_call_sends_the_reply_limit(tb, kwargs, limit):
    """A tool call, then an answer: both API calls carry the same max_tokens."""
    replies = [
        SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(
            type="tool_use", id="t1", name="get_course", input={"course_id": "CSE 332"})]),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(
            type="text", text="CSE 332 is a course [1].")]),
    ]
    sent = []

    def create(**kw):
        sent.append(kw["max_tokens"])
        return replies[len(sent) - 1]

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    answer = Agent(tb, client=client, **kwargs).ask("What is CSE 332?")
    assert answer.status == "answered"
    assert sent == [limit, limit]
