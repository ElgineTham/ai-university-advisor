"""AC-8 of specs/plan-facts.md: the agent prompt's rules for plans that don't fit.

Replaces AC-25 of specs/starting-course.md. The matcher checks for the named tokens and three
instructions, not for particular wording.
"""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT


def units(text):
    """Sentences and bullets, lower-cased, with hard line wraps joined."""
    split = r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)"
    return [" ".join(p.replace("\u2019", "'").split()).lower() for p in re.split(split, text) if p.strip()]


TOKENS = [("lowest_credit_limit", r"lowest_credit_limit"),
          ("without_summer", r"without_summer"),
          ("with_summer", r"\bwith_summer\b"),
          ("last_course_quarter", r"last_course_quarter"),
          ("18", r"\b18\b"),
          ("facts", r"\bfacts\b")]


def missing_elements(prompt):
    """The AC-8 elements that `prompt` lacks."""
    us = units(prompt)
    whole = " ".join(us)
    missing = [name for name, pattern in TOKENS if not re.search(pattern, whole)]

    infeasible = re.compile(
        r"infeasible|feasible\W{0,6}(?:is |comes back |returns )?\W?false|"
        r"(?:\bnot|n't)\s+(?:be\s+)?feasible|(?:\bnot|n't|cannot)\s+(?:\w+\s+)?fit")
    act = re.compile(r"\b(?:again|retry|re-run|rerun|try|call|read|check)\b")
    if not any(infeasible.search(u) and act.search(" ".join(us[i:i + 3])) for i, u in enumerate(us)):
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


# Two differently worded good prompts, split into parts that each carry one element.
SAMPLES = {
    "spec-like": {
        "infeasible": "When make_plan returns feasible: false, call it again before answering.",
        "lowest_credit_limit": "Start from lowest_credit_limit.",
        "without_summer": "Try no summer at the without_summer limit.",
        "with_summer": "Try summer at the with_summer limit.",
        "18": "Do not build a plan above 18 credits unless the student agreed.",
        "respect limits": "Never exceed or override a credit limit or summer preference the "
                          "student stated.",
        "only": "Say something is the only way, or impossible, only if the result shows it.",
        "last_course_quarter": "Say when courses end from last_course_quarter.",
        "facts": "Take these statements from facts.",
    },
    "reworded": {
        "infeasible": "- If a plan is not feasible, retry before answering.",
        "lowest_credit_limit": "- The lowest_credit_limit object says what works.",
        "without_summer": "- Its without_summer number is for no summers.",
        "with_summer": "- Its with_summer number is for\n  summers.",
        "18": "- Above 18 needs their agreement first.",
        "respect limits": "- Do not go above a credit maximum they gave you.",
        "only": "- Don\u2019t call one choice the \"only\" one unless the data shows that.",
        "last_course_quarter": "- The last_course_quarter value is when named courses end.",
        "facts": "- Quote dates from the facts block.",
    },
}

REPLACEMENTS = {
    "lowest_credit_limit": "the smallest limit",
    "without_summer": "first",
    "with_summer": "second",
    "last_course_quarter": "final",
    "18": "a high number of",
    "facts": "tool's",
}


def joined(name):
    return "\n".join(SAMPLES[name].values())


@pytest.mark.parametrize("name", SAMPLES)
def test_ac8_matcher_accepts_good_samples(name):
    assert missing_elements(joined(name)) == []


@pytest.mark.parametrize("name", SAMPLES)
@pytest.mark.parametrize("removed", [t for t, _ in TOKENS])
def test_ac8_matcher_rejects_a_missing_token(name, removed):
    text = re.sub(dict(TOKENS)[removed], REPLACEMENTS[removed], joined(name))
    assert missing_elements(text) == [removed]


@pytest.mark.parametrize("name", SAMPLES)
@pytest.mark.parametrize("removed", ["infeasible", "respect limits", "only"])
def test_ac8_matcher_rejects_a_missing_instruction(name, removed):
    text = "\n".join(v for k, v in SAMPLES[name].items() if k != removed)
    assert missing_elements(text) == [removed]


def test_ac8_matcher_is_not_fooled_by_unrelated_text():
    text = ("Do not reply with ASK only because the student hasn't said. Call recommended courses "
            "recommended, never required. If a plan is infeasible, say so. AU2018, 180 credits.")
    assert missing_elements(text) == [t for t, _ in TOKENS] + ["infeasible", "respect limits", "only"]


def test_ac8_system_prompt_has_the_plan_rules():
    assert missing_elements(AGENT_SYSTEM_PROMPT) == []


@pytest.mark.parametrize("needle", ["starting_points", "REFUSE", "ASK", "make_plan"])
def test_ac8_unrelated_rules_stay(needle):
    assert needle in AGENT_SYSTEM_PROMPT


def test_ac8_citation_rule_stays():
    assert re.search(r"\[(?:n|1)\]", AGENT_SYSTEM_PROMPT)
    assert re.search(r"(?i)\bcit(?:e|ation)", AGENT_SYSTEM_PROMPT)
