"""AC-7 of specs/total-credits.md: the prompt rules of section 4.

Wording heuristics in the style of tests/chat/test_chat_prompt_rules.py. Each check is proven
on samples: the spec's wording and a rewording pass, and removing or inverting a part fails.
"""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT

NEG = r"(?:\b(?:never|not|no|cannot|avoid|without|neither|nor)\b|n't\b)"


def has(pattern, s):
    return re.search(pattern, s, re.I) is not None


def blocks(prompt):
    """Paragraphs and list items, with hard line wraps joined."""
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", prompt.replace("\u2019", "'"))
    return [" ".join(p.split()).replace("`", "") for p in parts if p.strip()]


def sentences(block):
    block = re.sub(r"\be\.g\.", "eg", re.sub(r"\bi\.e\.", "ie", block))
    return re.split(r"(?<=[.!?])\s+", block)


def affirms(s, verb, span=30):
    """`verb` occurs in s without a negation shortly before it in the same clause."""
    for m in re.finditer(verb, s, re.I):
        if not has(NEG, re.split(r"[,;:]", s[:m.start()])[-1][-span:]):
            return True
    return False


def forbids(s, verb, span=40):
    """`verb` occurs in s with a negation shortly before it."""
    return any(has(NEG, re.split(r"[,;:]", s[:m.start()])[-1][-span:])
               for m in re.finditer(verb, s, re.I))


def about(prompt, *anchors):
    return [b for b in blocks(prompt) if all(has(a, b) for a in anchors)]


def anywhere(prompt, *anchors):
    return [s for b in about(prompt, *anchors) for s in sentences(b)]


# words that change the number on its way into the call; "don't round it" is fine
ALTERED = (r"\b(?:round\w*|nearest|approximat\w*|roughly|estimat\w*|adjust\w*|minus|plus|"
           r"subtract\w*|deduct\w*|reduc\w*|increas\w*|less the)\b")


def unaltered(s):
    return not affirms(s, ALTERED)


# ------------------------------------------------------------- rule 1: pass the number

TOTAL_KEY = r"total_credits_earned"
NUMBER = r"\b(?:number|total|figure|amount)\b"


def passes_the_stated_total(p):
    return any(has(TOTAL_KEY, s) and affirms(s, r"\b(?:pass|put|give|send|set|use|copy)\b(?=[^.;]{0,30}" + NUMBER + ")")
               and has(r"\b(?:exact(?:ly)?|same|unchanged|verbatim|as (?:is|given)|"
                       r"as they (?:gave|said|stated) it)\b", s)
               and unaltered(s) and has(NUMBER, s)
               and has(r"\b(?:every|each|all)\b[^.;]{0,25}\b(?:make_plan|call)", s)
               for s in anywhere(p, TOTAL_KEY))


def counts_earlier_messages(p):
    return any(affirms(s, r"\b(?:earlier|previous(?:ly)?|before|at any (?:point|time))\b")
               and has(r"\bcredits?\b|\btotal\b", s)
               for s in anywhere(p, TOTAL_KEY) if has(r"total|\bsaid\b|\btold\b|\bgave\b", s))


def passes_null_otherwise(p):
    return any(affirms(s, r"\b(?:otherwise|else|if (?:not|they (?:haven't|never|have not)))\b"
                          r"[^.]{0,40}\bnull\b", 0)
               or has(r"\bnull\b[^.]{0,40}\b(?:otherwise|if (?:not|they (?:haven't|never|have "
                      r"not|did not|didn't)))\b", s)
               for s in anywhere(p, TOTAL_KEY))


def never_computes_it(p):
    return any(forbids(s, r"\b(?:work\w*(?: \w+)? out|work out|calculat\w*|comput\w*|deriv\w*|"
                          r"estimat\w*|add\w*|infer\w*)\b")
               and has(r"\b(?:number|it|total|yourself)\b", s)
               for s in anywhere(p, TOTAL_KEY))


def not_the_quarter_limit(p):
    return any(forbids(s, r"\b(?:confus\w*|mix\w*|mistak\w*|treat\w*|use\w*|pass\w*)\b")
               and has(r"per[- ]quarter|quarter(?:ly)? (?:credit )?(?:limit|cap|max)|max_credits",
                       s)
               for s in anywhere(p, TOTAL_KEY))


# ------------------------------------------------------------- rule 2: total below the courses

LOW = (r"\b(?:lower|less|fewer|below|smaller|under)\b[^.]{0,50}\b(?:courses?|completed|listed)\b")


def low_rule(p):
    return about(p, LOW, r"make_plan|\btool\b|\bplanner\b|\berror\b")


def gives_both_numbers(p):
    return any(affirms(s, r"\b(?:tell|say|give|state|show)\b")
               and has(r"\bboth (?:numbers|figures|totals)\b|\btwo (?:numbers|figures|totals)\b", s)
               for b in low_rule(p) for s in sentences(b))


def asks_which_is_right(p):
    return any(affirms(s, r"\bask\w*\b")
               and has(r"\bwhich\b[^.]{0,30}\b(?:right|correct|accurate)\b", s)
               for b in low_rule(p) for s in sentences(b))


def does_not_guess(p):
    return any(forbids(s, r"\bguess\w*\b") for b in low_rule(p) for s in sentences(b))


# specs/area-credits.md allows one exception: the retry without the area credits
AREA_EXCEPTION = r"\barea\b|\bcategor|\bno[- ]room\b"
OTHER_TOTAL = r"\b(?:other|different|lower|higher|new|another|too low)\b[^.,;]{0,15}\btotal\b|"\
              r"\btotal\b[^.,;]{0,15}\b(?:too low|lower|higher)\b"


def limited_exception(s):
    """No exception, or one that names the area-credit case and no other total."""
    parts = re.findall(r"\b(?:except|unless|apart from|other than)\b([^,;.]*)", s, re.I)
    return all(has(AREA_EXCEPTION, x) and not has(OTHER_TOTAL, x) for x in parts)


def does_not_retry(p):
    return any(forbids(s, r"\b(?:call\w*|retry\w*|try\w*|run\w*)\b")
               and has(r"\b(?:again|retry\w*|other numbers?|different numbers?)\b", s)
               and limited_exception(s)
               for b in low_rule(p) for s in sentences(b))


# ------------------------------------------------------------- rule 3: how many are counted

def says_how_many_counted(p):
    for b in about(p, r"earned_credits", r"\bother\b"):
        ss = sentences(b)
        if (any(has(r"\bother\b[^.]{0,30}(?:above 0|over 0|greater than 0|more than 0|> ?0|"
                    r"positive|not (?:0|zero))", s) for s in ss)
                and any(affirms(s, r"\b(?:say|tell|state|mention|give|report)\b")
                        and has(r"how many|number of", s)
                        and has(r"\btotal\b", s) and has(r"\bcounts?\b|\bcounted\b|includ", s)
                        for s in ss)):
            return True
    return False


# ------------------------------------------------------------- rules 4, 5, 6: unused credits

UNUSED = r"not_used_yet"
ABOVE = (r"not_used_yet\b[^.]{0,30}(?:above 0|over 0|greater than 0|more than 0|> ?0|positive|"
         r"not (?:0|zero))")


def unused_rule(p):
    return [b for b in blocks(p) if has(ABOVE, b)]


def unused(p, predicate):
    return any(predicate(s) for b in unused_rule(p) for s in sentences(b))


def says_unused(p):
    return unused(p, lambda s: affirms(s, r"\b(?:say|tell|state|mention|explain)\b")
                  and has(r"(?:not|n't)[^.]{0,15}\bused\b|\bunused\b", s)
                  and has(r"\bmany\b|\bnumber\b|\bcredits?\b", s))


def says_why_unused(p):
    return unused(p, lambda s: has(r"(?:don't|do not|doesn't|does not|not) know\b|\bunknown\b", s)
                  and has(r"\brequirements?\b|\bareas?\b|\bcategor", s))


def asks_for_areas(p):
    return unused(p, lambda s: affirms(s, r"\bask\w*\b")
                  and has(r"\bgen[- ]?ed\b|\bgeneral[- ]education\b", s)
                  and has(r"\bareas?\b|\bcategor", s))


def says_areas_can_shorten(p):
    return unused(p, lambda s: affirms(s, r"\bshorten\w*|\bshorter\b", 20))


# the total goes along as it was: "the same total", "their total unchanged", "the total as before"
KEPT_TOTAL = (r"\b(?:same|unchanged|original)\b[^.,;]{0,20}\btotal|"
              r"\btotal(?:_credits_earned)?\b[^.,;]{0,30}\b(?:unchanged|as before|"
              r"as it (?:was|is)|they (?:gave|said|stated))\b")


def named_area_is_passed_with_total(p):
    for b in blocks(p):
        if not has(r"completed_credits", b):
            continue
        for s in sentences(b):
            if (has(r"\b(?:names?|gives?|says?|tells?|answers?|replies)\b", s)
                    and has(r"\bareas?\b|\bcategor", s)
                    and affirms(s, r"\b(?:pass|put|send|include|add)\b")
                    and has(r"completed_credits", s)
                    and affirms(s, KEPT_TOTAL, 30)
                    and unaltered(s)):
                return True
    return False


def silent_when_none_unused(p):
    zero = r"not_used_yet\b[^.]{0,30}\b(?:0|zero)\b[^.]{0,15}\bnull\b|" \
           r"not_used_yet\b[^.]{0,30}\bnull\b[^.]{0,15}\b(?:0|zero)\b"
    # one negation covers both halves ("don't ask ..., or mention ..."), so commas don't end it
    ask = NEG + r"[^.;]{0,30}\bask\w*\b"
    mention = NEG + r"[^.;]{0,70}\b(?:mention\w*|talk\w*|say\w*|bring\w* up)\b"
    return any(has(zero, s) and has(ask, s) and has(mention, s)
               and has(r"\bareas?\b", s) and has(r"\bunused\b|not used", s)
               for b in blocks(p) for s in sentences(b))


CHECKS = [passes_the_stated_total, counts_earlier_messages, passes_null_otherwise,
          never_computes_it, not_the_quarter_limit, gives_both_numbers, asks_which_is_right,
          does_not_guess, does_not_retry, says_how_many_counted, says_unused, says_why_unused,
          asks_for_areas, says_areas_can_shorten, named_area_is_passed_with_total,
          silent_when_none_unused]

# ------------------------------------------------------------- proofs

R1 = ("- When the student has said how many credits they have in total, now or earlier in the "
      "conversation, pass that exact number as total_credits_earned in every make_plan call; "
      "otherwise pass null. Never work out the number yourself, and don't confuse it with a "
      "per-quarter credit limit.")
R2 = ("- If make_plan says that the total is lower than the listed courses, don't guess: tell "
      "the student both numbers and ask which is right. Don't call it again with other numbers.")
R3 = ("- When facts.earned_credits.other is above 0, say how many earned credits the plan "
      "counts (`total`).")
R4 = ("- When facts.earned_credits.not_used_yet is above 0, say that this many of the "
      "student's credits aren't used yet, because you don't know which requirements they "
      "cover, and ask whether any were in a gen-ed area, so that the plan can be shortened.")
R5 = ("- When the student then names an area, pass it in completed_credits, together with the "
      "same total.")
R6 = "- Don't ask about areas, or mention unused credits, when not_used_yet is 0 or null."
SPEC = [R1, R2, R3, R4, R5, R6]

REWORDED = [
    "- Once the student has told you their total credits (in this message or a previous one), "
    "put that same number in total_credits_earned on each make_plan call. If they never did, "
    "pass null. Do not calculate the number yourself. It is not the per-quarter credit cap, so "
    "never mix the two up.",
    "- When make_plan reports a total below the credits of the completed courses, do not guess. "
    "State both figures to the student and ask which one is correct. Never retry the call with "
    "different numbers.",
    "- If facts.earned_credits.other is greater than 0, tell the student how many earned "
    "credits are counted in the plan (facts.earned_credits.total).",
    "- If facts.earned_credits.not_used_yet is greater than 0, tell the student that number of "
    "credits is not used yet. You do not know which requirements those cover. Ask if any of "
    "them belong to a general-education category, since the plan could then be shorter.",
    "- If the student answers with a category, include it in completed_credits along with the "
    "same total.",
    "- If not_used_yet is 0 or null, never ask about areas and do not mention credits that "
    "are not used.",
]

FILLER = ("- Use the tools, never your memory.\n- Keep course codes such as CSE 403.\n"
          "- Ask which quarter the student starts if unknown.\n")

# (check, rule it lives in, text to find in the spec wording, its replacement)
MUTATIONS = [
    (passes_the_stated_total, 0, "pass that exact number", "don't pass that exact number"),
    (passes_the_stated_total, 0, "in every make_plan call", "in the first make_plan call"),
    (counts_earlier_messages, 0, "now or earlier in the conversation",
     "in the latest message"),
    (passes_null_otherwise, 0, "; otherwise pass null", ""),
    (passes_null_otherwise, 0, "otherwise pass null", "otherwise pass 0"),
    (never_computes_it, 0, "Never work out the number yourself, and", "Work out the number "
     "yourself, and"),
    (not_the_quarter_limit, 0, ", and don't confuse it with a per-quarter credit limit", ""),
    (not_the_quarter_limit, 0, "don't confuse it with", "treat it as"),
    (gives_both_numbers, 1, "tell the student both numbers and ", ""),
    (gives_both_numbers, 1, "tell the student both numbers", "don't tell the student both "
     "numbers"),
    (asks_which_is_right, 1, " and ask which is right", ""),
    (does_not_guess, 1, "don't guess", "guess"),
    (does_not_retry, 1, " Don't call it again with other numbers.", ""),
    (does_not_retry, 1, "Don't call it again", "Call it again"),
    (says_how_many_counted, 2, "say how many", "don't say how many"),
    (says_how_many_counted, 2, "is above 0", "is 0"),
    (says_unused, 3, "say that this many", "never say that this many"),
    (says_unused, 3, "aren't used yet", "are used"),
    (says_why_unused, 3, ", because you don't know which requirements they cover", ""),
    (asks_for_areas, 3, "and ask whether", "and never ask whether"),
    (asks_for_areas, 3, ", and ask whether any were in a gen-ed area", ""),
    (says_areas_can_shorten, 3, ", so that the plan can be shortened", ""),
    (says_areas_can_shorten, 3, "can be shortened", "cannot be shortened"),
    (named_area_is_passed_with_total, 4, "pass it", "don't pass it"),
    (named_area_is_passed_with_total, 4, ", together with the same total", ""),
    (named_area_is_passed_with_total, 4, "together with the same total", "without the total"),
    (named_area_is_passed_with_total, 4, "together with the same total",
     "together with the total minus that area's credits"),
    (named_area_is_passed_with_total, 4, "together with the same total",
     "together with the same total minus that area's credits"),
    (named_area_is_passed_with_total, 4, "together with the same total",
     "together with the total"),
    (passes_the_stated_total, 0, "pass that exact number",
     "pass that number rounded to the nearest 5"),
    (passes_the_stated_total, 0, "pass that exact number",
     "pass that exact number, rounded to the nearest 5,"),
    (passes_the_stated_total, 0, "pass that exact number", "pass that number"),
    (silent_when_none_unused, 5, "Don't ask about areas, or mention", "Ask about areas, and "
     "mention"),
]


def prompt_of(rules):
    return FILLER + "\n".join(rules)


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("rules", [SPEC, REWORDED], ids=["spec", "reworded"])
def test_ac7_matcher_accepts(rules, check):
    assert check(prompt_of(rules))


@pytest.mark.parametrize("check,i,old,new", MUTATIONS,
                         ids=[f"{m[0].__name__}-{n}" for n, m in enumerate(MUTATIONS)])
def test_ac7_matcher_rejects_inverted_or_cut(check, i, old, new):
    assert old in SPEC[i]
    rules = list(SPEC)
    rules[i] = rules[i].replace(old, new)
    assert not check(prompt_of(rules))


@pytest.mark.parametrize("check,sentence", [
    (passes_the_stated_total, "- Give their total unchanged as total_credits_earned on every "
     "call; don't round it."),
    (passes_the_stated_total, "- Copy the number exactly as they gave it into "
     "total_credits_earned for each make_plan call, without subtracting anything."),
    (named_area_is_passed_with_total, "- Once they name an area, add it to completed_credits "
     "and keep the total unchanged."),
    (named_area_is_passed_with_total, "- If they give a category, put it in completed_credits "
     "along with the same total, not the total minus those credits."),
], ids=["unchanged", "as-given", "kept", "not-minus"])
def test_ac7_matcher_accepts_small_rewordings(check, sentence):
    assert check(prompt_of([sentence]))


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac7_matcher_rejects_the_prompt_without_the_rules(check):
    assert not check(FILLER)


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_ac7_prompt_has_rule(check):
    assert check(AGENT_SYSTEM_PROMPT)
