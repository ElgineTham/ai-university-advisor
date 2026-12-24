"""AC-6: the two new WRITE_PROMPT rules; the other prompts are unchanged."""
import hashlib

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT

from orch_helpers import prompt

# sha256 of the prompts before the change for specs/direct-from-code.md.
UNCHANGED = {
    "AGENT_SYSTEM_PROMPT": "96ca691850a5d8e26b8e2510f11c7c07d2afe1d0f4aed4549496c7edeaa06aeb",
    # specs/major-choice.md changes this one: the old text with its two replacements.
    "ROUTE_PROMPT": "02d0b5431ca7e2e185dd41acabeded4600109428ccbb8b68af11c504d8adfbfc",
}
MARKER_RULE = (
    "When the student asks for a plan, changes one, or you offer an option that has a plan, "
    "put its marker, such as {{PLAN_1}}, alone on its own line where the table belongs. It is "
    "replaced with the finished table. If they only ask something about a plan, answer without "
    "the marker.")
NO_RETYPING_RULE = (
    "Never write a plan out quarter by quarter yourself, even if earlier replies in the "
    "conversation contain a table.")
RULES = {"marker": MARKER_RULE, "no_retyping": NO_RETYPING_RULE}


def flat(s):
    """Line breaks, list bullets, backticks and curly quotes don't matter."""
    s = s.replace("`", "").replace("\u2019", "'")
    return " ".join(w for w in s.split() if w not in ("-", "*", "\u2022"))


def has_rule(text, name):
    return flat(RULES[name]) in flat(text)


@pytest.mark.parametrize("name", UNCHANGED)
def test_ac6_prompt_is_unchanged(name):
    value = AGENT_SYSTEM_PROMPT if name == "AGENT_SYSTEM_PROMPT" else prompt(name)
    assert hashlib.sha256(value.encode()).hexdigest() == UNCHANGED[name]


@pytest.mark.parametrize("name", RULES)
def test_ac6_write_prompt_has_the_rule(name):
    assert has_rule(prompt("WRITE_PROMPT"), name)


@pytest.mark.parametrize("name", RULES)
@pytest.mark.parametrize("other", ["AGENT_SYSTEM_PROMPT", "ADVISOR_PROMPT", "ROUTE_PROMPT"])
def test_ac6_the_rule_is_only_in_the_write_prompt(other, name):
    value = AGENT_SYSTEM_PROMPT if other == "AGENT_SYSTEM_PROMPT" else prompt(other)
    assert not has_rule(value, name) and "{{PLAN_" not in value


BROKEN = [
    ("marker", ""),
    ("marker", MARKER_RULE.replace("put its marker", "don't put its marker")),
    ("marker", MARKER_RULE.replace("alone on its own line", "inside a sentence")),
    ("marker", MARKER_RULE.replace(", changes one", "")),
    ("marker", MARKER_RULE.replace(", or you offer an option that has a plan", "")),
    ("marker", MARKER_RULE.replace("answer without the marker", "answer with the marker")),
    ("marker", MARKER_RULE.split(" If they only")[0]),
    ("no_retyping", ""),
    ("no_retyping", NO_RETYPING_RULE.replace("Never write", "Always write")),
    ("no_retyping", NO_RETYPING_RULE.replace("even if", "unless")),
    ("no_retyping", NO_RETYPING_RULE.split(", even")[0] + "."),
]


@pytest.mark.parametrize("name,broken", BROKEN, ids=[str(i) for i in range(len(BROKEN))])
def test_ac6_the_matcher_rejects_a_removed_or_inverted_rule(name, broken):
    assert broken != RULES[name]
    others = " ".join(v for k, v in RULES.items() if k != name)
    assert has_rule(f"- {RULES[name]}\n- {others}", name)
    assert not has_rule(f"- {broken}\n- {others}", name)
