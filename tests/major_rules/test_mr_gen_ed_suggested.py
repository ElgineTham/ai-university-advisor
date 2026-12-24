"""Section 3 (gen-ed rules per major: AC-7, AC-8) and section 4 (suggested courses: AC-9).

Completed courses are used where only the counting matters. total_credits=1 gives no electives,
so the slots show exactly what each category still needs."""
from collections import Counter

import pytest

from mr_helpers import (admission, all_of, c, cat, credits_of, gen_ed, major, n_of, plan, planned,
                        slots, und_path)


def counted(courses, requirements, categories, completed, **ge):
    p = plan(cat(courses, requirements, gen_ed=gen_ed(categories, **ge)), completed=completed,
             max_credits=20)
    return dict(Counter(slots(p)))


# ---------------------------------------------------------------- AC-7

CATEGORIES = [("W", 10), ("DIV", 10), ("A&H", 10), ("SSc", 10)]
COURSES = {
    "REQ 101": c(gen_ed=["W"]),
    "REQ 102": c(gen_ed=["A&H"]),
    "REQ 103": c(gen_ed=["SSc", "DIV"]),
    "OUT 101": c(gen_ed=["A&H"]),
}
REQS = [all_of("REQ 101", "REQ 102", "REQ 103")]
DONE = list(COURSES)


def test_ac7_the_four_cases_together():
    got = counted(COURSES, REQS, CATEGORIES, DONE, can_count_twice=["W", "DIV"])
    assert got == {"W": 1, "DIV": 1, "A&H": 1, "SSc": 2}


def test_ac7_planned_courses_follow_the_same_rule():
    p = plan(cat(COURSES, REQS, gen_ed=gen_ed(CATEGORIES, can_count_twice=["W", "DIV"])),
             completed=["OUT 101"], max_credits=20)
    assert planned(p) == ["REQ 101", "REQ 102", "REQ 103"]
    assert dict(Counter(slots(p))) == {"W": 1, "DIV": 1, "A&H": 1, "SSc": 2}


@pytest.mark.parametrize("required,expected", [
    ("R 101", {"A&H": 1}),
    ("R 102", {}),
], ids=["required", "not_required"])
def test_ac7_every_listed_category_counts_and_one_other_only_outside(required, expected):
    courses = {"R 101": c(gen_ed=["W", "DIV", "A&H"]), "R 102": c()}
    got = counted(courses, [all_of(required)], [("W", 5), ("DIV", 5), ("A&H", 5)],
                  ["R 101", "R 102"], can_count_twice=["W", "DIV"])
    assert got == expected


def test_ac7_outside_course_counts_toward_only_one_other_category():
    courses = {"R 101": c(), "O 101": c(gen_ed=["A&H", "SSc"])}
    got = counted(courses, [all_of("R 101")], [("A&H", 5), ("SSc", 10)], ["R 101", "O 101"],
                  can_count_twice=[])
    assert got == {"A&H": 1, "SSc": 1}  # SSc has the larger need


@pytest.mark.parametrize("requirement", [
    n_of(1, "R 101", "R 102"), credits_of(5, "R 101", "R 102"),
], ids=["n_of", "credits"])
def test_ac7_a_course_listed_in_a_requirement_counts_toward_no_other_category(requirement):
    """Literal reading: "in" a requirement means listed there, even if it isn't needed."""
    courses = {"R 101": c(), "R 102": c(gen_ed=["A&H"])}
    got = counted(courses, [requirement], [("A&H", 5)], ["R 101", "R 102"], can_count_twice=[])
    assert got == {"A&H": 1}


def test_ac7_empty_list_still_switches_the_rule_on():
    got = counted(COURSES, REQS, CATEGORIES, DONE, can_count_twice=[])
    assert got == {"W": 2, "DIV": 2, "A&H": 1, "SSc": 2}


def test_ac7_without_can_count_twice_gen_ed_works_as_before():
    got = counted(COURSES, REQS, CATEGORIES, DONE)
    # In id order: OUT to A&H, REQ 101 to W, REQ 102 to A&H, REQ 103 to SSc or DIV (both need 10,
    # DIV is listed first).
    assert got == {"W": 1, "DIV": 1, "SSc": 2}


def test_ac7_counting_twice_does_not_add_to_the_degree_total():
    courses = {"R 101": c(gen_ed=["W", "DIV"])}
    got = counted(courses, [all_of("R 101")], [("W", 5), ("DIV", 5)], ["R 101"],
                  can_count_twice=["W", "DIV"], total=10)
    assert got == {"ELECTIVE": 1}


# ---------------------------------------------------------------- AC-8

def accept_categories(need=15):
    return [{"code": "AHSS", "name": "Arts or Social", "credits": need, "accepts": ["A&H", "SSc"]},
            ("W", 5), ("A&H", 0), ("SSc", 0), ("NSc", 0)]


def test_ac8_accepted_labels_count_and_no_others():
    courses = {"A 101": c(gen_ed=["A&H"]), "S 101": c(gen_ed=["SSc"]), "N 101": c(gen_ed=["NSc"]),
               "H 101": c(gen_ed=["AHSS"])}  # its own code is not in `accepts`
    got = counted(courses, [all_of("N 101")], accept_categories(), list(courses))
    assert got == {"AHSS": 1, "W": 1}


def test_ac8_accepts_with_can_count_twice():
    courses = {"R 101": c(), "O 101": c(gen_ed=["W", "SSc"])}
    got = counted(courses, [all_of("R 101")], accept_categories(5), ["R 101", "O 101"],
                  can_count_twice=["W"])
    assert got == {}


def test_ac8_zero_credit_categories_need_nothing():
    got = counted({"R 101": c()}, [all_of("R 101")], [("A&H", 0), ("SSc", 0)], [])
    assert got == {}


# ---------------------------------------------------------------- AC-9

IDS = ("A 101", "B 101", "C 101", "D 101")


def four(**extra):
    courses = {cid: c() for cid in IDS}
    courses["P 101"] = c()
    courses.update({k.replace("_", " "): v for k, v in extra.items()})
    return courses


def sugg(requirement, *ids):
    return dict(requirement, suggested=list(ids))


@pytest.mark.parametrize("requirement", [
    sugg(n_of(2, *IDS), "D 101", "C 101"), sugg(credits_of(10, *IDS), "D 101", "C 101"),
], ids=["n_of", "credits"])
def test_ac9_suggested_first_and_in_order(requirement):
    p = plan(cat(four(), [requirement]))
    assert planned(p) == ["C 101", "D 101"]
    assert p.suggested == ("D 101", "C 101")


def test_ac9_then_the_others_as_before():
    courses = four(B_101=c([["P 101"]]))
    p = plan(cat(courses, [sugg(n_of(3, "B 101", "C 101", "A 101", "D 101"), "D 101")]))
    assert planned(p) == ["A 101", "C 101", "D 101"]  # B costs 2
    assert p.suggested == ("D 101",)


def test_ac9_suggested_beats_a_cheaper_course_and_prereqs_are_not_suggested():
    courses = four(D_101=c([["P 101"]]))
    p = plan(cat(courses, [sugg(n_of(1, *IDS), "D 101")]))
    assert planned(p) == ["D 101", "P 101"]
    assert p.suggested == ("D 101",)


@pytest.mark.parametrize("done,expected", [
    (["A 101"], ("D 101",)), (["A 101", "B 101"], ()), (["D 101"], ("C 101",)),
])
def test_ac9_completed_courses_count_first(done, expected):
    p = plan(cat(four(), [sugg(n_of(2, *IDS), "D 101", "C 101")]), completed=done)
    assert planned(p) == sorted(expected)
    assert p.suggested == expected


def test_ac9_overlapping_courses_stay_last():
    courses = four(P_101=c(overlaps=["D 101"]))
    p = plan(cat(courses, [sugg(n_of(2, *IDS), "D 101", "C 101")]), completed=["P 101"])
    assert planned(p) == ["A 101", "C 101"]
    assert p.suggested == ("C 101",)


def test_ac9_an_overlapping_suggested_course_is_taken_when_nothing_else_is_left():
    courses = four(P_101=c(overlaps=["D 101"]))
    p = plan(cat(courses, [sugg(n_of(2, "A 101", "D 101"), "D 101")]), completed=["P 101"])
    assert planned(p) == ["A 101", "D 101"]
    assert p.suggested == ("D 101",)


def test_ac9_a_course_already_planned_by_name_is_not_suggested():
    p = plan(cat(four(), [all_of("D 101"), sugg(n_of(2, "A 101", "B 101", "D 101"), "D 101")]))
    assert planned(p) == ["A 101", "D 101"]
    assert p.suggested == ()


def test_ac9_order_across_requirements():
    p = plan(cat(four(), [sugg(n_of(1, "A 101", "D 101"), "D 101"),
                          sugg(n_of(1, "B 101", "C 101"), "C 101")]))
    assert p.suggested == ("D 101", "C 101")


def test_ac9_suggested_in_an_admission_path():
    courses = {"PRE 101": c(), "PRE 102": c(), "MAJ 101": c(majors_only=["hcde"])}
    und = und_path(sugg(n_of(1, "PRE 101", "PRE 102"), "PRE 102"))
    p = plan(major(courses, [all_of("MAJ 101")], adm=admission(und)))
    assert planned(p) == ["MAJ 101", "PRE 102"]
    assert p.suggested == ("PRE 102",)


def test_ac9_no_suggested_list_means_empty_tuple():
    assert plan(cat(four(), [n_of(1, *IDS)])).suggested == ()
