"""AC-11 of specs/credit-logic-in-code.md: AGENT_SYSTEM_PROMPT.

The rules that stay and the rules that go are compared by hash, not by text: each hash is the
first 16 hex digits of the sha256 of one paragraph or rule with whitespace collapsed, recorded
from the prompt before this change (34 rules). Messages never print the prompt.
"""
import hashlib
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT

STAY_RULES = """2a066692ebd6d5ad 49926423efbe4318 735369f1f9f3db50 5451a88745cb70a7
9bdd69e3a33b2bfd f46b2f4dc1aab9bc c475b8ca624f09e9 9ea8c24345857991 e0c0ad55ec822053
2c99a3dfa92076e3 47f8994d48aa4fce a2d4d450f3efac08 1ace763f0458d64c 71581eedf39ffd47
d67b0adf0ec6ce36 a39c65851147eef0 aa47b19e1796bbe8 3078f8ccfa0ef609 18864c5ebc7a3595""".split()
STAY_OTHER = ["589b02741a8d335d", "09e09762d2d1e809"]  # the paragraphs that aren't rules
# call make_plan again; credits or completed courses; the 12 credit rules; offer every option
REMOVED = """faa2e5e61c6400d4 3c1fda0b05a607eb 8c3c091f84d72657 35ee520766f5178b
7827cfbcf06deab3 3c797895fe83f437 9bd36fcffc841f4f e8d53190fbd94fac b342b25b38784551
3393a7a8c913bfb5 afd6d9e5988e6d8d 2579c61b5174cd14 b1620d2078f16f5f a49130cc0542722a
e7456198af2654aa""".split()


def blocks(prompt):
    return [" ".join(b.split()) for b in re.split(r"\n\s*\n|\n(?=\s*- )", prompt) if b.strip()]


def digest(block):
    return hashlib.sha256(block.encode()).hexdigest()[:16]


BLOCKS = blocks(AGENT_SYSTEM_PROMPT)
NEW = [b for b in BLOCKS if digest(b) not in STAY_RULES + STAY_OTHER]


@pytest.mark.parametrize("wanted", STAY_RULES + STAY_OTHER)
def test_ac11_staying_text_is_word_for_word(wanted):
    assert [digest(b) for b in BLOCKS].count(wanted) == 1


def test_ac11_removed_rules_are_gone():
    assert sorted({digest(b) for b in BLOCKS} & set(REMOVED)) == []


@pytest.mark.parametrize("needle", [
    "completed_credits", "not_used_yet", "earned_credits", "lowest_credit_limit",
    "without_summer", "with_summer"])
def test_ac11_no_trace_of_the_replaced_rules(needle):
    found = needle in AGENT_SYSTEM_PROMPT.replace("`", "")
    assert not found, needle


def test_ac11_at_most_24_rules():
    n = sum(line.startswith("- ") for line in AGENT_SYSTEM_PROMPT.splitlines())
    assert 20 <= n <= 24, n


# ---------------------------------------------------------------- the new rules

NEG = r"(?:\b(?:never|not|no|without|nor|neither)\b|n't\b)"


def has(pattern, s):
    return re.search(pattern, s, re.I) is not None


def sentences(prompt):
    for b in blocks(prompt.replace("\u2019", "'").replace("`", "")):
        yield b, re.split(r"(?<=[.!?])\s+", b)


def rule(prompt, anchor):
    """The sentences of the rules that mention `anchor`."""
    return [s for b, ss in sentences(prompt) if has(anchor, b) for s in ss]


def negated(s, verb, span=40):
    return has(NEG + r"[^.;:,]{0," + str(span) + r"}?(?:" + verb + ")", s)


def affirmed(s, verb):
    return any(not has(NEG, re.split(r"[,;:]", s[:m.start()])[-1][-30:])
               for m in re.finditer(verb, s, re.I))


SAID = r"what the student (?:has )?(?:said|says|told|reported|stated)|the student's own (?:words|numbers)"


def reports_what_was_said(p):
    return any(has(SAID, s) and affirmed(s, r"\b(?:report|pass|give|send|enter|copy)\b")
               for s in rule(p, "make_plan"))


def includes_earlier_messages(p):
    return any(has(SAID, s) and affirmed(s, r"\b(?:earlier|previous(?:ly)?|before)\b")
               for s in rule(p, "make_plan"))


def never_does_the_arithmetic(p):
    return any(has(r"\b(?:never|don't|do not|not)\s+(?:\w+\s+){0,2}?(?:add|sum|subtract|correct|"
                   r"adjust|change)\b", s)
               and has(r"\b(?:add|sum)\b", s) and has(r"\b(?:subtract|deduct)\b", s)
               and has(r"\b(?:correct|adjust|change)\b", s) and has(r"\bcredits?\b", s)
               for s in rule(p, "make_plan"))


def does_not_call_again(p):
    return any(negated(s, r"\bcall\b[^.;:]{0,20}\bagain|\bretry|\bcall make_plan")
               for s in rule(p, "ask_student"))


def replies_ask(p):
    return any(re.search(r"\bASK\b", s) and affirmed(s, r"\b(?:reply|start|begin|answer)\w*")
               for s in rule(p, "ask_student"))


def asks_that_question(p):
    return any(re.search(r"\bASK\b", s)
               and has(r"\b(?:that|the same|its|the given|that exact) question\b|"
                       r"\bfollowed by (?:the )?(?:question|text of ask_student|ask_student)", s)
               for s in rule(p, "ask_student"))


def follows_every_note(p):
    return any(affirmed(s, r"\b(?:follow|obey|act on|do|apply|carry out)\b")
               and has(r"\b(?:every|each|all)\b", s) for s in rule(p, r"\bnotes\b"))


def does_not_quote_notes(p):
    return any(negated(s, r"\bquot\w*") for s in rule(p, r"\bnotes\b"))


def does_not_mention_notes(p):
    return any(has(NEG + r"[^.;]{0,50}?\bmention\w*", s) for s in rule(p, r"\bnotes\b"))


def offer_sentences(p):
    return [s for s in rule(p, r"\boptions\b") if affirmed(s, r"\boffer\b")]


def offers_each_option(p):
    return any(has(r"\b(?:each|every|all)\b", s) for s in offer_sentences(p))


def except_ruled_out(p):
    return any(has(r"(?:hasn't|has not|haven't|not|n't)\s+(?:already )?(?:ruled out|rejected|"
                   r"excluded|declined)|\bunless\b[^.;]{0,30}\b(?:ruled|rule) (?:it |them )?out", s)
               for s in offer_sentences(p))


def with_the_credit_limit(p):
    return any(has(r"\bcredit limit\b", s) for s in offer_sentences(p))


def no_plan_only_the_credits(p):
    return any(has(r"\bno plan\b|\bwithout a plan\b|\bplan is (?:null|missing)\b|\bhas none\b", s)
               and has(r"\bonly\b", s) and has(r"credits? (?:per|a|each) quarter", s)
               and has(r"\bsay\b|\btell\b|\bstate\b|\bgive\b", s)
               for s in rule(p, r"\boptions\b"))


def claims_need_facts(p):
    return any(has(r"\bonly way\b", s) and has(r"\blowest\b", s) and has(r"\bimpossible\b", s)
               and has(r"\b(?:only (?:if|when)|unless)\b[^.;]{0,20}\bfacts\b", s)
               for s in rule(p, r"\boptions\b|\bfacts\b"))


CHECKS = [reports_what_was_said, includes_earlier_messages, never_does_the_arithmetic,
          does_not_call_again, replies_ask, asks_that_question, follows_every_note,
          does_not_quote_notes, does_not_mention_notes, offers_each_option, except_ruled_out,
          with_the_credit_limit, no_plan_only_the_credits, claims_need_facts]

R1 = ("- In make_plan, report what the student said, now or earlier in the conversation. Never "
      "add, subtract or correct credits yourself.")
R2 = ("- If a result has ask_student, don't call make_plan again: reply starting with the word "
      "ASK, followed by that question.")
R3 = "- Follow every item in a result's notes, without quoting the notes or mentioning them."
R4 = ("- If a result has options, offer each one the student hasn't ruled out, with its credit "
      "limit; when it has no plan, only say how many credits per quarter it needs. Say something "
      "is the only way, the lowest limit, or impossible only if facts shows it.")
SPEC = [R1, R2, R3, R4]
REWORDED = [
    "- When you call make_plan, pass on what the student told you, in this message or a previous "
    "one. Do not add, subtract or adjust any credits yourself.",
    "- When a result contains ask_student, do not call make_plan again. Begin your reply with "
    "ASK and then ask that question.",
    "- Act on all of the notes in a result. Never quote them, and don't mention that they exist.",
    "- When there are options, offer every one the student has not rejected, giving its credit "
    "limit. For an option without a plan, only state the credits per quarter it requires. Never "
    "call something the only way, the lowest limit or impossible unless facts shows that.",
]
FILLER = "- Use the tools, never your memory.\n- Keep course codes such as CSE 403.\n"

MUTATIONS = [
    (reports_what_was_said, 0, "report what the student said", "work out what the student has"),
    (reports_what_was_said, 0, "report what", "don't report what"),
    (includes_earlier_messages, 0, ", now or earlier in the conversation", ""),
    (never_does_the_arithmetic, 0, "Never add", "Always add"),
    (never_does_the_arithmetic, 0, "add, subtract or correct", "add or correct"),
    (never_does_the_arithmetic, 0, " Never add, subtract or correct credits yourself.", ""),
    (does_not_call_again, 1, "don't call make_plan again", "call make_plan again"),
    (does_not_call_again, 1, "don't call make_plan again: ", ""),
    (replies_ask, 1, "reply starting with", "don't reply starting with"),
    (replies_ask, 1, "the word ASK", "a greeting"),
    (asks_that_question, 1, ", followed by that question", ""),
    (asks_that_question, 1, "that question", "your own question"),
    (follows_every_note, 2, "Follow every item", "Ignore every item"),
    (follows_every_note, 2, "Follow every", "Don't follow every"),
    (follows_every_note, 2, "every item", "the first item"),
    (does_not_quote_notes, 2, "without quoting", "quoting"),
    (does_not_mention_notes, 2, "without quoting the notes or mentioning them",
     "quoting the notes and mentioning them"),
    (does_not_mention_notes, 2, " or mentioning them", ""),
    (offers_each_option, 3, "offer each one", "don't offer each one"),
    (offers_each_option, 3, "offer each one", "offer one"),
    (except_ruled_out, 3, " the student hasn't ruled out", ""),
    (except_ruled_out, 3, "hasn't ruled out", "has ruled out"),
    (with_the_credit_limit, 3, ", with its credit limit", ""),
    (no_plan_only_the_credits, 3, "when it has no plan, only say how many credits per quarter "
     "it needs", "when it has no plan, make one up"),
    (no_plan_only_the_credits, 3, "only say", "also list the courses and say"),
    (claims_need_facts, 3, "only if facts shows it", "whenever it seems so"),
    (claims_need_facts, 3, "only if facts shows it", "even if facts doesn't show it"),
    (claims_need_facts, 3, " Say something is the only way, the lowest limit, or impossible only "
     "if facts shows it.", ""),
]


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("rules", [SPEC, REWORDED], ids=["spec", "reworded"])
def test_ac11_matcher_accepts(rules, check):
    assert check(FILLER + "\n".join(rules))


@pytest.mark.parametrize("check,i,old,new", MUTATIONS,
                         ids=[f"{m[0].__name__}-{n}" for n, m in enumerate(MUTATIONS)])
def test_ac11_matcher_rejects_inverted_or_cut(check, i, old, new):
    assert old in SPEC[i]
    rules = list(SPEC)
    rules[i] = rules[i].replace(old, new)
    assert not check(FILLER + "\n".join(rules))


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac11_matcher_rejects_a_prompt_without_the_rule(check):
    assert not check(FILLER)


def test_ac11_every_check_has_a_mutation():
    assert {m[0] for m in MUTATIONS} == set(CHECKS)


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac11_prompt_has_the_new_rule(check):
    found = check(AGENT_SYSTEM_PROMPT)
    assert found, check.__name__


def test_ac11_nothing_else_was_added():
    """Every paragraph that isn't an old one belongs to one of the four new rules."""
    unexplained = [digest(b) for b in NEW
                   if not (b.startswith("- ") and any(c(b) for c in CHECKS))]
    assert unexplained == [] and 1 <= len(NEW) <= 5


@pytest.mark.parametrize("name", ["ADVISOR_PROMPT", "WRITE_PROMPT"])
@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac11_orchestrator_prompts_carry_the_new_rules(name, check):
    from orch_helpers import prompt
    found = check(prompt(name))
    assert found, check.__name__
