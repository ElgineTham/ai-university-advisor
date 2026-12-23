"""AC-32 of specs/chat-page.md: prompt rules, each tied to the rule it belongs to.
Wording heuristics, not exact text."""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT

NEGATION = r"\b(?:never|not|no|neither|avoid|instead of|rather than)\b|n't\b"


def has(pattern, s):
    return re.search(pattern, s, re.I) is not None


def blocks(prompt):
    """Paragraphs and list items, with hard line wraps joined."""
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", prompt.replace("\u2019", "'"))
    return [" ".join(p.split()) for p in parts if p.strip()]


def sentences(block):
    block = re.sub(r"\be\.g\.", "eg", re.sub(r"\bi\.e\.", "ie", block))
    return re.split(r"(?<=[.!?])\s+", block)


# ------------------------------------------------------------------ tool calls take both codes

TOOL_CALL = (r"\bcall(?:s|ed|ing)?\b[^.]{0,40}\btools?\b|\btools?[- ](?:calls?|inputs?|"
             r"arguments?|parameters?)\b|\b(?:in|to|with) (?:the |a )?tools?\b|make_plan")
QUARTERS = r"\bquarters?\b|\b(?:AU|WI|SP|SU)20\d\d\b"
REQUIREMENTS = r"\b(?:requirements?|categor(?:y|ies)|areas?)\b|(?-i:\b(?:RSN|SSc|NSc|AoI|DIV)\b)"


def tool_codes_covered(prompt):
    return any(has(TOOL_CALL, s) and has(r"\bcodes?\b|abbreviat|short forms?", s)
               and has(QUARTERS, s) and has(REQUIREMENTS, s)
               for b in blocks(prompt) for s in sentences(b))


# ------------------------------------------------------------------ the CHAT rule excludes both

OCCASIONS = r"greet|\bhello\b|thank|what (?:it|you) can\b|capabilit"
REFERS_BACK = r"\b(?:these|those|them|they|such|here|this)\b"


def chat_rule_excludes_refusals(prompt):
    for b in blocks(prompt):
        if not (re.search(r"\bCHAT\b", b) and has(OCCASIONS, b)):
            continue  # not the CHAT rule
        for s in sentences(b):
            about_chat = (re.search(r"\bCHAT\b", s) or has(OCCASIONS, s)
                          or has(REFERS_BACK, s))
            if (about_chat and has(NEGATION, s) and re.search(r"\bREFUSE\b", s)
                    and re.search(r"\bOFFTOPIC\b", s)):
                return True
    return False


# ------------------------------------------------------------------ fits, not feasible

FIELD_TALK = r"\b(?:internal|fields?|JSON|keys?|variables?)\b"


def says_fits_not_feasible(prompt):
    ss = [s for b in blocks(prompt) for s in sentences(b)]
    for i, s in enumerate(ss):
        # the field-names rule mentions `feasible` too; it is a different rule
        if not (has(r"\bfeasible\b", s) and has(NEGATION, s)) or has(FIELD_TALK, s):
            continue
        near = " ".join(ss[max(0, i - 1):i + 2])
        if has(r"\bfits\b", near) and has(r"\b(?:doesn't|does not) fit\b", near):
            return True
    return False


# ------------------------------------------------------------------ matcher proofs

OTHER_RULES = (
    "- Reply OFFTOPIC to questions unrelated to UW CS advising, not REFUSE.\n"
    "- Reply REFUSE only for personal records, never OFFTOPIC.\n"
    "- Never mention internal field names such as `facts` or `feasible`.\n"
    "- Keep course codes such as CSE 403.\n"
    "- Never put course facts in a CHAT reply.\n")

GOOD = {
    tool_codes_covered: [
        "- Keep using the quarter codes and the requirement codes when calling tools.",
        "- Tool inputs still take codes, both for quarters (AU2026) and requirements (RSN).",
        "- In make_plan, use the short codes for each\n  quarter and requirement.",
    ],
    chat_rule_excludes_refusals: [
        "- Reply CHAT to greetings and thanks; do not use REFUSE or OFFTOPIC for them.",
        "- Small talk such as a hello gets CHAT. Never answer these with REFUSE or OFFTOPIC.",
        "- Greetings, thanks and capability questions get CHAT, not\n  REFUSE or OFFTOPIC.",
    ],
    says_fits_not_feasible: [
        '- Never say "feasible" in a reply: a plan "fits" or "doesn\'t fit".',
        '- Say a plan fits or does not fit, rather than calling it feasible.',
        "- A plan \u201cfits\u201d or \u201cdoesn\u2019t fit\u201d. Don't use the word feasible.",
    ],
}

BAD = {
    tool_codes_covered: [
        "- Keep using the quarter codes when calling tools.",
        "- Keep using the requirement codes when calling tools.",
        "- Keep using the quarter codes when calling tools. Write requirement codes in replies.",
        "- Write each quarter and requirement name in full, not as codes.",
    ],
    chat_rule_excludes_refusals: [
        "- Reply CHAT to greetings and thanks.",
        "- Reply CHAT to greetings and thanks; do not use REFUSE for them.",
        "- Reply CHAT to greetings and thanks; do not use OFFTOPIC for them.",
        "- Reply CHAT to greetings and thanks.\n- Do not use REFUSE or OFFTOPIC for them.",
        "Reply CHAT to greetings and thanks. Use OFFTOPIC for unrelated questions, not REFUSE.",
    ],
    says_fits_not_feasible: [
        "- Never use the word feasible in a reply.",
        '- A plan "fits" or "doesn\'t fit".',
        '- A plan "fits" or "doesn\'t fit".\n- Never mention field names such as `feasible`.',
        '- Never say feasible: a plan "fits".',
    ],
}


def cases(table):
    return [pytest.param(check, text, id=f"{check.__name__}-{i}")
            for check, texts in table.items() for i, text in enumerate(texts)]


@pytest.mark.parametrize("check, rule", cases(GOOD))
def test_ac32_matcher_accepts_good_samples(check, rule):
    assert check(OTHER_RULES + rule)


@pytest.mark.parametrize("check, rule", cases(BAD))
def test_ac32_matcher_rejects_bad_samples(check, rule):
    assert not check(OTHER_RULES + rule)


def test_ac32_tool_call_rule_covers_quarter_and_requirement_codes():
    assert tool_codes_covered(AGENT_SYSTEM_PROMPT)


def test_ac32_chat_rule_excludes_refuse_and_offtopic():
    assert chat_rule_excludes_refusals(AGENT_SYSTEM_PROMPT)


def test_ac32_prompt_says_fits_instead_of_feasible():
    assert says_fits_not_feasible(AGENT_SYSTEM_PROMPT)

# AC-33 (credit totals) is now the first note of make_plan's result
# (specs/credit-logic-in-code.md), tested in tests/credit_logic/test_cl_results.py.
