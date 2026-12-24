"""Section 1, overlapping courses: AC-1, AC-2, AC-14, AC-15, AC-16, AC-19."""
import copy

import pytest

from advisor.planner import make_plan, parse_catalog
from mr_helpers import (all_of, c, cat, credits_of, data, gen_ed, n_of, plan, planned, slots)


def abc(lister="B 100", extra=None):
    """A 100 and B 100 overlap; only `lister` says so. C 100 overlaps nothing."""
    courses = {"A 100": c(), "B 100": c(), "C 100": c()}
    other = {"A 100": "B 100", "B 100": "A 100"}[lister]
    courses[lister]["overlaps"] = [other]
    courses.update(extra or {})
    return courses


BOTH_SIDES = pytest.mark.parametrize("lister", ["A 100", "B 100"])


# ---------------------------------------------------------------- AC-1

@BOTH_SIDES
def test_ac1_n_of_skips_the_course_overlapping_a_picked_one(lister):
    p = plan(cat(abc(lister), [all_of("A 100"), n_of(1, "B 100", "C 100")]))
    assert planned(p) == ["A 100", "C 100"]
    assert p.overlaps == ()


@BOTH_SIDES
def test_ac1_n_of_within_one_list(lister):
    p = plan(cat(abc(lister), [n_of(2, "A 100", "B 100", "C 100")]))
    assert planned(p) == ["A 100", "C 100"]


@BOTH_SIDES
def test_ac1_credits_requirement(lister):
    p = plan(cat(abc(lister), [credits_of(10, "A 100", "B 100", "C 100")]))
    assert planned(p) == ["A 100", "C 100"]


@BOTH_SIDES
@pytest.mark.parametrize("done,other", [("A 100", "B 100"), ("B 100", "A 100")])
def test_ac1_n_of_skips_the_course_overlapping_a_completed_one(lister, done, other):
    p = plan(cat(abc(lister), [n_of(1, other, "C 100")]), completed=[done])
    assert planned(p) == ["C 100"]
    assert p.overlaps == ()


@BOTH_SIDES
def test_ac1_prerequisite_group_takes_first_course_that_does_not_overlap(lister):
    courses = abc(lister, {"X 100": c([["B 100", "C 100"]])})
    p = plan(cat(courses, [all_of("A 100", "X 100")]))
    assert planned(p) == ["A 100", "C 100", "X 100"]


def test_ac1_prerequisite_group_with_only_overlapping_courses_takes_the_first():
    courses = {"A 100": c(overlaps=["B 100", "C 100"]), "B 100": c(), "C 100": c(),
               "X 100": c([["B 100", "C 100"]])}
    p = plan(cat(courses, [all_of("X 100")]), completed=["A 100"])
    assert planned(p) == ["B 100", "X 100"]
    assert p.overlaps == (("B 100", "A 100"),)


def test_ac1_a_dearer_course_beats_an_overlapping_cheap_one():
    courses = abc(extra={"D 100": c(), "C 100": c([["D 100"]])})
    p = plan(cat(courses, [n_of(1, "B 100", "C 100")]), completed=["A 100"])
    assert planned(p) == ["C 100", "D 100"]


def test_ac1_overlap_is_not_passed_on():
    courses = {"A 100": c(overlaps=["B 100"]), "B 100": c(overlaps=["C 100"]), "C 100": c(),
               "D 100": c()}
    p = plan(cat(courses, [all_of("A 100"), n_of(1, "C 100", "D 100")]))
    assert planned(p) == ["A 100", "C 100"]
    assert p.overlaps == ()


def test_ac1_empty_overlaps_list_changes_nothing():
    courses = {"A 100": c(overlaps=[]), "B 100": c(overlaps=[])}
    p = plan(cat(courses, [n_of(2, "A 100", "B 100")]))
    assert planned(p) == ["A 100", "B 100"]
    assert p.overlaps == ()


# ---------------------------------------------------------------- AC-2: counted once

def math_data(requirements, nsc=9, total=29):
    courses = {"MATH 126": c(credits=4, gen_ed=["NSc"]),
               "MATH 136": c(gen_ed=["NSc"], overlaps=["MATH 126"]),
               "STAT 100": c()}
    return data(courses, requirements, gen_ed=gen_ed([("NSc", nsc)], total=total))


DONE = ["MATH 126", "MATH 136"]


def test_ac2_completed_pair_counts_once_in_total_and_gen_ed():
    catalog = parse_catalog(math_data([n_of(1, "MATH 126", "MATH 136")]))
    p = plan(catalog, completed=DONE, max_credits=20)
    # Only MATH 136 (5 credits) counts: NSc needs 4 more, so one slot; 29 - 5 - 5 = 19.
    assert planned(p) == []
    assert slots(p) == ["NSc"] + ["ELECTIVE"] * 4
    assert p.total_credits == 25
    assert p.overlaps == (("MATH 126", "MATH 136"),)


@pytest.mark.parametrize("requirement", [
    n_of(2, "MATH 126", "MATH 136", "STAT 100"),
    credits_of(9, "MATH 126", "MATH 136", "STAT 100"),
], ids=["n_of", "credits"])
def test_ac2_completed_pair_counts_once_in_a_requirement(requirement):
    p = plan(parse_catalog(math_data([requirement])), completed=DONE, max_credits=20)
    assert planned(p) == ["STAT 100"]


def test_ac2_most_credits_are_counted_first():
    courses = {"AAA 100": c(credits=4, overlaps=["ZZZ 100"]), "ZZZ 100": c()}
    p = plan(cat(courses, [n_of(1, "AAA 100", "ZZZ 100")], gen_ed=gen_ed([("DIV", 0)], total=10)),
             completed=["AAA 100", "ZZZ 100"])
    assert p.overlaps == (("AAA 100", "ZZZ 100"),)
    assert slots(p) == ["ELECTIVE"]  # 10 - 5


@pytest.mark.parametrize("done", [["X 101", "X 102"], ["X 102", "X 101"]])
def test_ac2_ac19_equal_credits_are_counted_by_id(done):
    courses = {"X 101": c(overlaps=["X 102"]), "X 102": c()}
    p = plan(cat(courses, [n_of(1, "X 101", "X 102")], gen_ed=gen_ed([("DIV", 0)], total=10)),
             completed=done)
    assert p.overlaps == (("X 102", "X 101"),)


def test_ac2_chain_of_completed_courses():
    """A~B~C: A counts, B is skipped, and C counts because B was not counted."""
    courses = {"A 100": c(overlaps=["B 100"]), "B 100": c(overlaps=["C 100"]), "C 100": c()}
    p = plan(cat(courses, [n_of(1, "A 100", "B 100")], gen_ed=gen_ed([("DIV", 0)], total=15)),
             completed=["C 100", "B 100", "A 100"])
    assert p.overlaps == (("B 100", "A 100"),)
    assert slots(p) == ["ELECTIVE"]  # 15 - 5 - 5


def test_ac2_other_is_the_first_counted_course_it_overlaps():
    courses = {"A 100": c(), "B 100": c(), "C 100": c(credits=4, overlaps=["B 100", "A 100"])}
    p = plan(cat(courses, [all_of("A 100")], gen_ed=gen_ed([("DIV", 0)], total=10)),
             completed=["C 100", "B 100", "A 100"])
    assert p.overlaps == (("C 100", "A 100"),)


def test_ac2_overlaps_are_listed_completed_first_then_in_picked_order():
    """Order of the walk in section 1 (the spec gives no other order for the tuple)."""
    courses = {"A 100": c(), "B 100": c(overlaps=["A 100"]),
               "M 100": c(), "D 100": c(overlaps=["M 100"]),
               "Z 100": c(), "E 100": c(overlaps=["Z 100"])}
    p = plan(cat(courses, [all_of("Z 100", "M 100", "E 100", "D 100")],
                 gen_ed=gen_ed([("DIV", 0)])), completed=["A 100", "B 100"])
    assert p.overlaps == (("B 100", "A 100"), ("E 100", "Z 100"), ("D 100", "M 100"))


def test_ac2_planned_courses_are_counted_in_the_order_picked_not_by_id_or_credits():
    courses = {"A 100": c(), "B 200": c(credits=4, overlaps=["A 100"])}
    p = plan(cat(courses, [all_of("B 200", "A 100")], gen_ed=gen_ed([("DIV", 0)], total=14)))
    assert p.overlaps == (("A 100", "B 200"),)
    assert slots(p) == ["ELECTIVE"] * 2  # 14 - 4


def test_ac2_overlaps_are_named_without_gen_ed():
    """Literal reading: `overlaps` is filled for a catalog with no gen_ed section too."""
    p = plan(cat(abc(), [all_of("C 100")]), completed=["A 100", "B 100"])
    assert p.overlaps == (("B 100", "A 100"),)


def test_ac2_total_skips_a_course_that_still_counts_inside_its_requirement():
    """X is outside the list and overlaps B. B is dropped from the total and gen-ed only."""
    courses = {"B 100": c(credits=4, gen_ed=["NSc"]), "C 100": c(),
               "X 100": c(overlaps=["B 100"])}
    p = plan(cat(courses, [n_of(1, "B 100", "C 100")], gen_ed=gen_ed([("NSc", 4)], total=15)),
             completed=["B 100", "X 100"], max_credits=20)
    assert planned(p) == []
    assert p.overlaps == (("B 100", "X 100"),)
    assert slots(p) == ["NSc", "ELECTIVE"]  # NSc is not covered; 15 - 5 - 5


# ---------------------------------------------------------------- AC-14

def intro(requirement):
    courses = {"CSE 122": c(credits=4), "CSE 123": c(credits=4),
               "CSE 143": c(overlaps=["CSE 122", "CSE 123"])}
    return cat(courses, [requirement])


@pytest.mark.parametrize("requirement", [
    all_of("CSE 122", "CSE 123"), n_of(2, "CSE 122", "CSE 123", "CSE 143"),
], ids=["all_of", "n_of"])
def test_ac14_two_courses_sharing_an_overlap_are_both_planned(requirement):
    p = plan(intro(requirement))
    assert planned(p) == ["CSE 122", "CSE 123"]
    assert p.overlaps == ()


def test_ac14_both_are_skipped_against_the_completed_course():
    p = plan(intro(all_of("CSE 122", "CSE 123")), completed=["CSE 143"])
    assert planned(p) == ["CSE 122", "CSE 123"]
    assert p.overlaps == (("CSE 122", "CSE 143"), ("CSE 123", "CSE 143"))


# ---------------------------------------------------------------- AC-15

def test_ac15_required_course_is_planned_but_not_counted():
    courses = {"Y 100": c(), "Z 100": c(gen_ed=["NSc"], overlaps=["Y 100"])}
    p = plan(cat(courses, [all_of("Z 100")], gen_ed=gen_ed([("NSc", 5)], total=30)),
             completed=["Y 100"], max_credits=20)
    assert planned(p) == ["Z 100"]
    assert p.overlaps == (("Z 100", "Y 100"),)
    # Degree total without Z: 5 completed + 5 NSc + 4 electives of 5 = 30.
    assert slots(p) == ["NSc"] + ["ELECTIVE"] * 4
    assert p.total_credits == 30  # Z's 5 credits are still scheduled, so they are in the plan's sum


def test_ac15_completed_course_is_counted_before_a_bigger_planned_one():
    courses = {"S 100": c(credits=4), "T 100": c(overlaps=["S 100"])}
    p = plan(cat(courses, [all_of("T 100")], gen_ed=gen_ed([("DIV", 0)], total=14)),
             completed=["S 100"], max_credits=20)
    assert p.overlaps == (("T 100", "S 100"),)
    assert slots(p) == ["ELECTIVE"] * 2  # 14 - 4


def test_ac15_starting_point_course_is_planned_despite_an_overlap():
    courses = {"P 101": c(), "P 102": c(recommended=[["P 101"]]), "W 100": c(overlaps=["P 102"])}
    point = {"id": "prog", "question": "Where?", "default": "P 101",
             "options": [{"course": "P 101", "label": "a", "done_by": []},
                         {"course": "P 102", "label": "b", "done_by": []}]}
    p = plan(cat(courses, [all_of("P 101")], starting_points=[point]), completed=["W 100"])
    assert planned(p) == ["P 101", "P 102"]
    assert p.overlaps == (("P 102", "W 100"),)


# ---------------------------------------------------------------- AC-16

def test_ac16_last_resort_pick_counts_toward_its_requirement():
    p = plan(cat(abc(), [n_of(2, "A 100", "B 100")]))
    assert planned(p) == ["A 100", "B 100"]
    assert p.overlaps == (("B 100", "A 100"),)


def test_ac16_last_resort_credits_requirement():
    p = plan(cat(abc(), [credits_of(10, "A 100", "B 100")]))
    assert planned(p) == ["A 100", "B 100"]


@pytest.mark.parametrize("n,expected", [(1, ["A 100"]), (2, ["A 100", "B 100"])])
def test_ac16_everything_overlaps_a_completed_course(n, expected):
    courses = {"A 100": c(), "B 100": c(), "X 100": c(overlaps=["A 100", "B 100"])}
    p = plan(cat(courses, [n_of(n, "A 100", "B 100")]), completed=["X 100"])
    assert planned(p) == expected
    assert p.overlaps == tuple((x, "X 100") for x in expected)


def test_ac16_three_courses_that_all_overlap():
    courses = {"A 100": c(overlaps=["B 100", "C 100"]), "B 100": c(overlaps=["C 100"]),
               "C 100": c()}
    p = plan(cat(courses, [n_of(3, "A 100", "B 100", "C 100")]))
    assert planned(p) == ["A 100", "B 100", "C 100"]
    assert p.overlaps == (("B 100", "A 100"), ("C 100", "A 100"))


@pytest.mark.parametrize("requirement", [
    n_of(2, "A 100", "B 100"), credits_of(10, "A 100", "B 100"),
], ids=["n_of", "credits"])
def test_ac16_no_course_left_means_the_requirement_is_met(requirement):
    p = plan(cat(abc(), [requirement]), completed=["A 100", "B 100"])
    assert p.quarters == ()
    assert p.total_credits == 0
    assert p.overlaps == (("B 100", "A 100"),)


# ---------------------------------------------------------------- AC-19

def test_ac19_same_input_same_plan_and_no_mutation():
    content = math_data([n_of(2, "MATH 126", "MATH 136", "STAT 100")])
    before = copy.deepcopy(content)
    catalog = parse_catalog(content)
    done = ["MATH 136", "MATH 126"]
    first = make_plan(catalog, "AU2026", "AU2028", completed=done)
    assert make_plan(catalog, "AU2026", "AU2028", completed=done) == first
    assert make_plan(parse_catalog(content), "AU2026", "AU2028", completed=done[::-1]) == first
    assert done == ["MATH 136", "MATH 126"] and content == before
    assert isinstance(first.overlaps, tuple)
