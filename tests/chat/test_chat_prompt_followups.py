"""AC-24 and AC-26 of specs/chat-page.md: the plain-names and off-topic prompt rules.
Wording heuristics, not exact text."""
import re

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT


def units(prompt):
    """Sentences and bullets with hard line wraps joined."""
    prompt = re.sub(r"\be\.g\.", "eg", re.sub(r"\bi\.e\.", "ie", prompt))
    split = r"(?<=[.!?])\s+|\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)"
    return [" ".join(p.replace("\u2019", "'").split()) for p in re.split(split, prompt)
            if p.strip()]


def has(pattern, s):
    return re.search(pattern, s, re.I) is not None


def windows(us):
    return [" ".join(us[max(0, i - 1):i + 2]) for i in range(len(us))]


NEGATION = r"(?:\b(?:never|not|no|avoid|instead of|rather than)\b|n't\b)"
QUARTER_CODE = r"\b(?:AU|WI|SP|SU)20\d\d\b"

# ------------------------------------------------------------------ AC-24

NAMES = [("English Composition", "C"), ("Reasoning", "RSN"), ("Writing", "W"),
         (r"Arts (?:and|&) Humanities", r"A&H"), ("Social Sciences", "SSc"),
         ("Natural Sciences", "NSc"), ("Areas of Inquiry", "AoI"), ("Diversity", "DIV")]


def name_with_code(prompt, name, code):
    """The full name next to its code: "Name (C)", "C = Name", "C is Name", "C: Name"."""
    flat = " ".join(prompt.split())
    n, c = f"(?i:{name})", f"(?<![\\w&]){code}(?![\\w&])"
    return any(re.search(p, flat) for p in (
        rf"{n}\s*[(\[](?:(?i:code)\s+)?{code}[)\]]",
        rf"{c}[\"'`]?\s*(?:=|:|->|(?i:is|means|for|stands for))\s*[\"'`]?{n}"))


def plain_names_missing(prompt):
    us = units(prompt)
    ws = windows(us)
    found = {
        "quarters in full": any(
            has(r"\bquarters?\b", w) and has(r"(?:Autumn|Winter|Spring|Summer) 20\d\d", u)
            and has(r"\bin full\b|\bfull\b|spell|written? out|write", w)
            for u, w in zip(us, ws)),
        "no quarter codes in replies": any(
            re.search(QUARTER_CODE, u) and has(NEGATION, u) for u in us),
        **{f"name {code}": name_with_code(prompt, name, code) for name, code in NAMES},
        "names in full": any(
            has(r"\b(?:requirement|category|area)s?\b", w) and has(r"\bnames?\b", u)
            and has(r"\bin full\b|\bfull\b|spell|written? out|plain", u)
            for u, w in zip(us, ws)),
        "code in brackets the first time": any(
            has(r"bracket|parenthes", w) and has(r"\bfirst\b", u) for u, w in zip(us, ws)),
        "free elective": any(has(r"free elective", u) and re.search(r"\bELECTIVE\b", u)
                             for u in us),
        "course not slot": any(has(r"\bslots?\b", u) and has(r"\bcourses?\b", u)
                               and has(NEGATION, u) for u in us),
        "codes in tool calls": any(
            has(r"\btools?\b|make_plan", u)
            and has(r"\bcodes?\b|abbreviat|short forms?", u)
            and has(r"\b(?:keep|still|continue|stays?|only|short|use)\b", u)
            and not has(r"\b(?:course codes?|citation)", u)
            for u in us),
        "course codes kept": any(
            has(r"CSE \d{3}|\bcourse codes?\b", u)
            and has(r"\bkeep\b|unchanged|\bas[- ]is\b|as they are|\bstays?\b|\bleave\b|"
                    r"\bstill (?:use|write)", u) for u in us),
    }
    return [k for k, ok in found.items() if not ok]


PLAIN_SAMPLES = {
    "spec-like": {
        "quarters in full": 'Write quarters in full in every reply, such as "Autumn 2026".',
        "no quarter codes in replies": "Never write AU2026 in a reply.",
        "name C": "The requirements are English Composition (C),",
        "name RSN": "Reasoning (RSN),",
        "name W": "Writing (W),",
        "name A&H": "Arts and Humanities (A&H),",
        "name SSc": "Social Sciences (SSc),",
        "name NSc": "Natural Sciences (NSc),",
        "name AoI": "Areas of Inquiry (AoI),",
        "name DIV": "Diversity (DIV).",
        "names in full": "Write requirement names in full.",
        "code in brackets the first time":
            "Put the code in brackets the first time in a reply.",
        "free elective": 'Write "free elective" for ELECTIVE.',
        "course not slot": 'Say "course" rather than "slot".',
        "codes in tool calls": "Keep using the short codes when calling tools.",
        "course codes kept": "Keep course codes such as CSE 403.",
    },
    "reworded": {
        "quarters in full": "- Spell out each quarter, eg Spring 2030.",
        "no quarter codes in replies": "- Don't show the student forms like SP2030.",
        "name C": "- Codes: C = English Composition;",
        "name RSN": "RSN = Reasoning;",
        "name W": "W = Writing;",
        "name A&H": "A&H = Arts & Humanities;",
        "name SSc": "SSc = Social Sciences;",
        "name NSc": "NSc = Natural Sciences;",
        "name AoI": "AoI = Areas of Inquiry;",
        "name DIV": "DIV = Diversity.",
        "names in full": "- Give every requirement its full name.",
        "code in brackets the first time":
            "- On first mention, add the code in parentheses.",
        "free elective": "- An ELECTIVE is a free elective.",
        "course not slot": '- Call it a course, not a "slot".',
        "codes in tool calls": "- Tool inputs still take the codes.",
        "course codes kept": "- Leave course codes (CSE 403) unchanged.",
    },
}
PLAIN = list(PLAIN_SAMPLES["spec-like"])


def joined(samples, without=None):
    return "\n".join(v for k, v in samples.items() if k != without)


@pytest.mark.parametrize("name", PLAIN_SAMPLES)
def test_ac24_matcher_accepts_good_samples(name):
    assert plain_names_missing(joined(PLAIN_SAMPLES[name])) == []


@pytest.mark.parametrize("name", PLAIN_SAMPLES)
@pytest.mark.parametrize("removed", PLAIN)
def test_ac24_matcher_rejects_a_missing_element(name, removed):
    assert plain_names_missing(joined(PLAIN_SAMPLES[name], removed)) == [removed]


def test_ac24_matcher_is_not_fooled_by_the_old_rules():
    old = ("Use the tools, never your memory. Quarters are written like AU2026. Call make_plan "
           "with the start quarter. Cite course facts with [n]. Call recommended courses "
           "recommended, never required. Reply ASK and one short question.")
    assert plain_names_missing(old) == PLAIN


def test_ac24_system_prompt_has_the_plain_names_rules():
    assert plain_names_missing(AGENT_SYSTEM_PROMPT) == []


# ------------------------------------------------------------------ AC-26

UNRELATED = (r"unrelated|not (?:related|about|connected)\b|nothing to do with|outside\b|"
             r"off[- ]topic\b")
RECORDS = r"\brecords?\b|transcript|\bGPA\b"
ACTIONS = r"add codes?|petition|\bholds?\b|override|(?:advis[eo]r)(?:'s)? actions?|\bactions?\b"


def offtopic_missing(prompt):
    us = units(prompt)
    refuse_zone = " ".join(" ".join(us[i:i + 3]) for i, u in enumerate(us)
                           if re.search(r"\bREFUSE\b", u))
    # split "OFFTOPIC for x and REFUSE for y" so each token keeps only its own condition
    split = r";|,? (?:and|but) (?=(?:use |reply |answer )?(?:REFUSE|OFFTOPIC)\b)"
    clauses = [c for u in us for c in re.split(split, u)]
    excluded = r"\b(?:not|never) (?:for|REFUSE)\b|don't REFUSE|rather than REFUSE"
    found = {
        "OFFTOPIC for unrelated": any(re.search(r"\bOFFTOPIC\b", u) and has(UNRELATED, u)
                                      for u in us),
        "REFUSE for personal records": has(RECORDS, refuse_zone),
        "REFUSE for adviser actions": has(ACTIONS, refuse_zone),
        "REFUSE not for unrelated": not any(
            re.search(r"\bREFUSE\b", c) and has(UNRELATED, c)
            and not re.search(r"\bOFFTOPIC\b", c) and not has(excluded, c)
            for c in clauses),
    }
    return [k for k, ok in found.items() if not ok]


OFFTOPIC_SAMPLES = {
    "spec-like": {
        "OFFTOPIC for unrelated":
            "Reply OFFTOPIC to questions unrelated to UW CS advising.",
        "REFUSE for personal records":
            "Reply REFUSE only for questions that need personal records.",
        "REFUSE for adviser actions": "REFUSE also covers adviser actions.",
    },
    "reworded": {
        "OFFTOPIC for unrelated":
            "- If it has nothing to do with CS advising, answer OFFTOPIC.",
        "REFUSE for personal records": "- REFUSE when a transcript or GPA is needed.",
        "REFUSE for adviser actions": "- REFUSE requests for add codes or petitions.",
    },
}
OFF_ELEMENTS = list(OFFTOPIC_SAMPLES["spec-like"])


@pytest.mark.parametrize("name", OFFTOPIC_SAMPLES)
def test_ac26_matcher_accepts_good_samples(name):
    assert offtopic_missing(joined(OFFTOPIC_SAMPLES[name])) == []


@pytest.mark.parametrize("name", OFFTOPIC_SAMPLES)
@pytest.mark.parametrize("removed", OFF_ELEMENTS)
def test_ac26_matcher_rejects_a_missing_element(name, removed):
    assert offtopic_missing(joined(OFFTOPIC_SAMPLES[name], removed)) == [removed]


@pytest.mark.parametrize("name", OFFTOPIC_SAMPLES)
@pytest.mark.parametrize("bad", ["REFUSE unrelated questions too.",
                                 "Also REFUSE anything off-topic."])
def test_ac26_matcher_rejects_refuse_for_unrelated_questions(name, bad):
    prompt = joined(OFFTOPIC_SAMPLES[name]) + "\n" + bad
    assert offtopic_missing(prompt) == ["REFUSE not for unrelated"]


@pytest.mark.parametrize("good", [
    "Use OFFTOPIC for unrelated questions and REFUSE only for personal records or adviser actions.",
    "REFUSE is for personal records or adviser actions, not for unrelated questions; "
    "unrelated ones get OFFTOPIC.",
])
def test_ac26_matcher_accepts_both_rules_in_one_sentence(good):
    assert offtopic_missing(good) == []


def test_ac26_matcher_is_not_fooled_by_the_old_rule():
    old = ("Reply REFUSE for questions that need a transcript, add code or petition, and for "
           "questions unrelated to UW CS advising.")
    assert offtopic_missing(old) == ["OFFTOPIC for unrelated", "REFUSE not for unrelated"]


def test_ac26_system_prompt_routes_offtopic_and_refuse():
    assert offtopic_missing(AGENT_SYSTEM_PROMPT) == []

# ------------------------------------------------------------------ AC-30

FIELD_NAMES = (r"\b(?:internal|field|JSON|key|variable)\b[^.!?]{0,30}?\b(?:names?|fields?|keys?)\b|"
               r"\binternal (?:labels?|identifiers?|terms?)\b|"
               r"[`\"']feasible[`\"']")


def planner_rules_missing(prompt):
    us = units(prompt)
    found = {
        "called the planner": any(
            has(r"\bthe planner\b|[\"'`]the planner[\"'`]", u)
            and has(r"\b(?:call(?:ed|ing)?|refer(?:red|ring)? to|say|name[ds]?)\b", u)
            and has(r"\btool\b|make_plan|\bit\b", u) for u in us),
        "no internal field names": any(
            has(FIELD_NAMES, u) and has(NEGATION, u) for u in us),
    }
    return [k for k, ok in found.items() if not ok]


PLANNER_SAMPLES = {
    "spec-like": {
        "called the planner": 'In replies call the tool "the planner".',
        "no internal field names":
            "Never mention internal field names such as `facts` or `feasible`.",
    },
    "reworded": {
        "called the planner": "- When you talk about make_plan, refer to it as the planner.",
        "no internal field names": "- Don't show the student JSON keys from a tool result.",
    },
    "examples only": {
        "called the planner": "- Say the planner, not the name of the tool.",
        "no internal field names": '- Avoid words like "feasible" in replies.',
    },
}
PLANNER = list(PLANNER_SAMPLES["spec-like"])


@pytest.mark.parametrize("name", PLANNER_SAMPLES)
def test_ac30_matcher_accepts_good_samples(name):
    assert planner_rules_missing(joined(PLANNER_SAMPLES[name])) == []


@pytest.mark.parametrize("name", PLANNER_SAMPLES)
@pytest.mark.parametrize("removed", PLANNER)
def test_ac30_matcher_rejects_a_missing_element(name, removed):
    assert planner_rules_missing(joined(PLANNER_SAMPLES[name], removed)) == [removed]


def test_ac30_matcher_is_not_fooled_by_other_rules():
    old = ("Use the planner facts and never your memory. Call make_plan when the plan is not "
           "feasible. Write requirement names in full, never as codes.")
    assert planner_rules_missing(old) == PLANNER


def test_ac30_system_prompt_names_the_planner_and_hides_field_names():
    assert planner_rules_missing(AGENT_SYSTEM_PROMPT) == []
