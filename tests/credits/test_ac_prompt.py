"""AC-1, AC-2 and AC-5 of specs/area-credits.md: the prompt rules.

Same approach as test_tc_prompt.py: each matcher is proven on samples (the spec's wording and
a rewording pass; removing or inverting a part fails) before it is run on the real prompts.
"""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT
from orch_helpers import prompt as named_prompt
from test_tc_prompt import (CHECKS as TOTAL_CHECKS, FILLER, KEPT_TOTAL, NEG, R1 as T1, R2 as T2,
                            R3 as T3, R4 as T4, R5 as T5, R6 as T6, affirms, blocks,
                            does_not_retry, forbids, has, sentences)

PASS = r"\b(?:pass|put|include|send|add)\b"
COURSES = r"(?:listed |completed )?(?:courses?|classes|completed)\b"
FROM_COURSES = (r"\b(?:from|part of|in|among|covered by|counted in|come from)\s+"
                r"(?:the |those |these |their |my |its |your )?" + COURSES)
STUDENT = r"\b(?:student|they|when|if)\b"
# a sentence that only makes sense together with the one before it
FOLLOW_ON = r"^(?:so |then |in that case,? |instead,? )?(?:pass|put|don't|do not|never|leave)\b"


def units(p):
    """Each sentence, and each sentence joined with a follow-on like "Don't pass them."."""
    for b in blocks(p):
        ss = sentences(b)
        yield from ss
        for first, second in zip(ss, ss[1:]):
            if has(FOLLOW_ON, second):
                yield first + " " + second


def passed(p):
    """Sentences that say to pass the area credits."""
    return [s for s in units(p)
            if affirms(s, PASS)
            and has(r"completed_credits|\b(?:pass|put|include|send|add) (?:them|those|these|"
                    r"the(?: area)? credits)\b", s)]


def withheld(p):
    """Sentences that say not to pass the area credits."""
    return [s for s in units(p) if forbids(s, PASS)]


# ------------------------------------------------------------- rule 1

def only_unlisted_credits(p):
    outside = (r"(?:\bnot|n't)\s+(?:\w+ ){0,2}?" + FROM_COURSES +
               r"|\b(?:outside|beyond|besides|other than|on top of|in addition to)\s+"
               r"(?:the |those |these )?" + COURSES)
    never = (r"(?:\bnever|n't|\bnot)\s+" + PASS[2:-2] + r"\b[^.,;]{0,30}\bcredits (?:that (?:are|"
             r"come) )?from (?:the )?" + COURSES)
    return any(has(r"completed_credits", s)
               and ((has(r"\bonly\b", s) and has(outside, s))
                    or (has(never, s) and not has(r"\b(?:when|if)\b", s)))
               for s in units(p))


# ------------------------------------------------------------- rule 2: extra

def passes_credits_said_to_be_extra(p):
    return any(has(STUDENT, s) and has(r"\b(?:say|says|said|call|calls|state|states)\b", s)
               and affirms(s, r"(?:\bare|\bis|\bas|\bcredits|\bthey're|\bthem|\bsays?)\s+"
                              r"(?:extra|additional)\b", 15)
               for s in passed(p))


def passes_when_no_course_fits(p):
    return any(has(r"\b(?:none|no)\b[^.,;]{0,30}\b(?:courses?|classes)\b[^.,;]{0,20}"
                   r"\b(?:could|can|might|would|may)\b|\b(?:none|no)\b[^.,;]{0,30}"
                   r"\b(?:courses?|classes)\b[^.,;]{0,15}\b(?:is|are|counts?|falls?)\b", s)
               for s in passed(p))


def passes_answers_about_unused(p):
    return any(affirms(s, r"\b(?:answer\w*|repl(?:y|ies|ying)|respond\w*)\b", 15)
               and has(r"\bquestion\b|\bask\w*\b", s)
               and has(r"\bunused\b|(?:not|n't)\s+(?:yet )?used\b|not_used_yet", s)
               for s in passed(p))


# ------------------------------------------------------------- rule 3: already included

def withholds_credits_said_to_be_from_courses(p):
    return any(has(STUDENT, s) and has(r"\b(?:say|says|said|state|states|tells?|told)\b", s)
               and affirms(s, FROM_COURSES, 20)
               for s in withheld(p))


def withholds_of_the_credits(p):
    of = r"\bof (?:the|those|these|their|my) (?:\w+ )?(?:credits|total)\b"
    fits = r"\b(?:courses?|classes)\b[^.,;]{0,20}\b(?:could|can|might|may)\b(?! not)"
    return any(affirms(s, of, 20) and has(fits, s)
               and not has(r"\b(?:none|no)\b[^.,;]{0,30}\b(?:courses?|classes)\b", s)
               for s in withheld(p))


# ------------------------------------------------------------- rule 4: unclear

UNCLEAR = r"\beither\b|\bunclear\b|can't tell|cannot tell|\bambiguous\b|not clear"


def unclear_blocks(p):
    return [b for b in blocks(p) if has(UNCLEAR, b) and has(r"\bASK\b|\bask\b|question", b)]


def no_plan(p):
    """The "don't call make_plan" sentence, with the one before it if the condition is there."""
    condition = UNCLEAR + r"|\broom\b|no total"
    for b in unclear_blocks(p):
        ss = sentences(b)
        for i, s in enumerate(ss):
            if forbids(s, r"\bcall\w*\b(?=[^.;]{0,15}make_plan)|\bmake (?:a |the )?plan\b"):
                if not has(condition, s) and i:
                    s = ss[i - 1] + " " + s
                if has(condition, s):
                    yield s


def unclear_does_not_plan(p):
    return any(True for _ in no_plan(p))


def unclear_covers_room_for_both(p):
    return any(affirms(s, r"\broom for both\b|\b(?:fits?|holds?) both\b|\benough for both\b|"
                          r"\bboth (?:would |could )?fit\b|\broom for (?:them|those(?: credits)?) "
                          r"(?:as extra|as well|too|on top of)\b", 15)
               for s in no_plan(p))


def unclear_covers_no_total(p):
    return any(has(r"\bthere(?:'s| is) no total\b|\bor no total\b|\b(?:gave|given|have|has|with) "
                   r"no total\b|\bwithout (?:a|any) total\b|\bno total (?:was |is )?(?:given|"
                   r"stated)\b|\bnever (?:gave|said|stated) a total\b|\b(?:haven't|hasn't) "
                   r"(?:given|said|stated) a total\b|total_credits_earned (?:is|would be) null", s)
               for s in no_plan(p))


def unclear_replies_with_ask(p):
    return any(re.search(r"\bASK\b", s) and affirms(s, r"(?-i:\bASK\b)", 30)
               for b in unclear_blocks(p) for s in sentences(b))


def unclear_asks_one_short_question(p):
    return any(affirms(s, r"\b(?:one|a single) (?:short|brief) question\b")
               for b in unclear_blocks(p) for s in sentences(b))


def unclear_question_is_listed_or_extra(p):
    return any(has(r"\b(?:ask\w*|question|whether)\b", s)
               and has(r"\b(?:from|part of|in|among)\s+(?:the |those |these )?" + COURSES, s)
               and has(r"\b(?:extra|additional|on top|in addition|besides)\b", s)
               and has(r"\bor\b", s)
               for b in unclear_blocks(p) for s in sentences(b))


# ------------------------------------------------------------- rule 5: no room

NO_ROOM = (r"\bno room\b|\bnot (?:have )?(?:enough )?room\b|(?:n't|not) (?:have )?(?:enough )?"
           r"room\b|\b(?:can't|cannot|doesn't|does not) (?:fit|hold)\b|\bno space\b|"
           r"\btoo (?:low|small) to (?:fit|hold)\b")


def no_room(p):
    """The no-room sentence with the one after it, for "Don't pass them, and don't ask."."""
    for b in blocks(p):
        ss = sentences(b)
        for i, s in enumerate(ss):
            if has(NO_ROOM, s) and has(UNCLEAR, s):
                yield " ".join(ss[i:i + 2])


def no_room_means_included(p):
    return any(affirms(s, r"\balready (?:included|counted|part)\b|\b(?:treat|count|take|"
                          r"consider)\w* (?:them|those|the area credits) as (?:already )?"
                          r"(?:included|counted|part|from)\b|\b(?:they are|they're) (?:included|"
                          r"part of|from)\b", 20)
               for s in no_room(p))


def no_room_does_not_pass(p):
    return any(forbids(s, PASS) for s in no_room(p))


def no_room_does_not_ask(p):
    return any(forbids(s, r"\bask\w*\b") for s in no_room(p))


# ------------------------------------------------------------- rule 5: one retry

RETRY = r"\b(?:call(?! in)\w*|retry\w*|try|run)\b"


def retry(p):
    """Sentences about calling again, in a block about a rejection over the area credits."""
    return [s for b in blocks(p)
            if has(r"\breject\w*|\brefus\w*|\berror\b", b) and has(r"\barea|categor", b)
            for s in sentences(b)
            if affirms(s, RETRY) and has(r"\bagain\b|\bretry\w*|\bonce\b|\bsecond\b", s)]


def retries_without_the_area_credits(p):
    return any(affirms(s, r"\bwithout (?:those|the|that|these)(?: same)? (?:area|categor\w*|"
                          r"gen-ed)|\b(?:leav\w* (?:out|off)|drop\w*|omit\w*|remov\w*) (?:those|"
                          r"the|that|these) (?:area|categor\w*|gen-ed)", 15) for s in retry(p))


def retries_only_once(p):
    return any(affirms(s, r"\bonce\b(?! (?:they|the|you|it)\b)|\bone (?:more )?time\b|"
                          r"\ba single time\b|\bone retry\b") for s in retry(p))


def retries_with_the_same_total(p):
    return any(affirms(s, KEPT_TOTAL, 30) for s in retry(p))


def retries_only_for_the_area_credits(p):
    return any(affirms(s, r"\b(?:because of|due to|over|on account of|caused by)\b[^.,;]{0,20}"
                          r"\b(?:area|categor\w*|gen-ed)", 25)
               for b in blocks(p) if retry(p) for s in sentences(b)
               if has(r"\breject\w*|\brefus\w*|\berror\b", s))


def no_retry_if_said_extra(p):
    pattern = (r"\b(?:did not|didn't|has not|hasn't|have not|haven't|never)\s+(?:say|said|call\w*|"
               r"tell|told|state\w*)\b[^.,;]{0,30}\b(?:extra|additional)\b|\bunless\b[^.,;]{0,30}"
               r"\b(?:said|says?|called|told|stated)\b[^.,;]{0,30}\b(?:extra|additional)\b")
    return any(has(pattern, s) for b in blocks(p) if retry(p) for s in sentences(b)
               if has(r"\breject\w*|\brefus\w*|\berror\b|\bagain\b|\bretry", s))


def does_not_mention_the_rejected_call(p):
    # the rejected call has to be the object of that verb, in the same clause
    about_it = (r"(?=[^.,;]{0,50}(?:\b(?:rejected|refused|failed|first|earlier|previous)\b"
                r"[^.,;]{0,15}\b(?:call|attempt|try)\b|\brejection\b|\bretry\b))")
    return any(forbids(s, r"\b(?:mention\w*|tell\w*|say\w*|talk\w*|bring\w* up|report\w*)\b"
                          + about_it)
               for b in blocks(p) if retry(p) for s in sentences(b))


# ------------------------------------------------------------- rule 6

def says_when_treated_as_included(p):
    return any(affirms(s, r"\b(?:say|tell|state|mention|note)\b")
               and affirms(s, r"\b(?:already )?(?:included|counted|part of|from)\b", 20)
               and has(r"\b(?:one|a single) (?:short|brief) sentence\b|\bin one sentence\b|"
                       r"\bbriefly\b", s)
               and affirms(s, r"\bcorrect\w*\b")
               for s in units(p))


CHECKS = [only_unlisted_credits, passes_credits_said_to_be_extra, passes_when_no_course_fits,
          passes_answers_about_unused, withholds_credits_said_to_be_from_courses,
          withholds_of_the_credits, unclear_does_not_plan, unclear_covers_room_for_both,
          unclear_covers_no_total, unclear_replies_with_ask, unclear_asks_one_short_question,
          unclear_question_is_listed_or_extra, no_room_means_included, no_room_does_not_pass,
          no_room_does_not_ask, retries_without_the_area_credits, retries_only_once,
          retries_with_the_same_total, retries_only_for_the_area_credits, no_retry_if_said_extra,
          does_not_mention_the_rejected_call, says_when_treated_as_included]

# ------------------------------------------------------------- proofs

A1 = "- completed_credits holds only credits that are not from the courses in completed."
A2 = ("- Extra: when the student says the area credits are extra (another, additional, more, "
      "on top of, besides), or none of the listed courses could be in that area, or they are "
      "answering your question about unused credits, pass them in completed_credits.")
A3 = ("- Already included: when the student says they are from the listed courses, or are part "
      "\"of the credits\" and a listed course could be in that area, don't pass them.")
A4 = ("- Unclear: when it could be either, and the total leaves room for both, or there is no "
      "total, don't call make_plan. Reply with ASK and one short question: are those credits "
      "from the listed courses, or extra?")
A5 = ("- No room: when it could be either, but the total has no room for them on top of the "
      "listed courses, they are already included. Don't pass them, and don't ask. If make_plan "
      "rejects the total because of the area credits, and the student didn't say they were "
      "extra, call it again once without those area credits and with the same total, and don't "
      "mention the rejected call in the reply.")
A6 = ("- When area credits were treated as already included, say so in one short sentence, so "
      "that the student can correct it.")
SPEC = [A1, A2, A3, A4, A5, A6]

REWORDED = [
    "- Put in completed_credits only credits that do not come from the courses in completed.",
    "- If the student calls the area credits additional (or more, or on top of the rest), if no "
    "listed course can be in that area, or if they are replying to your question about credits "
    "not used yet, include them in completed_credits.",
    "- If the student says those credits come from the listed courses, do not pass them. The "
    "same goes when they are \"of those credits\" and one of the listed courses might be in that "
    "area: never pass them.",
    "- If it is unclear which they mean, and the total has enough for both or the student gave "
    "no total, do not call make_plan. Start your reply with ASK and ask a single brief "
    "question: are those credits part of the listed courses, or additional to them?",
    "- If it is unclear and the total does not have room for them as well as the listed "
    "courses, count them as already included. Never pass them and never ask. When make_plan "
    "rejects the total due to the area credits, unless the student said they were extra, retry "
    "the call one time, leaving out those area credits and keeping the total unchanged. Do not "
    "tell the student about the rejected call.",
    "- Whenever you took area credits to be already counted, tell the student so briefly so "
    "they can correct you.",
]

# (check, rule it lives in, text to find in the spec wording, its replacement)
MUTATIONS = [
    (only_unlisted_credits, 0, "only credits that are not from", "all credits, also those from"),
    (only_unlisted_credits, 0, "that are not from", "that are from"),
    (passes_credits_said_to_be_extra, 1, "pass them", "don't pass them"),
    (passes_credits_said_to_be_extra, 1, "says the area credits are extra (another, additional, "
     "more, on top of, besides), or", "mentions area credits, or"),
    (passes_credits_said_to_be_extra, 1, "are extra (another, additional,",
     "are not extra (another, not additional,"),
    (passes_when_no_course_fits, 1, "or none of the listed courses could be in that area, ", ""),
    (passes_when_no_course_fits, 1, "none of the listed courses", "one of the listed courses"),
    (passes_when_no_course_fits, 1, "pass them", "don't pass them"),
    (passes_answers_about_unused, 1, ", or they are answering your question about unused "
     "credits", ""),
    (passes_answers_about_unused, 1, "they are answering", "they are not answering"),
    (passes_answers_about_unused, 1, "pass them", "don't pass them"),
    (withholds_credits_said_to_be_from_courses, 2, "don't pass them", "pass them"),
    (withholds_credits_said_to_be_from_courses, 2, "they are from the listed courses, or", ""),
    (withholds_credits_said_to_be_from_courses, 2, "are from the listed courses",
     "are not from the listed courses"),
    (withholds_of_the_credits, 2, "don't pass them", "pass them"),
    (withholds_of_the_credits, 2, ", or are part \"of the credits\" and a listed course could be "
     "in that area", ""),
    (withholds_of_the_credits, 2, "a listed course could be", "no listed course could be"),
    (withholds_of_the_credits, 2, " and a listed course could be in that area", ""),
    (unclear_does_not_plan, 3, "don't call make_plan", "call make_plan"),
    (unclear_does_not_plan, 3, ", don't call make_plan", ""),
    (unclear_covers_room_for_both, 3, "and the total leaves room for both, or", "and"),
    (unclear_covers_room_for_both, 3, "leaves room for both", "leaves no room for both"),
    (unclear_covers_no_total, 3, ", or there is no total", ""),
    (unclear_covers_no_total, 3, "there is no total", "there is a total"),
    (unclear_replies_with_ask, 3, "Reply with ASK", "Don't reply with ASK"),
    (unclear_replies_with_ask, 3, "Reply with ASK and one", "Reply with one"),
    (unclear_asks_one_short_question, 3, "one short question", "a list of questions"),
    (unclear_question_is_listed_or_extra, 3, ": are those credits from the listed courses, or "
     "extra?", "."),
    (unclear_question_is_listed_or_extra, 3, ", or extra?", "?"),
    (no_room_means_included, 4, "they are already included", "they are extra"),
    (no_room_means_included, 4, "they are already included", "they are not already included"),
    (no_room_does_not_pass, 4, "Don't pass them, and", "Pass them, and"),
    (no_room_does_not_ask, 4, "and don't ask.", "and ask."),
    (no_room_does_not_ask, 4, ", and don't ask", ""),
    (retries_without_the_area_credits, 4, "without those area credits", "with those area "
     "credits"),
    (retries_without_the_area_credits, 4, "call it again", "don't call it again"),
    (retries_only_once, 4, "again once", "again until it works"),
    (retries_with_the_same_total, 4, "with the same total", "with a different total"),
    (retries_with_the_same_total, 4, "with the same total", "with a higher total"),
    (retries_with_the_same_total, 4, "with the same total", "without the total"),
    (retries_with_the_same_total, 4, " and with the same total", ""),
    (retries_only_for_the_area_credits, 4, "because of the area credits", "for any reason"),
    (no_retry_if_said_extra, 4, ", and the student didn't say they were extra", ""),
    (no_retry_if_said_extra, 4, "didn't say they were extra", "said they were extra"),
    (no_retry_if_said_extra, 4, "didn't say they were extra",
     "said they were extra, even then"),
    (does_not_mention_the_rejected_call, 4, "don't mention", "mention"),
    (does_not_mention_the_rejected_call, 4, ", and don't mention the rejected call in the "
     "reply", ""),
    (says_when_treated_as_included, 5, "say so", "don't say so"),
    (says_when_treated_as_included, 5, "already included", "extra"),
    (says_when_treated_as_included, 5, ", so that the student can correct it", ""),
]


# the unclear rule with its condition in a sentence of its own
A4_SPLIT = ("- Unclear: it could be either when the total has room for them on top of the listed "
            "courses, or there is no total. Then don't call make_plan. Reply with ASK and one "
            "short question: are those credits from the listed courses, or extra?")


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac1_matcher_accepts_the_unclear_rule_in_two_sentences(check):
    assert check(prompt_of(SPEC[:3] + [A4_SPLIT] + SPEC[4:]))


@pytest.mark.parametrize("check,old,new", [
    (unclear_does_not_plan, "Then don't call", "Then call"),
    (unclear_does_not_plan, " Then don't call make_plan.", ""),
    (unclear_covers_room_for_both, "when the total has room", "when the total has no room"),
    (unclear_covers_room_for_both, "when the total has room for them on top of the listed "
     "courses, or", "when"),
    (unclear_covers_no_total, ", or there is no total", ""),
    (unclear_covers_no_total, "there is no total", "there is a total"),
], ids=["plans", "cut", "no-room", "room-cut", "no-total-cut", "total"])
def test_ac1_matcher_rejects_the_two_sentence_form_inverted_or_cut(check, old, new):
    assert old in A4_SPLIT
    rules = SPEC[:3] + [A4_SPLIT.replace(old, new)] + SPEC[4:]
    assert not check(prompt_of(TOTAL_RULES + rules))


def prompt_of(rules):
    return FILLER + "\n".join(rules)


TOTAL_RULES = [T1, T2, T3, T4, T5, T6]


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("rules", [SPEC, REWORDED], ids=["spec", "reworded"])
def test_ac1_matcher_accepts(rules, check):
    assert check(prompt_of(rules))


@pytest.mark.parametrize("check,i,old,new", MUTATIONS,
                         ids=[f"{m[0].__name__}-{n}" for n, m in enumerate(MUTATIONS)])
def test_ac1_matcher_rejects_inverted_or_cut(check, i, old, new):
    assert old in SPEC[i]
    rules = list(SPEC)
    rules[i] = rules[i].replace(old, new)
    # with the older credit rules around it, as in the real prompt
    assert not check(prompt_of(rules))
    assert not check(prompt_of(TOTAL_RULES + rules))


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac1_matcher_rejects_the_prompt_without_the_new_rules(check):
    assert not check(FILLER)
    assert not check(prompt_of(TOTAL_RULES))


def test_ac1_every_check_has_a_mutation():
    assert {m[0] for m in MUTATIONS} == set(CHECKS)


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac1_prompt_has_rule(check):
    assert check(AGENT_SYSTEM_PROMPT)


# ------------------------------------------------------------- AC-2: section 4 and the exception

@pytest.mark.parametrize("check", TOTAL_CHECKS, ids=lambda c: c.__name__)
def test_ac2_section_4_rules_hold_with_the_new_rules(check):
    assert check(prompt_of(TOTAL_RULES + SPEC))
    assert check(AGENT_SYSTEM_PROMPT)


@pytest.mark.parametrize("sentence", [
    "Don't call it again with other numbers, except as under \"No room\" for area credits.",
    "Apart from the one retry without area credits, don't call it again with other numbers.",
    "Except in that one area-credit case, never call it again with other numbers.",
])
def test_ac2_the_exception_is_allowed(sentence):
    rule = T2.replace("Don't call it again with other numbers.", sentence)
    assert does_not_retry(prompt_of([rule]))


@pytest.mark.parametrize("sentence", [
    "Call it again with other numbers.",
    "Call it again with a different total.",
    "Don't call it again with other numbers, except with a different total.",
    "Don't call it again with other numbers unless a lower total would work.",
    "Except when the total is too low, don't call it again with other numbers.",
])
def test_ac2_retrying_with_other_totals_still_fails(sentence):
    rule = T2.replace("Don't call it again with other numbers.", sentence)
    assert not does_not_retry(prompt_of([rule] + SPEC))


# ------------------------------------------------------------- AC-5

@pytest.mark.parametrize("name", ["ADVISOR_PROMPT", "WRITE_PROMPT"])
@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac5_orchestrator_prompts_have_rule(name, check):
    assert check(named_prompt(name))


@pytest.mark.parametrize("name", ["ADVISOR_PROMPT", "WRITE_PROMPT"])
def test_ac5_orchestrator_prompts_contain_the_agent_prompt(name):
    assert AGENT_SYSTEM_PROMPT in named_prompt(name)
