"""specs/credit-logic-in-code.md AC-1 to AC-8, AC-13, AC-14, AC-16 to AC-18: the decisions."""
import copy

import pytest

from cl_helpers import (FOUR, SIX, T1, T2, T3, T4, call, check, decide, item, outcome,
                        plan_with, planner_calls, request)


def asked(tb, inp, text):
    c, _ = check(tb, inp)
    assert c == {"ask_student": text}


def planned(tb, inp, credits):
    """A plan, with every planner call (limit search and options too) given `credits`."""
    (c, d), seen = planner_calls(lambda: check(tb, inp))
    assert "ask_student" not in c, c
    assert d["credits"] == credits, d  # guard on the oracle: the spec's numbers
    _, seen = planner_calls(lambda: call(tb, inp))
    allowed = [credits] + ([d["all_added"]] if d["compared"] else [])
    assert seen and credits in seen
    assert all(s in allowed for s in seen), [s for s in seen if s not in allowed][:3]
    if not d["compared"]:
        assert all(s == credits for s in seen)
    return c


def n4(content):
    return [n for n in content["notes"] if "correct" in n.lower()]


def total_credits(c):
    return c["plan"]["total_credits"]


# ---------------------------------------------------------------- AC-1 to AC-8

def test_ac1_unclear_with_no_room_is_included(tb):
    c = planned(tb, request(SIX, 28, [("NSc", 10, "unclear")]), {"TOTAL": 0})
    assert total_credits(c) == 152
    assert c["plan"] == call(tb, request(SIX, 28))["plan"]
    (note,) = n4(c)
    assert "10" in note and "Natural Sciences" in note


def test_ac2_extra_without_a_total(tb):
    c = planned(tb, request(SIX, None, [("NSc", 10, "extra")]), {"NSc": 10})
    assert total_credits(c) == 142
    assert n4(c) == []


def test_ac3_unclear_without_a_total_asks(tb):
    asked(tb, request(SIX, None, [("NSc", 10, "unclear")]),
          "Are your 10 Natural Sciences credits from the courses you listed, or extra credits "
          "on top of them?")


def test_ac4_unclear_with_room_is_compared_with_the_planner(tb):
    inp = request(SIX, 48, [("NSc", 10, "unclear")])
    none, added = outcome(inp, {"TOTAL": 20}), outcome(inp, {"NSc": 10, "TOTAL": 20})
    c, _ = check(tb, inp)
    if none == added:
        assert c["plan"] == none[1] and n4(c)
    else:
        assert c == {"ask_student": T4.format("10 Natural Sciences")}
    assert none == added  # SIX already covers NSc, so today there is no question


@pytest.mark.parametrize("source", ["unclear", "included"])
def test_ac5_area_no_listed_course_is_in_is_extra(tb, source):
    c = planned(tb, request(SIX, 48, [("SSc", 10, source)]), {"SSc": 10, "TOTAL": 20})
    assert n4(c) == []


def test_ac6_included_beyond_the_listed_courses(tb):
    c = planned(tb, request(["PHYS 121", "CHEM 142"], 30, [("NSc", 15, "included")]),
                {"NSc": 5, "TOTAL": 20})
    (note,) = n4(c)
    assert "10" in note and "Natural Sciences" in note and "15" not in note


def test_ac7_total_without_areas(tb):
    c = planned(tb, request(FOUR, 60), {"TOTAL": 42})
    assert total_credits(c) == 137
    assert c["facts"]["earned_credits"] == {"total": 60, "from_listed_courses": 18, "other": 42,
                                            "not_used_yet": 17}
    n1, n2, n3 = c["notes"]
    assert "180" in n1 and "60" in n2 and "17" in n3


def test_ac7_total_with_an_extra_area(tb):
    c = planned(tb, request(FOUR, 60, [("SSc", 15, "extra")]), {"SSc": 15, "TOTAL": 42})
    assert total_credits(c) == 122


def test_ac8_other_credits(tb):
    c = planned(tb, request(["CSE 121", "MATH 124"], None, other=40), {"TOTAL": 40})
    assert c["facts"]["earned_credits"]["total"] == 49
    assert c["facts"]["earned_credits"]["from_listed_courses"] == 9


def test_contract_other_credits_include_the_extra_area_credits(tb):
    c = planned(tb, request(FOUR, None, [("SSc", 15, "extra")], other=40),
                {"SSc": 15, "TOTAL": 40})
    assert c["facts"]["earned_credits"]["total"] == 58


# ---------------------------------------------------------------- AC-13, AC-14: questions

@pytest.mark.parametrize("source", ["included", "extra", "unclear"])
def test_ac13_area_beyond_the_total(tb, source):
    asked(tb, request(SIX, 28, [("SSc", 10, source)]), T2.format(28, 38))


def test_ac13_extra_area_beyond_the_total(tb):
    asked(tb, request(SIX, 28, [("NSc", 10, "extra")]), T2.format(28, 38))


def test_ac14_total_below_the_courses(tb):
    asked(tb, request(FOUR, 10),
          "You said you have 10 credits in total, but the courses you listed already add up "
          "to 18. Which is right?")


def test_ac14_areas_beyond_other_credits(tb):
    asked(tb, request(FOUR, None, [("SSc", 15, "extra")], other=10),
          "You said you have 10 credits on top of your courses, but the areas you named add up "
          "to 15. Which is right?")


def test_contract_t2_text(tb):
    asked(tb, request(SIX, 28, [("SSc", 10, "extra")]),
          "You said you have 28 credits in total, but the courses you listed and your other "
          "credits add up to 38. Which is right?")


def test_contract_t1_comes_before_the_area_questions(tb):
    asked(tb, request(FOUR, 10, [("SSc", 15, "extra"), ("NSc", 5, "unclear")]),
          T1.format(10, 18))


def test_contract_asking_never_reaches_the_planner(tb):
    for inp in (request(FOUR, 10), request(SIX, 28, [("SSc", 10, "extra")]),
                request(FOUR, None, [("SSc", 15, "extra")], other=10)):
        c, seen = planner_calls(lambda: call(tb, inp))
        assert list(c) == ["ask_student"] and seen == []


@pytest.mark.parametrize("completed,total,n", [(SIX, None, 10), (["CSE 121"], 8, 4)])
def test_contract_t4_text(tb, completed, total, n):
    asked(tb, request(completed, total, [("NSc", n, "unclear")]),
          T4.format(f"{n} Natural Sciences"))


def test_contract_t4_several_areas_in_catalog_order(tb):
    areas = [("NSc", 10, "unclear"), ("RSN", 5, "unclear")]
    for order in (areas, areas[::-1]):
        asked(tb, request(SIX, None, order),
              "Are your 5 Reasoning and 10 Natural Sciences credits from the courses you listed, "
              "or extra credits on top of them?")


def test_contract_t4_names_the_full_unclear_number(tb):
    # 40 NSc: 28 could be from SIX, 12 can't; the question still says 40
    asked(tb, request(SIX, None, [("NSc", 25, "unclear"), ("NSc", 15, "unclear")]),
          T4.format("40 Natural Sciences"))


def test_contract_t4_leaves_out_areas_with_nothing_undecided(tb):
    # SSc can't be from SIX, so it is sure extra and not part of the question
    asked(tb, request(SIX, None, [("NSc", 10, "unclear"), ("SSc", 5, "unclear")]),
          T4.format("10 Natural Sciences"))


# SIX has courses in Reasoning, Natural Sciences and Areas of Inquiry
THREE = [("AoI", 15, "unclear"), ("NSc", 10, "unclear"), ("RSN", 5, "unclear")]
THREE_TEXT = ("Are your 5 Reasoning, 10 Natural Sciences and 15 Areas of Inquiry (any of A&H, "
              "SSc, NSc) credits from the courses you listed, or extra credits on top of them?")


def test_contract_t4_three_areas(tb):
    for order in (THREE, THREE[::-1]):
        asked(tb, request(SIX, None, order), THREE_TEXT)


def test_contract_t4_four_areas(tb):
    # LING 200 is in A&H, SSc, Reasoning and Areas of Inquiry
    areas = [("AoI", 4, "unclear"), ("SSc", 3, "unclear"), ("A&H", 2, "unclear"),
             ("RSN", 1, "unclear")]
    asked(tb, request(["LING 200"], None, areas),
          T4.format("1 Reasoning, 2 Arts and Humanities, 3 Social Sciences and 4 Areas of "
                    "Inquiry (any of A&H, SSc, NSc)"))


def test_contract_t4_three_areas_leaves_out_one_with_nothing_undecided(tb):
    # no course in SIX is in SSc, so it is not named, whether three or two areas remain
    asked(tb, request(SIX, None, THREE + [("SSc", 5, "unclear")]), THREE_TEXT)
    asked(tb, request(SIX, None, [("RSN", 5, "unclear"), ("SSc", 5, "unclear"),
                                  ("NSc", 10, "unclear")]),
          T4.format("5 Reasoning and 10 Natural Sciences"))


def test_contract_both_infeasible_with_different_lists_asks(tb):
    inp = request(FOUR, None, [("NSc", 10, "unclear")], graduate_by="AU2026", max_credits=8)
    none, added = outcome(inp, None), outcome(inp, {"NSc": 10})
    assert none[0] == added[0] == "infeasible" and none != added  # guard
    asked(tb, inp, T4.format("10 Natural Sciences"))


def test_contract_both_infeasible_with_equal_lists_is_included(tb):
    inp = request(SIX, 38, [("NSc", 10, "unclear")], graduate_by="SP2027")
    none, added = outcome(inp, {"TOTAL": 10}), outcome(inp, {"NSc": 10, "TOTAL": 10})
    assert none[0] == "infeasible" and none == added  # guard
    c = planned(tb, inp, {"TOTAL": 10})
    assert c["feasible"] is False and n4(c)


# ---------------------------------------------------------------- AC-16: exact boundaries

@pytest.mark.parametrize("credits", [9, 10])
def test_ac16_sure_extra_within_the_total(tb, credits):
    planned(tb, request(SIX, 38, [("SSc", credits, "extra")]), {"SSc": credits, "TOTAL": 10})


def test_ac16_sure_extra_one_over_the_total(tb):
    asked(tb, request(SIX, 38, [("SSc", 11, "extra")]), T2.format(38, 39))


def test_ac16_sure_extra_exactly_other_credits(tb):
    planned(tb, request(SIX, None, [("SSc", 15, "extra")], other=15),
            {"SSc": 15, "TOTAL": 15})


def test_ac16_sure_extra_one_over_other_credits(tb):
    asked(tb, request(SIX, None, [("SSc", 16, "extra")], other=15), T3.format(15, 16))


def test_ac16_sure_extra_added_over_several_areas(tb):
    areas = [("SSc", 5, "extra"), ("A&H", 5, "extra")]
    planned(tb, request(SIX, 38, areas), {"SSc": 5, "A&H": 5, "TOTAL": 10})
    asked(tb, request(SIX, 37, areas), T2.format(37, 38))


def test_ac16_part_beyond_the_courses_counts_against_the_room(tb):
    # 38 NSc included on 28 listed: 10 sure extra
    planned(tb, request(SIX, 38, [("NSc", 38, "included")]), {"NSc": 10, "TOTAL": 10})
    asked(tb, request(SIX, 38, [("NSc", 39, "included")]), T2.format(38, 39))


PAIR = ["PHYS 121", "CHEM 142"]  # 10 credits, both NSc


ONE = ["CSE 121"]  # 4 credits, NSc


@pytest.mark.parametrize("total,other", [(8, None), (None, 4)], ids=["total", "other"])
def test_ac16_undecided_exactly_filling_the_room_is_compared(tb, total, other):
    inp = request(ONE, total, [("NSc", 4, "unclear")], other=other)
    assert outcome(inp, {"TOTAL": 4}) != outcome(inp, {"NSc": 4, "TOTAL": 4})  # guard
    asked(tb, inp, T4.format("4 Natural Sciences"))


@pytest.mark.parametrize("total,other", [(7, None), (None, 3)], ids=["total", "other"])
def test_ac16_undecided_one_over_the_room_is_included(tb, total, other):
    inp = request(ONE, total, [("NSc", 4, "unclear")], other=other)
    c = planned(tb, inp, {"TOTAL": 3})
    assert decide(inp)["compared"] is False and n4(c)


def test_ac16_sure_plus_undecided_over_the_room_is_included(tb):
    # 5 sure SSc + 10 undecided NSc against 14
    inp = request(PAIR, 24, [("NSc", 10, "unclear"), ("SSc", 5, "extra")])
    c = planned(tb, inp, {"SSc": 5, "TOTAL": 14})
    assert n4(c)


# ---------------------------------------------------------------- AC-17: unknown courses

MIXED = ["PSYCH 101", "CSE 121"]


def test_ac17_unknown_course_included_beyond_is_added(tb):
    c = planned(tb, request(MIXED, None, [("SSc", 5, "included")]), {"SSc": 5})
    assert c["plan"]["ignored_completed"] == ["PSYCH 101"]


def test_ac17_all_known_included_beyond_is_not_added(tb):
    c = planned(tb, request(["CSE 121"], None, [("SSc", 5, "included")]), None)
    (note,) = n4(c)
    assert "5" in note and "Social Sciences" in note


def test_contract_unclear_beyond_is_added_even_when_all_courses_are_known(tb):
    planned(tb, request(["CSE 121"], None, [("SSc", 5, "unclear")]), {"SSc": 5})


def test_contract_included_beyond_with_a_room_is_added(tb):
    planned(tb, request(["CSE 121"], None, [("SSc", 5, "included")], other=5),
            {"SSc": 5, "TOTAL": 5})


# ---------------------------------------------------------------- AC-18

def test_ac18_included_is_taken_before_unclear(tb):
    # in_area = 10: included takes 8, unclear has 2 undecided and 6 sure extra
    inp = request(PAIR, 30, [("NSc", 8, "unclear"), ("NSc", 8, "included")])
    d = decide(inp)
    assert d["ask"] is None and d["credits"] == {"NSc": 6, "TOTAL": 20}
    check(tb, inp)


def test_ac18_several_areas_sources_and_a_repeated_area(tb):
    areas = [("NSc", 3, "extra"), ("NSc", 2, "extra"), ("SSc", 4, "included"),
             ("SSc", 1, "unclear"), ("A&H", 5, "extra"), ("NSc", 30, "included")]
    c = planned(tb, request(SIX, 80, areas),
                {"NSc": 7, "SSc": 5, "A&H": 5, "TOTAL": 52})
    (note,) = n4(c)
    assert "28" in note and "Natural Sciences" in note


def test_ac18_same_area_items_are_added_up(tb):
    split = [("NSc", 6, "included"), ("NSc", 9, "included")]
    a = call(tb, request(PAIR, 30, split))
    assert a == call(tb, request(PAIR, 30, [("NSc", 15, "included")]))


def test_ac18_two_areas_not_added_are_in_one_note(tb):
    c, _ = check(tb, request(SIX, 28, [("NSc", 10, "unclear"), ("RSN", 5, "included")]))
    (note,) = n4(c)
    assert "10" in note and "Natural Sciences" in note and "Reasoning" in note and "5" in note


@pytest.mark.parametrize("source", ["included", "extra", "unclear"])
def test_ac18_zero_credits(tb, source):
    c, _ = check(tb, request(SIX, 28, [("NSc", 0, source), ("SSc", 0, source)]))
    assert n4(c) == []
    assert c["plan"] == call(tb, request(SIX, 28))["plan"]


@pytest.mark.parametrize("total", [None, 40])
def test_ac18_null_and_empty_are_the_same_as_absent(tb, total):
    base = request(SIX, total)
    want = call(tb, base)
    assert call(tb, dict(base, area_credits=[])) == want
    assert call(tb, dict(base, area_credits=None, other_credits=None)) == want


def test_contract_spellings_and_duplicates_count_once(tb):
    done = ["phys121", "PHYS 121", "chem-142"]
    c, _ = check(tb, request(done, 30, [("NSc", 15, "included")]))
    assert c["facts"]["earned_credits"]["from_listed_courses"] == 10
    asked(tb, request(done, 9), T1.format(9, 10))


def test_contract_inputs_are_not_mutated_and_calls_are_repeatable(tb):
    from advisor.tools import Toolbox
    inp = request(PAIR, 30, [("NSc", 15, "included"), ("NSc", 2, "unclear")])
    before = copy.deepcopy(inp)
    a = call(tb, inp)
    assert a == call(tb, inp) == call(Toolbox(), inp)
    assert inp == before


def test_contract_item_order_does_not_matter(tb):
    areas = [("NSc", 8, "unclear"), ("SSc", 5, "extra"), ("NSc", 8, "included")]
    assert call(tb, request(PAIR, 40, areas)) == call(tb, request(PAIR, 40, areas[::-1]))
