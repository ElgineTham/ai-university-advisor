"""AC-1 to AC-5 and AC-10 to AC-14 of specs/total-credits.md: the numbers."""
import copy

import pytest

from advisor.tools import Toolbox
from credits_helpers import (BASE, FOUR, credit_inputs, earned, electives, lowest_limits, planner_calls,
                             reference, reject, request, run)
from pf_helpers import gen_ed_data, small_data, write


def facts_of(content):
    return content["facts"]["earned_credits"]


# ---------------------------------------------------------------- AC-1 to AC-5

def test_ac1_four_courses_total_60(tb):
    c = run(tb, request(60))
    assert c["feasible"] is True
    assert c["plan"]["total_credits"] == 137
    assert facts_of(c) == earned(60, 18, 42, 17)
    assert c["plan"] == reference({"TOTAL": 42})


def test_ac2_four_courses_null_is_the_plan_as_before(tb):
    c = run(tb, request(None))
    assert c["plan"]["total_credits"] == 162
    assert facts_of(c) == earned(18, 18, 0, 0)
    assert c["plan"] == reference(None)


def test_ac3_total_with_an_area(tb):
    c = run(tb, request(60, areas={"SSc": 15}))
    assert c["plan"] == reference({"SSc": 15, "TOTAL": 42})
    assert c["plan"]["total_credits"] == 122  # shorter than AC-1's 137
    # uncategorised 42 - 15 = 27; 60 + 122 - 180 = 2
    assert facts_of(c) == earned(60, 18, 42, 2)


def test_ac4_null_with_a_planner_total(tb):
    done = ["CSE 121", "MATH 124"]
    c = run(tb, request(None, completed=done, areas={"TOTAL": 40}))
    assert c["plan"] == reference({"TOTAL": 40}, done)
    assert c["plan"]["total_credits"] == 146
    # 4 + 5 listed, 40 other; 49 + 146 - 180 = 15
    assert facts_of(c) == earned(49, 9, 40, 15)


def test_ac4_null_with_areas_only(tb):
    c = run(tb, request(None, completed=[], areas={"SSc": 15}))
    assert c["plan"] == reference({"SSc": 15}, [])
    assert facts_of(c) == earned(15, 0, 15, 0)


def test_ac5_unknown_course_is_not_listed_credit(tb):
    done = ["CSE 121", "MATH 124", "ENGL 131"]
    c = run(tb, request(30, completed=done))
    assert c["plan"]["ignored_completed"] == ["ENGL 131"]
    assert facts_of(c) == earned(30, 9, 21, 0)
    assert c["plan"] == reference({"TOTAL": 21}, done)


# ---------------------------------------------------------------- what the planner is given

@pytest.mark.parametrize("total,cc,expected", [
    (60, "absent", {"TOTAL": 42}),
    (60, None, {"TOTAL": 42}),
    (60, {}, {"TOTAL": 42}),
    (60, {"SSc": 15, "A&H": 5}, {"SSc": 15, "A&H": 5, "TOTAL": 42}),
    (18, "absent", {"TOTAL": 0}),
    (None, {"SSc": 15}, {"SSc": 15}),
    (None, {"SSc": 5, "TOTAL": 40}, {"SSc": 5, "TOTAL": 40}),
], ids=repr)
def test_contract_every_planner_call_gets_the_same_credits(tb, total, cc, expected):
    """Includes the lowest-limit search behind `facts`."""
    inp = request(total)
    if cc != "absent":
        inp.update({"area_credits": None, "other_credits": None} if cc is None
                   else credit_inputs(cc))
    before = copy.deepcopy(inp)
    _, seen = planner_calls(lambda: run(tb, inp))
    assert len(seen) > 1
    assert all(s == expected for s in seen), [s for s in seen if s != expected][:3]
    assert inp == before


@pytest.mark.parametrize("cc", ["absent", None])
def test_contract_null_without_credits_gives_the_planner_none_of_them(tb, cc):
    inp = request(None)
    if cc != "absent":
        inp.update(area_credits=cc, other_credits=cc)
    _, seen = planner_calls(lambda: run(tb, inp))
    assert seen and all(s in (None, {}) for s in seen)


def test_contract_same_call_twice_is_equal(tb):
    inp = request(60, areas={"SSc": 15})
    assert run(tb, inp) == run(tb, inp) == run(Toolbox(), inp)


@pytest.mark.parametrize("total", [None, 60])
def test_contract_earned_credits_beside_the_other_facts(tb, total):
    assert set(run(tb, request(total))["facts"]) == {
        "credit_limit", "include_summer", "lowest_credit_limit", "last_course_quarter",
        "last_quarter", "heaviest_quarter_credits", "summer_quarters", "earned_credits"}


# ---------------------------------------------------------------- AC-10, 11, 12

def test_ac10_total_equal_to_listed(tb):
    c = run(tb, request(18))
    assert facts_of(c) == earned(18, 18, 0, 0)
    assert c["plan"] == reference(None)


def test_ac10_total_equal_to_listed_plus_areas(tb):
    c = run(tb, request(33, areas={"SSc": 15}))
    assert facts_of(c) == earned(33, 18, 15, 0)
    assert c["plan"] == reference({"SSc": 15, "TOTAL": 15})


def test_ac11_zero_with_no_courses(tb):
    c = run(tb, request(0, completed=[]))
    assert facts_of(c) == earned(0, 0, 0, 0)
    assert c["plan"] == reference({"TOTAL": 0}, [])


@pytest.mark.parametrize("done,expected", [
    ([], earned(400, 0, 400, 375)),     # plan 155: 400 + 155 - 180
    (FOUR, earned(400, 18, 382, 357)),  # plan 137: 400 + 137 - 180
], ids=["no-courses", "four"])
def test_ac11_400_works(tb, done, expected):
    c = run(tb, request(400, completed=done))
    assert facts_of(c) == expected


@pytest.mark.parametrize("total", [-1, 401])
def test_ac11_outside_the_range(tb, total):
    reject(tb, request(total, completed=[]))


DUPES = ["CSE 121", "cse121", "CSE-121", " cse  121 ", "CSE 121", "math124", "MATH 124"]


def test_ac12_duplicates_and_spellings_count_once(tb):
    c = run(tb, request(20, completed=DUPES))
    assert facts_of(c) == earned(20, 9, 11, 0)


def test_ac12_boundary_uses_the_distinct_credits(tb):
    assert facts_of(run(tb, request(9, completed=DUPES))) == earned(9, 9, 0, 0)
    assert list(run(tb, request(8, completed=DUPES))) == ["ask_student"]


def test_ac12_null_counts_once_too(tb):
    assert facts_of(run(tb, request(None, completed=DUPES))) == earned(9, 9, 0, 0)


# Only other spellings, so the canonical one can't be what gets counted.
@pytest.mark.parametrize("done", [
    ["cse121", "math-124"],
    ["CSE-121", "math124"],
    [" cse  121 ", "Math 124"],
    ["cse121", "CSE-121", "math-124", "math124"],
], ids=repr)
def test_ac12_other_spellings_alone_are_counted(tb, done):
    c = run(tb, request(20, completed=done))
    assert facts_of(c) == earned(20, 9, 11, 0)
    assert c["plan"] == reference({"TOTAL": 11}, ["CSE 121", "MATH 124"])
    assert facts_of(run(tb, request(None, completed=done))) == earned(9, 9, 0, 0)
    assert list(run(tb, request(8, completed=done))) == ["ask_student"]


def test_ac12_four_lowercase_ids(tb):
    done = ["cse121", "cse122", "math124", "math125"]
    c = run(tb, request(60, completed=done))
    assert facts_of(c) == earned(60, 18, 42, 17)
    assert c["plan"] == reference({"TOTAL": 42})
    assert list(run(tb, request(17, completed=done))) == ["ask_student"]


# ---------------------------------------------------------------- AC-13

@pytest.mark.parametrize("total,areas,expected", [
    (60, None, earned(60, 18, 42, None)),
    (None, None, earned(18, 18, 0, None)),
    (60, {"SSc": 15}, earned(60, 18, 42, None)),
    (None, {"TOTAL": 40}, earned(58, 18, 40, None)),
], ids=["total", "null", "areas", "planner-total"])
def test_ac13_infeasible_has_earned_credits(tb, total, areas, expected):
    c = run(tb, request(total, areas=areas, graduate_by="SP2028"))
    assert c["feasible"] is False
    assert facts_of(c) == expected


@pytest.mark.parametrize("mc,feasible", [(13, False), (14, True)])
def test_ac13_lowest_limits_use_the_total(tb, mc, feasible):
    c = run(tb, request(60, max_credits=mc))
    assert c["feasible"] is feasible
    low = c["facts"]["lowest_credit_limit"]
    assert low == {"without_summer": 14, "with_summer": 10}
    assert low == lowest_limits({"TOTAL": 42})


def test_ac13_lowest_limits_without_a_total_are_higher(tb):
    c = run(tb, request(None, max_credits=13))
    assert c["facts"]["lowest_credit_limit"] == {"without_summer": 15, "with_summer": 13}


# ---------------------------------------------------------------- AC-14
# With FOUR: the planner gets total - 18; the fifth and last elective slot goes at total 43.

@pytest.mark.parametrize("total,plan_total,slots,unused", [
    (37, 147, 2, 0),
    (38, 142, 1, 0),
    (42, 142, 1, 0),  # 42 + 142 - 180 = 4, but an elective remains
    (43, 137, 0, 0),  # exactly 180
    (44, 137, 0, 1),
    (45, 137, 0, 2),
    (48, 137, 0, 5),
])
def test_ac14_around_the_last_elective(tb, total, plan_total, slots, unused):
    c = run(tb, request(total))
    assert (c["plan"]["total_credits"], electives(c["plan"])) == (plan_total, slots)
    assert facts_of(c) == earned(total, 18, total - 18, unused)


@pytest.mark.parametrize("total,unused", [
    (0, 0),     # free electives left
    (5, 0),     # plan 22, one elective left
    (8, 0),     # plan 17: 8 + 17 = 25
    (13, 5),
    (20, 12),
    (100, 92),
])
def test_contract_180_is_the_catalogs_own_total(tmp_path, total, unused):
    tb = Toolbox(catalog_path=write(tmp_path, gen_ed_data()))  # gen-ed total_credits 25
    c = run(tb, {"start": "AU2026", "graduate_by": "SP2030", "total_credits_earned": total})
    assert facts_of(c) == earned(total, 0, total, unused)


NO_GEN_ED = {"start": "AU2026", "graduate_by": "AU2027"}


def test_contract_no_gen_ed_section_null_works(tmp_path):
    tb = Toolbox(catalog_path=write(tmp_path, small_data()))
    c = run(tb, dict(NO_GEN_ED, completed=["A 100"], total_credits_earned=None))
    assert c["feasible"] is True
    assert facts_of(c) == earned(5, 5, 0, 0)


@pytest.mark.parametrize("total,done", [
    (0, []), (10, []), (400, []), (5, ["A 100"]), (60, ["A 100"]),
], ids=repr)
def test_contract_no_gen_ed_section_int_total_is_invalid_input(tmp_path, total, done):
    tb = Toolbox(catalog_path=write(tmp_path, small_data()))
    reject(tb, dict(NO_GEN_ED, completed=done, total_credits_earned=total))
