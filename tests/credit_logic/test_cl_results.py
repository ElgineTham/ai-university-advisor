"""AC-9, AC-10, AC-19 and AC-20: notes, options, the sweep and unchanged results."""
import copy
import json
import re
from pathlib import Path

import pytest

from cl_helpers import (FOUR, SIX, call, check, decide, listed_credits, lowest_limits, options,
                        plan_with, request)

# specs/math-chem-bio.md: PSYCH 101, the unknown course of the recording, is a known course now. An
# unknown course takes its place when the recording is read; the recording itself is unchanged.
UNKNOWN = "ZZZ 101"
PRECHANGE = json.loads((Path(__file__).parent / "prechange_results.json").read_text("utf-8")
                       .replace("PSYCH 101", UNKNOWN))


# ---------------------------------------------------------------- notes (AC-9 and N1 to N4)

def test_ac9_no_courses_and_no_credits_has_no_notes(tb):
    c, _ = check(tb, request([], None))
    assert c["notes"] == []


@pytest.mark.parametrize("completed", [[UNKNOWN], []], ids=["unknown-only", "zero-total"])
def test_ac9_nothing_earned_has_no_notes(tb, completed):
    c, _ = check(tb, request(completed, 0 if not completed else None))
    assert c["notes"] == []


def test_contract_n1_for_a_known_course_only(tb):
    c, _ = check(tb, request(["CSE 121"], None))
    assert len(c["notes"]) == 1 and "180" in c["notes"][0]  # no N2: other is 0


NEG = r"(?:\b(?:never|not|avoid)\b|n't\b)"
TELL = r"\b(?:say|tell|explain|state|mention|note|point out|make (?:it |this )?clear|clarify)\w*\b"
LEFT = (r"\b(?:left|remaining|remains?|still|yet)\b[^.]{0,30}\b(?:take|taken|taking|do|complete|"
        r"earn)\b|\bremaining (?:courses?|credits?|work)\b|\b(?:courses?|credits?|what's) (?:left|"
        r"remaining)\b")
SHORT = (r"\bshort\b(?! (?:codes?|forms?|answers?|repl\w+))|\bshortfall\b|"
         r"\b(?:below|under|fewer than|less than)\b[^.]{0,20}\b180\b|"
         r"\b(?:needs?|lacks?|missing)\b[^.]{0,20}\bmore credits\b")
NEVER_SUGGEST = (NEG + r"[^.;]{0,30}\b(?:suggest|say|said|tell|impl|claim|warn|state|stating|"
                 r"indicat|call|describ|present|treat|conclud|report)\w*\b[^.;]{0,120}(?:"
                 + SHORT + ")")


def n1_ok(note):
    """Replaces the old prompt rule about credit totals (AC-33 of specs/chat-page.md)."""
    s = note.replace("\u2019", "'")
    return bool(re.search(r"(?i)\btotals?\b", s) and re.search(LEFT, s, re.I)
                and re.search(TELL, re.sub(NEVER_SUGGEST, "", s, flags=re.I), re.I)
                and re.search(NEVER_SUGGEST, s, re.I))


N1 = ("The plan's total counts only what is left to take; say so, and never suggest that the "
      "student ends up short of 180 credits because of it.")


@pytest.mark.parametrize("note", [N1, "Tell the student the plan total covers just the remaining "
                                  "courses. Don't say they are short of 180 because of that."])
def test_contract_n1_matcher_accepts(note):
    assert n1_ok(note)


@pytest.mark.parametrize("old,new", [
    ("counts only what is left to take", "counts everything"),
    ("; say so,", ","),
    (", and never suggest that the student ends up short of 180 credits because of it", ""),
    ("never suggest", "suggest"),
])
def test_contract_n1_matcher_rejects(old, new):
    assert old in N1 and not n1_ok(N1.replace(old, new))


def test_contract_n1_text(tb):
    note = call(tb, request(FOUR, None))["notes"][0]
    assert n1_ok(note), note


def test_contract_n3_asks_about_areas(tb):
    note = call(tb, request(FOUR, 60))["notes"][2]
    low = note.lower()
    assert "17" in note and re.search(r"\bask", low)
    assert re.search(r"(don't|do not|not) know|unknown", low), note
    assert "requirement" in low and re.search(r"shorten|shorter", low), note


@pytest.mark.parametrize("total,plan_total,unused", [
    (37, 147, 0), (38, 142, 0), (42, 142, 0), (43, 137, 0), (44, 137, 1), (48, 137, 5)])
def test_contract_n3_around_the_last_elective(tb, total, plan_total, unused):
    c, _ = check(tb, request(FOUR, total))
    assert c["plan"]["total_credits"] == plan_total
    assert c["facts"]["earned_credits"]["not_used_yet"] == unused
    assert len(c["notes"]) == (3 if unused else 2)


def test_contract_notes_on_an_infeasible_result(tb):
    c, _ = check(tb, request(SIX, 48, [("NSc", 10, "unclear")], graduate_by="SP2027"))
    assert c["feasible"] is False
    assert c["facts"]["earned_credits"]["not_used_yet"] is None
    assert len(c["notes"]) == 3  # N1, N2, N4


# ---------------------------------------------------------------- AC-10: options

def opts(c):
    return [(o["credit_limit"], o["include_summer"], o["plan"] is not None)
            for o in c["options"]]


def infeasible(tb, inp):
    c, _ = check(tb, inp)
    assert c["feasible"] is False
    return c


def base(**kw):
    kw.setdefault("completed", [])
    return request(**kw)


@pytest.mark.parametrize("kw,expected", [
    ({"max_credits": 12}, [(17, False, True), (15, True, True)]),
    ({"max_credits": 12, "include_summer": True}, [(17, False, True), (15, True, True)]),
    ({"max_credits": 15}, [(17, False, True), (15, True, True)]),
    ({"max_credits": 16}, [(17, False, True), (16, True, True)]),
    # lowest limit at 18
    ({"max_credits": 12, "starting_points": {"programming": "CSE 123"}},
     [(18, False, True), (15, True, True)]),
    # no lowest limit without summer; with summer above 18 and the request: no plan
    ({"max_credits": 12, "graduate_by": "SP2029"}, [(19, True, False)]),
    ({"max_credits": 18, "graduate_by": "SP2029", "include_summer": True}, [(19, True, False)]),
    # above 18 but not above the request: planned
    ({"max_credits": 19, "graduate_by": "SP2029"}, [(19, True, True)]),
    # no lowest limit at all
    ({"graduate_by": "AU2028"}, []),
], ids=repr)
def test_ac10_options(tb, kw, expected):
    c = infeasible(tb, base(**kw))
    assert opts(c) == expected
    for o in c["options"]:
        assert set(o) == {"credit_limit", "include_summer", "plan", "facts"}
        if o["plan"] is None:
            assert o["facts"] is None
        else:
            assert set(o["facts"]) == {"last_course_quarter", "last_quarter",
                                       "heaviest_quarter_credits", "summer_quarters"}


def test_ac10_lowest_limit_above_18_without_summer(tb):
    inp = request(FOUR, None, start="WI2027", graduate_by="WI2030", max_credits=12)
    assert lowest_limits(inp, None)["without_summer"] == 19  # guard
    c = infeasible(tb, inp)
    assert opts(c) == [(19, False, False), (15, True, True)]


def test_ac10_variant_the_planner_rejects_is_left_out(tb):
    c = infeasible(tb, base(graduate_by="AU2032", max_credits=8))
    assert opts(c) == [(11, False, True)]


def test_ac10_summer_start_has_only_the_summer_option(tb):
    c = infeasible(tb, base(start="SU2026", max_credits=12, include_summer=True))
    assert [o["include_summer"] for o in c["options"]] == [True]


@pytest.mark.parametrize("kw", [{"include_summer": True}, {"max_credits": 18}], ids=repr)
def test_ac10_feasible_results_have_no_options(tb, kw):
    c, _ = check(tb, base(**kw))
    assert c["feasible"] is True and "options" not in c


def test_ac10_options_use_the_credits(tb):
    plain = infeasible(tb, request(FOUR, None, max_credits=12))
    inp = request(FOUR, 60, [("SSc", 15, "extra")], max_credits=8)
    c = infeasible(tb, inp)
    assert c["options"] == options(inp, {"SSc": 15, "TOTAL": 42},
                                   c["facts"]["lowest_credit_limit"])
    assert c["options"] != plain["options"]
    assert c["options"][0]["plan"]["total_credits"] == 122


# ---------------------------------------------------------------- AC-19: sweep

COURSES = {"none": [], "four": FOUR, "six": SIX, "unknown": [UNKNOWN, "CSE 121"]}
AREAS = [[], [("NSc", 10)], [("NSc", 40)], [("SSc", 10)], [("RSN", 5), ("NSc", 10)],
         [("AoI", 15), ("DIV", 5)]]


@pytest.mark.parametrize("source", ["included", "extra", "unclear"])
@pytest.mark.parametrize("name", COURSES)
def test_ac19_sweep(tb, name, source):
    done = COURSES[name]
    listed = listed_credits(done)
    rooms = [(None, None), (None, 0), (None, 10), (None, 60)]
    if listed:
        rooms.append((listed - 1, None))
    rooms += [(t, None) for t in (listed, listed + 9, listed + 10, listed + 30, 150, 200)]
    plans = questions = 0
    for total, other in rooms:
        for areas in AREAS:
            inp = request(done, total, [(a, n, source) for a, n in areas] or None, other=other)
            d = decide(inp)
            c = call(tb, inp)
            where = (total, other, areas)
            assert c == call(tb, copy.deepcopy(inp)), where
            if d["ask"]:
                questions += 1
                assert c == {"ask_student": d["ask"]}, where
                continue
            plans += 1
            assert c["feasible"] is True, where
            assert c["plan"] == plan_with(inp, d["credits"]), where
            e = c["facts"]["earned_credits"]
            assert e["total"] + c["plan"]["total_credits"] >= 180, where
            assert e["from_listed_courses"] == listed, where
            if total is not None:
                assert e["total"] == total, where
    assert plans and (questions or (source != "extra" and name == "none"))


# ---------------------------------------------------------------- AC-20

@pytest.mark.parametrize("case", PRECHANGE,
                         ids=[str(i) for i in range(len(PRECHANGE))])
def test_ac20_identical_to_the_recorded_version_before_the_change(tb, case):
    """prechange_results.json: recorded from the tool before this change."""
    c = call(tb, copy.deepcopy(case["input"]))
    old = case["result"]
    new_keys = {"notes"} | (set() if old["feasible"] else {"options"})
    assert set(c) == set(old) | new_keys
    assert {k: c[k] for k in old} == old


@pytest.mark.parametrize("completed", [[], FOUR, SIX, [UNKNOWN, "CSE 121"]], ids=repr)
@pytest.mark.parametrize("over", [{}, {"include_summer": True, "max_credits": 15},
                                  {"max_credits": 12}], ids=repr)
def test_ac20_same_as_the_planner_called_directly(tb, completed, over):
    for total, credits in ((None, None), (80, "total")):
        inp = request(completed, total, **over)
        if credits:
            credits = {"TOTAL": total - listed_credits(completed)}
        d = decide(inp)
        assert d["credits"] == credits
        check(tb, inp)
