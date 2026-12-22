"""No double counting of completed courses (spec: specs/completed-credits.md), AC-1 to AC-4."""
import copy
import re

import pytest

from tools_helpers import call, expect_err

BASE = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
DONE = ["PHYS 121", "MATH 124"]

# ------------------------------------------------------------------ AC-1 matcher

_NEG = r"\b(?:don't|do not|never|should not|shouldn't|must not|mustn't|no need to)"
_VERB = r"(?:include|add|count|pass|list|repeat|enter|report|put|send)"
# The negation must govern the verb directly, so "don't forget to include" does not match.
_FORBIDS = re.compile(
    rf"{_NEG}(?:\s+(?:also|separately|again))?\s+{_VERB}\b"
    rf"|(?<!not )(?<!don't )(?<!never )\b(?:exclude|omit|leave out)\b")
_PLANNER_NEGATED = re.compile(
    r"\b(?:not|never|no|cannot)\b|n't\b")


def says_no_double_counting(description):
    """True if the text says to leave completed courses' credits out AND that the planner
    counts them automatically (in the same sentence or the one after)."""
    text = description.lower().replace("\u2019", "'")
    sentences = re.split(r"(?<=[.!?])\s+", text)
    for i, sentence in enumerate(sentences):
        for clause in re.split(r"[:;,\u2014]|\s-\s|\bbecause\b|\bsince\b|\bas the\b", sentence):
            if not (_FORBIDS.search(clause) and "credit" in clause
                    and re.search(r"\bcompleted\b", clause)):
                continue
            rest = sentence.split(clause, 1)[1] + " " + " ".join(sentences[i + 1:i + 2])
            for reason in re.split(r"[.:;]", rest):
                if ("automatic" in reason
                        and re.search(r"\b(?:count|add|includ|appl|credit)", reason)
                        and not _PLANNER_NEGATED.search(reason)):
                    return True
    return False


_PREFIX = ("Optionally pass completed courses and credits already earned per gen-ed "
           "category. ")
_SUFFIX = " Returns the plan."


@pytest.mark.parametrize("sentence", [
    "Don't include credits from courses already listed in completed: the planner counts "
    "those automatically.",
    "Do not include credits for courses in completed; the planner counts them automatically.",
    "Never add credits from completed courses here, because the planner automatically "
    "counts them.",
    "Leave out credits from anything in completed. Those are counted automatically by the "
    "planner.",
    "Exclude credits of courses listed in completed, since the planner adds them "
    "automatically.",
])
def test_ac1_matcher_accepts_rewordings(sentence):
    assert says_no_double_counting(_PREFIX + sentence + _SUFFIX)


@pytest.mark.parametrize("sentence", [
    "",  # missing
    "Include credits from courses already listed in completed: the planner does not count "
    "those automatically.",
    "Include credits from courses already listed in completed.",
    "Don't forget to include credits from courses listed in completed: the planner counts "
    "those automatically.",
    "Do not exclude credits from courses listed in completed: the planner counts those "
    "automatically.",
    "Don't include credits from courses already listed in completed: the planner doesn't "
    "count those automatically.",
    "Don't include credits from courses already listed in completed: the planner never "
    "counts those automatically.",
    "Don't include credits from courses already listed in completed.",  # no reason given
    "The planner counts courses in completed automatically.",  # no instruction
    "Don't include summer quarters: the planner counts completed credits automatically.",
])
def test_ac1_matcher_rejects_missing_or_inverted(sentence):
    assert not says_no_double_counting(_PREFIX + sentence + _SUFFIX)


def test_ac1_make_plan_description_says_not_to_repeat_completed_credits(tb):
    d = {s["name"]: s for s in tb.schemas()}["make_plan"]["description"]
    assert says_no_double_counting(d), d


# ------------------------------------------------------------------ AC-2, AC-4

def _plan(tb, **extra):
    res = call(tb, "make_plan", dict(BASE, **copy.deepcopy(extra)))
    assert res.ok is True, res.content
    assert res.content["feasible"] is True
    return res.content["plan"]


def _slots(plan, code):
    return sum(q["slots"].count(code) for q in plan["quarters"])


def test_ac2_completed_courses_are_counted_without_completed_credits(tb):
    none = _plan(tb, completed=[])
    done = _plan(tb, completed=DONE)
    assert none["total_credits"] == 180
    assert done["total_credits"] == 170
    assert done["ignored_completed"] == []
    assert not set(DONE) & {c for q in done["quarters"] for c in q["courses"]}
    assert _slots(done, "NSc") <= _slots(none, "NSc")


def test_ac4_credits_from_elsewhere_still_count(tb):
    assert _plan(tb, completed=DONE, completed_credits={"SSc": 20})["total_credits"] == 150


# ------------------------------------------------------------------ AC-3 (light)
# Bad types and unknown codes are already covered in test_plan.py
# (test_ac17_make_plan_bad_shapes, test_ac20_planner_rejections_have_planner_message).

def test_ac3_negative_completed_credits_still_rejected(tb, client):
    body = dict(BASE, completed_credits={"SSc": -1})
    r = client.post("/plan", json=body)
    assert r.status_code == 422, r.json()
    res = call(tb, "make_plan", copy.deepcopy(body))
    expect_err(res, "invalid_input")
    assert res.content["message"] == r.json()["message"]
