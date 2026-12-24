"""Prompt wording (specs/orchestrator.md, "Prompts"), ignoring line breaks and list layout."""
import re

from advisor.agent import AGENT_SYSTEM_PROMPT

from orch_helpers import prompt

MINIMAL = ("Use absolutely minimal thinking, however long or hard the request is. Go on instinct "
           "and reply immediately. Even one line of thinking is a noticeable delay. The one "
           "exception is arithmetic that takes several steps: always work that out in your "
           "thinking, using only numbers. Your reply should still be complete.")
ROUTE = (
    "You are the front desk of an advising assistant for University of Washington CS B.S. "
    "students. For each student message do exactly one of these: (1) Greetings, thanks and "
    "questions about what you can do: reply starting with the word CHAT, then one or two "
    "sentences. You can help with course facts, prerequisites, degree plans, requirements and "
    "applying to the major. Never state a course, plan, credit or policy fact yourself. (2) "
    "Needs personal records or adviser actions (transcripts, GPA, add codes, petitions, holds): "
    "reply starting with REFUSE. (3) Unrelated to UW CS advising, and not about another UW "
    "major: reply with the single word OFFTOPIC. Judge follow-ups by the earlier messages. (4) "
    "Asks for a degree plan, the requirements or the admission rules of a different major: reply "
    "with the single word OTHERMAJOR. Comparing majors, applying to CS, and courses of any "
    "department are not this. (5) Asks for a plan but the start or "
    "graduation quarter is unknown: reply starting with ASK, then one short question. (6) "
    "Everything else, however simple it looks: call hand_off and write no text.")
ADVISOR = ("In this step you only gather information; another agent writes the reply. Call every "
           "tool needed for a complete answer, following the rules above. When you have "
           "everything, reply with the single word DONE. Never write the answer itself.")
WRITE = ("The tools have already been run for you. Their results, with source numbers, are in "
         "the last message. You cannot call tools now. Write the final reply to the student from "
         "those results. If something is missing, say what you could not find.")


def norm(s):
    s = re.sub(r"(?<!\S)(?:\(\d\)|\d[.)]|[-*\u2022])(?=\s)", " ", s)
    return " ".join(s.split())


def test_contract_minimal_thinking():
    assert norm(prompt("MINIMAL_THINKING")) == norm(MINIMAL)


def test_contract_route_prompt():
    assert norm(prompt("ROUTE_PROMPT")) == norm(ROUTE + " " + MINIMAL)


def test_contract_advisor_prompt():
    p = prompt("ADVISOR_PROMPT")
    assert p.startswith(AGENT_SYSTEM_PROMPT.rstrip())
    assert norm(p) == norm(AGENT_SYSTEM_PROMPT + "\n" + ADVISOR)


# specs/direct-from-code.md adds these two rules to the write prompt, without saying where.
PLAN_RULES = (
    "When the student asks for a plan, changes one, or you offer an option that has a plan, "
    "put its marker, such as {{PLAN_1}}, alone on its own line where the table belongs. It is "
    "replaced with the finished table. If they only ask something about a plan, answer without "
    "the marker.",
    "Never write a plan out quarter by quarter yourself, even if earlier replies in the "
    "conversation contain a table.")


def test_contract_write_prompt():
    p = prompt("WRITE_PROMPT")
    assert p.startswith(AGENT_SYSTEM_PROMPT.rstrip())
    rest = norm(p)
    for rule in PLAN_RULES:
        assert rest.count(norm(rule)) == 1, rule
        rest = rest.replace(norm(rule), "")
    assert " ".join(rest.split()) == norm(AGENT_SYSTEM_PROMPT + "\n" + WRITE + " " + MINIMAL)
