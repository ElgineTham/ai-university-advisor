"""AC-26, and the CatalogError for a path that names a majors_only course (section 2, AC-12)."""
import pytest

from advisor.planner import CatalogError, InfeasiblePlanError, parse_catalog
from mr_helpers import (admission, all_of, c, cat, courses_by_term, credits_of, major,
                        major_data, n_of, plan, planned, und_path)


# ---------------------------------------------------------------- AC-26: path prerequisites

def path_courses():
    return {"MAJ 2": c(majors_only=["hcde"]), "GEN 2": c(),
            "PRE 1": c([["MAJ 2", "GEN 2"]]), "MAJ 301": c(majors_only=["hcde"])}


@pytest.mark.parametrize("path", ["und", "oth"])
@pytest.mark.parametrize("required", ["MAJ 301", "MAJ 2"])
def test_ac26_path_course_takes_the_prerequisite_open_to_applicants(required, path):
    """With "MAJ 2" the major course is planned too, and PRE 1 still must not wait for it."""
    catalog = major(path_courses(), [all_of(required)], adm=admission(und_path(all_of("PRE 1"))))
    p = plan(catalog, admission=path)
    assert courses_by_term(p) == [("AU2026", ["GEN 2"]), ("WI2027", ["PRE 1"]),
                                  ("AU2027", [required])]


def test_ac26_the_same_for_a_prerequisite_of_a_path_course():
    courses = dict(path_courses(), **{"MID 1": c([["MAJ 2", "GEN 2"]]),
                                      "PRE 1": c([["MID 1"]])})
    p = plan(major(courses, [all_of("MAJ 2")], adm=admission(und_path(all_of("PRE 1")))))
    assert courses_by_term(p) == [("AU2026", ["GEN 2"]), ("WI2027", ["MID 1"]),
                                  ("SP2027", ["PRE 1"]), ("AU2027", ["MAJ 2"])]


# ---------------------------------------------------------------- AC-26: another major's course

def choice_courses(**more):
    """X 1 needs a course of another major (OUT 1); Y 1 needs P 1. X 1 is listed first."""
    courses = {"OUT 1": c(majors_only=["cs"]), "X 1": c([["OUT 1"]]),
               "P 1": c(), "Y 1": c([["P 1"]])}
    courses.update({k.replace("_", " "): v for k, v in more.items()})
    return courses


CHOICES = [
    n_of(1, "X 1", "Y 1"),
    credits_of(5, "X 1", "Y 1"),
    n_of(1, "X 1", "Y 1", suggested=["X 1"]),
    credits_of(5, "X 1", "Y 1", suggested=["X 1"]),
]
IDS = ["n_of", "credits", "n_of_suggested", "credits_suggested"]
CHOICES_PATH = [
    n_of(1, "PX 1", "PY 1"),
    credits_of(5, "PX 1", "PY 1"),
    n_of(1, "PX 1", "PY 1", suggested=["PX 1"]),
    credits_of(5, "PX 1", "PY 1", suggested=["PX 1"]),
]


@pytest.mark.parametrize("requirement", CHOICES, ids=IDS)
def test_ac26_a_course_needing_another_majors_course_is_not_chosen(requirement):
    p = plan(cat(choice_courses(), [requirement], id="hcde"))
    assert planned(p) == ["P 1", "Y 1"]
    assert p.suggested == ()


@pytest.mark.parametrize("requirement", CHOICES, ids=IDS)
def test_ac26_through_a_deeper_chain(requirement):
    courses = choice_courses(MID_1=c([["OUT 1"]]), MID_2=c([["MID 1"]]), X_1=c([["MID 2"]]))
    p = plan(cat(courses, [requirement], id="hcde"))
    assert planned(p) == ["P 1", "Y 1"]


def test_ac26_through_the_second_prerequisite_group():
    courses = choice_courses(E_1=c(), X_1=c([["E 1"], ["OUT 1"]]))
    p = plan(cat(courses, [n_of(1, "X 1", "Y 1")], id="hcde"))
    assert planned(p) == ["P 1", "Y 1"]


def test_ac26_a_course_with_another_way_in_is_chosen_as_usual():
    """X 1 can be taken without OUT 1, so it ties with Y 1 and is listed first."""
    courses = choice_courses(G_1=c(), X_1=c([["OUT 1", "G 1"]]))
    p = plan(cat(courses, [n_of(1, "X 1", "Y 1")], id="hcde"))
    assert planned(p) == ["G 1", "X 1"]


@pytest.mark.parametrize("requirement", [
    n_of(2, "X 1", "Y 1"), credits_of(10, "X 1", "Y 1"),
], ids=["n_of", "credits"])
def test_ac26_when_nothing_else_is_left_it_is_picked_and_cannot_be_planned(requirement):
    """Literal reading of "picked only if nothing else is left": X 1 is picked, and OUT 1 is
    never planned, so the plan is infeasible. The spec doesn't name the outcome."""
    with pytest.raises(InfeasiblePlanError) as e:
        plan(cat(choice_courses(), [requirement], id="hcde"))
    assert "X 1" in e.value.unscheduled


# ---------------------------------------------------------------- AC-26: after the path's courses

@pytest.mark.parametrize("path_course,expected", [
    (c(), [("AU2026", ["P 1"]), ("AU2027", ["MAJ 2"]), ("WI2028", ["D 1"])]),
    # P 1 has a group of its own, taken the applicant's way; D 1's group is not affected by it.
    (c([["MAJ 9", "GEN 9"]]),
     [("AU2026", ["GEN 9"]), ("WI2027", ["P 1"]), ("AU2027", ["MAJ 2"]), ("WI2028", ["D 1"])]),
], ids=["plain_path_course", "path_course_with_a_group"])
def test_ac26_a_degree_course_uses_the_normal_order_after_the_path(path_course, expected):
    courses = {"P 1": path_course, "MAJ 9": c(majors_only=["hcde"]), "GEN 9": c(),
               "MAJ 2": c(majors_only=["hcde"]), "GEN 2": c(),
               "D 1": c([["MAJ 2", "GEN 2"]])}
    p = plan(major(courses, [all_of("D 1")], adm=admission(und_path(all_of("P 1")))))
    assert courses_by_term(p) == expected


# ---------------------------------------------------------------- AC-26: courses out of reach

def test_ac26_a_prerequisite_group_avoids_a_course_that_cannot_be_taken():
    courses = {"CSX 200": c(majors_only=["cs"]), "X 1": c([["CSX 200"]]), "Y 1": c(),
               "Z 1": c([["X 1", "Y 1"]])}
    p = plan(cat(courses, [all_of("Z 1")], id="hcde"))
    assert courses_by_term(p) == [("AU2026", ["Y 1"]), ("WI2027", ["Z 1"])]


def test_ac26_a_completed_course_opens_the_way():
    """X 1 only needs BR 1, which is done, so nothing of another major is needed any more."""
    courses = {"CSX 200": c(majors_only=["cs"]), "BR 1": c([["CSX 200"]]), "X 1": c([["BR 1"]]),
               "P 1": c(), "Y 1": c([["P 1"]])}
    p = plan(cat(courses, [n_of(1, "X 1", "Y 1")], id="hcde"), completed=["BR 1"])
    assert courses_by_term(p) == [("AU2026", ["X 1"])]


@pytest.mark.parametrize("path", ["und", "oth"])
@pytest.mark.parametrize("requirement", CHOICES_PATH, ids=IDS)
def test_ac26_a_path_avoids_a_course_reachable_only_through_majors_only(requirement, path):
    """Not word for word in the spec: taking PX 1 would need MAJ 2, a course of the major being
    applied to, before admission, which could then never happen."""
    courses = {"MAJ 2": c(majors_only=["hcde"]), "GEN 5": c([["MAJ 2"]]), "PX 1": c([["GEN 5"]]),
               "Q 1": c(), "PY 1": c([["Q 1"]]), "M 1": c(majors_only=["hcde"])}
    catalog = major(courses, [all_of("M 1")], adm=admission(und_path(requirement)))
    p = plan(catalog, admission=path)
    assert courses_by_term(p) == [("AU2026", ["Q 1"]), ("WI2027", ["PY 1"]),
                                  ("AU2027", ["M 1"])]
    assert p.admission == {"path": path, "assumed": False, "opens": "AU2027"}


# ---------------------------------------------------------------- AC-12: majors_only in a path

@pytest.mark.parametrize("requirement", [
    all_of("MAJ 301"),
    n_of(1, "PRE 101", "MAJ 301"),
    credits_of(5, "PRE 101", "MAJ 301"),
    n_of(1, "PRE 101", "MAJ 301", suggested=["PRE 101"]),
], ids=["all_of", "n_of", "credits", "with_suggested"])
def test_ac12_a_path_naming_an_own_majors_only_course_is_a_catalog_error(requirement):
    content = major_data(adm=admission(und_path(requirement)))
    with pytest.raises(CatalogError) as e:
        parse_catalog(content)
    assert "MAJ 301" in str(e.value)
