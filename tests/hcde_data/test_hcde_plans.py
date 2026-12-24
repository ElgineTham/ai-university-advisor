"""AC-3, AC-4, AC-9 and AC-10: plans for the real HCDE data, recounted from the raw files."""
from functools import lru_cache

import pytest

from advisor.planner import InfeasiblePlanError, load_catalog, make_plan
pytest.register_assert_rewrite("hcde_helpers")  # readable failures from the recount
from hcde_helpers import (CALCULUS, END, HCDE_PATH, HONORS, PATHS, START, all_courses,
                          all_requirements, assert_one_use_check_catches_short_plans, check_plan,
                          hcde, one_use_problem, paths_by_id, requirement_rows, term_key,
                          terms_of)

STUDENTS = {
    "new": [],
    "honors_calculus": HONORS,
    "first_year_science": ["CHEM 142", "PHYS 121"],
    "took_hcde_302": ["HCDE 302"],
}


@lru_cache(maxsize=None)
def catalog():
    assert HCDE_PATH.is_file(), "the HCDE degree file does not exist"
    return load_catalog(HCDE_PATH)


def build(path_id, completed=(), max_credits=18, include_summer=False):
    return make_plan(catalog(), START, END, completed=list(completed), max_credits=max_credits,
                     include_summer=include_summer, admission=path_id)


# ---------------------------------------------------------------- AC-3, AC-4, AC-9

@pytest.mark.parametrize("path_id", PATHS)
@pytest.mark.parametrize("student", sorted(STUDENTS))
def test_ac3_ac4_ac9_plan_meets_every_rule(student, path_id):
    done = STUDENTS[student]
    check_plan(build(path_id, done), hcde(), all_courses(), path_id, completed=done)


@pytest.mark.parametrize("path_id", PATHS)
@pytest.mark.parametrize("student", sorted(STUDENTS))
def test_ac3_a_course_counts_for_only_one_major_requirement(student, path_id):
    assert_one_use_check_catches_short_plans()
    done = STUDENTS[student]
    planned = set(terms_of(build(path_id, done)))
    shared = one_use_problem(hcde(), all_courses(), planned | set(done))
    assert shared is None, ("courses on two lists", shared, "planned", sorted(planned))


@pytest.mark.parametrize("path_id", PATHS)
def test_ac3_only_suggested_courses_for_requirements_with_a_list(path_id):
    planned = set(terms_of(build(path_id)))
    data = hcde()
    rules = data["degree"]["requirements"] + paths_by_id(data)[path_id].get("requirements", [])
    listed = [r for r in rules if "suggested" in r]
    assert listed
    # AC-3: suggested for the row itself or for another row of the same requirement. An admission
    # path's rules are not parts of one requirement, so each stands alone.
    groups = list(requirement_rows(data).values())
    bad = []
    for rule in listed:
        (same,) = [g for g in groups if rule in g] or [[rule]]
        allowed = {c for r in same for c in r.get("suggested", [])}
        extra = planned & set(rule["courses"]) - allowed
        if extra:
            bad.append((rule["name"], sorted(extra)))
    assert not bad, bad


@pytest.mark.parametrize("path_id", PATHS)
def test_ac3_new_student_takes_stat_220(path_id):
    when = terms_of(build(path_id))
    assert "STAT 220" in when


@pytest.mark.parametrize("path_id", PATHS)
def test_ac3_same_input_same_plan(path_id):
    assert build(path_id).to_dict() == build(path_id).to_dict()


@pytest.mark.parametrize("path_id, earliest", [("admitted", "AU2026"), ("engineering", "AU2027"),
                                               ("other", "AU2027")])
def test_ac4_hcde_302_is_not_before_the_path_allows(path_id, earliest):
    when = terms_of(build(path_id))
    assert term_key(when["HCDE 302"]) >= term_key(earliest), when["HCDE 302"]


def test_ac4_default_path_is_other_and_says_so():
    plan = make_plan(catalog(), START, END, max_credits=18)
    assert plan.admission["path"] == "other"
    assert plan.admission["assumed"] is True
    assert plan.to_dict()["quarters"] == build("other").to_dict()["quarters"]


@pytest.mark.parametrize("path_id", PATHS)
def test_ac9_honors_calculus_student_is_not_given_regular_calculus(path_id):
    planned = set(terms_of(build(path_id, HONORS)))
    assert not planned & {regular for regular, _ in CALCULUS}
    assert not planned & set(HONORS)


@pytest.mark.parametrize("path_id", ["engineering", "other"])
def test_ac9_no_waiting_after_hcde_302(path_id):
    plan = build(path_id, ["HCDE 302"])
    assert plan.admission == {"path": path_id, "assumed": False, "opens": None}
    assert "HCDE 302" not in terms_of(plan)


def test_ac3_every_suggested_and_path_course_is_known_to_the_planner():
    courses = all_courses()
    for rule in all_requirements(hcde()):
        assert set(rule["courses"]) <= set(courses), rule.get("name")
    catalog()


# ---------------------------------------------------------------- AC-10

@pytest.mark.parametrize("max_credits, summer", [(15, False), (18, True), (15, True)],
                         ids=["15", "18_summer", "15_summer"])
@pytest.mark.parametrize("path_id", PATHS)
@pytest.mark.parametrize("student", ["new", "honors_calculus"])
def test_ac10_plan_works_or_says_what_does_not_fit(student, path_id, max_credits, summer):
    done = STUDENTS[student]
    try:
        plan = build(path_id, done, max_credits, summer)
    except InfeasiblePlanError as error:
        left = list(error.unscheduled) + list(error.unscheduled_slots)
        assert left, "infeasible without saying what doesn't fit"
        assert set(error.unscheduled) <= set(all_courses())
        assert not set(error.unscheduled) & set(done)
        return
    check_plan(plan, hcde(), all_courses(), path_id, completed=done, max_credits=max_credits,
               include_summer=summer)
