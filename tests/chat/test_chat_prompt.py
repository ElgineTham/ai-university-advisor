"""AC-5 of specs/chat-page.md: the agent prompt covers follow-ups, calling the tools again and
CHAT, and keeps the older rules. A wording heuristic, not exact text."""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT


def units(prompt):
    """Sentences and bullets with hard line wraps joined."""
    split = r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)"
    return [" ".join(p.replace("\u2019", "'").split()) for p in re.split(split, prompt) if p.strip()]


def has(pattern, s):
    return re.search(pattern, s, re.I) is not None


EARLIER = (r"follow[- ]?ups?\b|\b(?:earlier|previous|prior) (?:messages?|conversation|turns?|"
           r"exchanges?|chat)\b|\bconversation (?:history|so far)\b")
CARRY = r"\b(?:carry|carried|keep|remember|retain|reuse|re-use|still appl\w+|continue to \w+|stays?)\b"
UNLESS = r"\b(?:unless|until)\b"
TOOLS = r"\btools?\b"
AGAIN = r"\b(?:again|afresh|anew|fresh|re-?call|re-?run)\b"
NEW_TURN = (r"\b(?:earlier|previous|prior)\b|\bnew (?:reply|answer|question|message|turn)\b|"
            r"follow[- ]?up|\b(?:each|every) (?:new )?(?:reply|answer|question|turn|message)\b")
CHAT_START = (r"(?i:start|begin|prefix)\w*\b[^.]{0,40}\bCHAT\b|\bCHAT\b[^.]{0,30}(?i:first word|"
              r"at the start)|(?i:reply(?: with)?) (?:the word )?[\"'`]?CHAT\b")
LENGTH = (r"\b(?:one or two|1 or 2|1-2|1 to 2|one to two) (?:short )?sentences\b|"
          r"\b(?:at most|no more than|up to) (?:two|2) (?:short )?sentences\b|"
          r"\bsentence or two\b")
NEGATION = r"\b(?:never|not|no|without)\b|n't\b"
FACTS = r"\b(?:course|plan|policy|policies)\b"


def missing_elements(prompt):
    us = units(prompt)
    windows = [" ".join(us[max(0, i - 1):i + 2]) for i in range(len(us))]
    zone = set()
    for i, u in enumerate(us):
        if re.search(r"\bCHAT\b", u):
            zone.update(range(max(0, i - 1), min(len(us), i + 3)))
    chat = [us[i] for i in sorted(zone)]
    chat_text = " ".join(chat)

    found = {
        "follow-ups": any(has(EARLIER, u) for u in us),
        "carry over": any(has(CARRY, w) and has(UNLESS, w) for w in windows),
        "tools again": any(has(TOOLS, u) and has(AGAIN, u) and has(NEW_TURN, w)
                           for u, w in zip(us, windows)),
        "CHAT prefix": any(re.search(CHAT_START, u) for u in us),
        "CHAT occasions": bool(chat) and has(r"greet|\bhello\b", chat_text)
                          and has(r"thank", chat_text)
                          and has(r"what (?:it|you) can\b|capabilit|what (?:it|you) (?:does|do)\b",
                                  chat_text),
        "CHAT length": has(LENGTH, chat_text),
        # the sentence itself, or the one before it, must be about CHAT
        "CHAT no facts": any(has(NEGATION, u) and has(FACTS, u)
                             and re.search(r"\bCHAT\b", " ".join(us[max(0, i - 1):i + 1]))
                             for i, u in enumerate(us)),
    }
    return [k for k, ok in found.items() if not ok]


SAMPLES = {
    "spec-like": {
        "follow-ups": "Use the earlier messages to understand follow-ups.",
        "carry over": "Carry over what the student said (quarters, limits, completed courses) "
                      "unless they change it.",
        "tools again": "Call the tools again for any fact or plan in the new reply, because "
                       "earlier tool results and citation numbers aren't available.",
        "CHAT prefix": "For small talk, reply starting with the word CHAT.",
        "CHAT occasions": "CHAT is for greetings, thanks and questions about what you can do.",
        "CHAT length": "A CHAT answer is one or two sentences.",
        "CHAT no facts": "Never put course, plan or policy facts in a CHAT answer.",
    },
    "reworded": {
        "follow-ups": "- A short question may be a follow-up to the conversation.",
        "carry over": "- Keep the student's quarters and\n  limits until they give new ones.",
        "tools again": "- Old tool output is gone, so for each new answer run the tool afresh.",
        "CHAT prefix": "- Small talk: begin your response with CHAT.",
        "CHAT occasions": "- CHAT covers a hello, a thank-you, or being asked about your "
                          "capabilities.",
        "CHAT length": "- Keep CHAT to a sentence or two.",
        "CHAT no facts": "- A CHAT response must not contain course or policy information.",
    },
}
ELEMENTS = list(SAMPLES["spec-like"])


@pytest.mark.parametrize("name", SAMPLES)
def test_ac5_matcher_accepts_good_samples(name):
    assert missing_elements("\n".join(SAMPLES[name].values())) == []


@pytest.mark.parametrize("name", SAMPLES)
@pytest.mark.parametrize("removed", ELEMENTS)
def test_ac5_matcher_rejects_a_missing_element(name, removed):
    prompt = "\n".join(v for k, v in SAMPLES[name].items() if k != removed)
    assert missing_elements(prompt) == [removed]


def test_ac5_matcher_is_not_fooled_by_the_old_rules():
    old = ("Use the tools, never your memory. If a plan is infeasible, call make_plan again. "
           "Reply ASK and one short question. Never make up courses or deadlines.")
    assert missing_elements(old) == ELEMENTS


def test_ac5_system_prompt_covers_the_chat_rules():
    assert missing_elements(AGENT_SYSTEM_PROMPT) == []


@pytest.mark.parametrize("needle", [
    "REFUSE", "ASK", "AU2026", "make_plan", "starting_points", "lowest_credit_limit",
    "without_summer", "with_summer", "last_course_quarter", "18", "transcript", "GPA", "Allen"])
def test_ac5_older_rules_stay(needle):
    assert needle.lower() in AGENT_SYSTEM_PROMPT.lower()


def test_ac5_citation_rule_stays():
    assert re.search(r"\[(?:n|1)\]", AGENT_SYSTEM_PROMPT)
    assert re.search(r"(?i)\bcit(?:e|ation)", AGENT_SYSTEM_PROMPT)
