"""AC-14 (system prompt), AC-15 (argument accuracy), AC-25 and AC-27 for specs/starting-course.md."""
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
    content = tb.run(call["name"], call["input"]).content
    assert content["feasible"] is True
    assert content["starting_points"] == [{"id": "programming", "start": start, "assumed": False}]
    planned = [c for q in content["plan"]["quarters"] for c in q["courses"]]
    assert set(item["answer_must_mention"]) <= set(planned)
    assert planned[0] == start


# ---------------------------------------------------------------- AC-25: plans that don't fit

def units(text):
    """Sentences and bullets, lower-cased, with hard line wraps joined."""
    split = r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)"
    return [" ".join(p.replace("\u2019", "'").split()).lower() for p in re.split(split, text) if p.strip()]


def missing_elements(prompt):
    """The AC-25 elements that `prompt` lacks."""
    us = units(prompt)
    whole = " ".join(us)
    missing = [name for name, pattern in (("max_credits", r"max_credits"), ("18", r"\b18\b"),
                                          ("include_summer", r"include_summer"))
               if not re.search(pattern, whole)]

    infeasible = re.compile(
        r"infeasible|feasible\W{0,6}(?:is |comes back |returns )?\W?false|"
        r"(?:\bnot|n't)\s+(?:be\s+)?feasible|(?:\bnot|n't|cannot)\s+(?:\w+\s+)?fit")
    retry = re.compile(r"\b(?:again|retry|re-run|rerun|try)\b|max_credits|include_summer")
    # the instruction: a plan that doesn't fit, followed closely by something to try
    if not any(infeasible.search(u) and retry.search(" ".join(us[i:i + 3])) for i, u in enumerate(us)):
        missing.append("infeasible")

    keep = re.compile(
        r"\b(?:respect|honou?r|obey|abide by|stick to|stick with|keep to|keep within|stay within)\b|"
        r"(?:\bnever\b|\bnot\b|n't\b)\s+(?:\w+\s+){0,2}?(?:exceed|override|overrule|go over|go above|"
        r"go beyond|raise|increase|change|relax|break|ignore)")
    what = re.compile(r"limit|preference|\bmax(?:imum)?\b|\bcap\b|credit|summer")
    whose = re.compile(r"student|\bthey\b|\btheir\b|\bstated\b|\bgave\b|\bsaid\b|\basked\b")
    if not any(keep.search(u) and what.search(u) and whose.search(u) for u in us):
        missing.append("respect limits")

    claim = re.compile(r"\bonly (?:way|option|path|choice|solution|route|possibility)\b|"
                       r"[\"'`]only\b|\bimpossible\b")
    guard = re.compile(r"\b(?:never|not|no|unless|until|before|after|avoid|without|only if|only when)\b|n't\b")
    if not any(claim.search(u) and guard.search(u) for u in us):
        missing.append("only")
    return missing


# Two differently worded good prompts, split into the parts that each carry one element.
SAMPLES = {
    "spec-like": {
        "infeasible": "When make_plan returns feasible: false, do the following.",
        "max_credits+18": "If the student gave no credit limit, call make_plan again with "
                          "max_credits: 18 and without summer.",
        "include_summer": "If the student didn't rule out summer, also try include_summer: true "
                          "with the original credit limit.",
        "respect limits": "Respect any credit limit or summer preference the student stated. "
                          "Never exceed or override it.",
        "only": "Offer every option that worked, and never say something is the only way, or is "
                "impossible, unless the alternatives were tried.",
    },
    "reworded": {
        "infeasible": "- If a plan is not feasible, retry before answering.",
        "max_credits+18": "- With no stated cap, set max_credits to\n  18 and try again.",
        "include_summer": "- Unless they ruled summers out, also try include_summer=true.",
        "respect limits": "- Do not go above a credit maximum they gave you.",
        "only": "- Don\u2019t call one choice the \"only\" one before you've tried the others.",
    },
}


@pytest.mark.parametrize("name", SAMPLES)
def test_ac25_matcher_accepts_good_samples(name):
    assert missing_elements("\n".join(SAMPLES[name].values())) == []


@pytest.mark.parametrize("name", SAMPLES)
@pytest.mark.parametrize("removed,old,new", [
    ("max_credits", r"max_credits", "the limit"),
    ("18", r"\b18\b", "a higher number"),
    ("include_summer", r"include_summer", "summer terms"),
])
def test_ac25_matcher_rejects_a_missing_token(name, removed, old, new):
    text = re.sub(old, new, "\n".join(SAMPLES[name].values()))
    assert missing_elements(text) == [removed]


@pytest.mark.parametrize("name", SAMPLES)
@pytest.mark.parametrize("removed", ["infeasible", "respect limits", "only"])
def test_ac25_matcher_rejects_a_missing_instruction(name, removed):
    text = "\n".join(v for k, v in SAMPLES[name].items() if k != removed)
    assert missing_elements(text) == [removed]


def test_ac25_matcher_is_not_fooled_by_unrelated_text():
    text = ("Do not reply with ASK only because the student hasn't said. Call recommended courses "
            "recommended, never required. If a plan is infeasible, say so. AU2018, 180 credits.")
    assert missing_elements(text) == ["max_credits", "18", "include_summer", "infeasible",
                                      "respect limits", "only"]


def test_ac25_system_prompt_handles_plans_that_do_not_fit():
    assert missing_elements(AGENT_SYSTEM_PROMPT) == []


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
