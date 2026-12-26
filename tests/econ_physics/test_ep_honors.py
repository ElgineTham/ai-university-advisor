"""AC-35 to AC-41 of specs/econ-physics.md, section 5b: `counts_as`, `min_credits` and `honors_note`.
Made-up catalogs first, then the real ones."""
import copy
import json

import pytest

from advisor.planner import CatalogError, InfeasiblePlanError, make_plan, parse_catalog
from advisor.tools import Toolbox

from ep_helpers import (ADMISSION_PATHS, PATHS_BY_MAJOR, all_courses, build, catalog, degree_file,
                        planned_ids, quarter_of, recount, span, tkey, used_ids)
from test_ep_fields import course, made_up, plan
from test_oc_unchanged import real

REGULAR = [*span("MATH", 124, 125, 126), *span("PHYS", 121, 122, 123)]
HONORS = [*span("MATH", 134, 135, 136), *span("PHYS", 141, 142, 143)]
SENIOR = span("PHYS", 494, 495, 496)


def rule(*courses, kind="all_of", **extra):
    return {"type": kind, "name": " ".join(courses), "courses": list(courses), **extra}


def honors_courses(**more):
    """H 101 counts as M 101; N 201 needs M 101."""
    return {"M 101": course(), "H 101": course(counts_as="M 101"),
            "N 201": course(prereqs=[["M 101"]]), **more}


# ---------------------------------------------------------------- AC-35 and AC-36, made up

def test_ac35_a_completed_honors_course_meets_the_prerequisite_and_the_all_of():
    data = made_up(honors_courses(), [rule("M 101", "N 201")])
    result = plan(data, completed=["H 101"])
    assert planned_ids(result) == ["N 201"]
    assert quarter_of(result, "N 201") == "AU2026"


def test_ac35_an_honors_course_planned_earlier_meets_the_prerequisite():
    """Section 5b: only "for a student who has completed at least one honors course". With nothing
    completed, the planned H 101 doesn't stand in, so M 101 is planned too."""
    result = plan(made_up(honors_courses(), [rule("H 101", "N 201")]))
    assert sorted(planned_ids(result)) == ["H 101", "M 101", "N 201"]
    assert tkey(quarter_of(result, "M 101")) < tkey(quarter_of(result, "N 201"))


def test_ac35_a_planned_honors_course_counts_after_a_completed_one_of_another_pair():
    courses = honors_courses(**{"F 101": course(), "G 101": course(counts_as="F 101")})
    result = plan(made_up(courses, [rule("H 101", "N 201")]), completed=["G 101"])
    assert sorted(planned_ids(result)) == ["H 101", "N 201"]
    assert tkey(quarter_of(result, "H 101")) < tkey(quarter_of(result, "N 201"))


def test_ac35_the_honors_courses_credits_count_once():
    data = made_up(honors_courses(), [rule("M 101", "N 201")],
                   gen_ed={"slot_credits": 1, "total_credits": 20,
                           "categories": [{"code": "W", "name": "W", "credits": 0}]})
    result = plan(data, completed=["H 101"])
    assert planned_ids(result) == ["N 201"]
    # 20 in all: H 101 (5), N 201 (5) and ten slots of 1 credit
    assert sum(len(q.slots) for q in result.quarters) == 10


def test_ac36_it_works_in_one_direction_only():
    data = made_up(honors_courses(**{"K 201": course(prereqs=[["H 101"]])}),
                   [rule("H 101", "K 201")])
    result = plan(data, completed=["M 101"])
    assert sorted(planned_ids(result)) == ["H 101", "K 201"]


def test_ac36_the_regular_course_does_not_stand_in_for_a_planned_honors_course():
    """One direction also for a student who has a completed honors course (G 101)."""
    courses = honors_courses(**{"F 101": course(), "G 101": course(counts_as="F 101"),
                                "K 201": course(prereqs=[["H 101"]])})
    result = plan(made_up(courses, [rule("K 201")]), completed=["M 101", "G 101"])
    assert sorted(planned_ids(result)) == ["H 101", "K 201"]
    assert tkey(quarter_of(result, "H 101")) < tkey(quarter_of(result, "K 201"))


def test_ac36_it_is_not_passed_on():
    courses = {"A 101": course(counts_as="B 101"), "B 101": course(counts_as="C 101"),
               "C 101": course(), "N 201": course(prereqs=[["C 101"]])}
    result = plan(made_up(courses, [rule("B 101", "N 201")]), completed=["A 101"])
    assert planned_ids(result) == ["C 101", "N 201"]


@pytest.mark.parametrize("requirement", [
    rule("H 101", "M 101", kind="n_of", n=1), rule("M 101", "N 201")], ids=["n_of", "all_of"])
def test_ac39_the_planner_never_picks_an_honors_course_because_of_the_field(requirement):
    with_field = made_up(honors_courses(), [requirement])
    without = copy.deepcopy(with_field)
    del without["courses"]["H 101"]["counts_as"]
    assert plan(with_field).to_dict() == plan(without).to_dict()


# ---------------------------------------------------------------- AC-41

COUNTS_AS = "MATH 134 counts as MATH 124 wherever MATH 124 is needed as a prerequisite."
NOTES = [
    ("get_course", "MATH 134", COUNTS_AS),
    ("get_unlocks", "MATH 134", COUNTS_AS),
    ("get_course", "PHYS 227",
     "PHYS 141 also meets the PHYS 121 prerequisite. PHYS 142 also meets the PHYS 122 "
     "prerequisite. PHYS 143 also meets the PHYS 123 prerequisite. MATH 136 also meets the "
     "MATH 126 prerequisite."),
    ("get_course", "MATH 125", "MATH 134 also meets the MATH 124 prerequisite."),
    ("get_course", "PHYS 122", "MATH 135 also meets the MATH 125 prerequisite."),
]


def physics_tool(tool, course_id):
    res = Toolbox(catalog_path=PATHS_BY_MAJOR["physics"]).run(tool, {"course_id": course_id})
    assert res.ok is True, res.content
    return res.content


@pytest.mark.parametrize("tool,course_id,note", NOTES, ids=[f"{t}-{c}" for t, c, _ in NOTES])
def test_ac41_honors_note(tool, course_id, note):
    assert physics_tool(tool, course_id)["honors_note"] == note


@pytest.mark.parametrize("tool,course_id", [
    ("get_course", "STAT 311"), ("get_course", "PHYS 121"), ("get_unlocks", "MATH 124")])
def test_ac41_no_honors_note_where_it_does_not_apply(tool, course_id):
    assert "honors_note" not in physics_tool(tool, course_id)


# ---------------------------------------------------------------- AC-37 and AC-38, made up

def senior(min_credits, completed_sizes):
    """S 400 waits for `min_credits`; F 101 is something to take meanwhile."""
    courses = {"S 400": course(**({} if min_credits is None else {"min_credits": min_credits})),
               "F 101": course()}
    courses.update({f"D {101 + i}": course(n) for i, n in enumerate(completed_sizes)})
    return made_up(courses, [rule("F 101", "S 400")]), [c for c in courses if c[0] == "D"]


@pytest.mark.parametrize("last,term", [(4, "WI2027"), (5, "AU2026"), (6, "AU2026")],
                         ids=["134", "135", "136"])
def test_ac37_boundary_completed_credits_count(last, term):
    data, completed = senior(135, [10] * 13 + [last])
    result = plan(data, completed=completed, max_credits=10)
    assert quarter_of(result, "F 101") == "AU2026"
    assert quarter_of(result, "S 400") == term


@pytest.mark.parametrize("minimum", [500, 10**6])
def test_ac38_a_minimum_that_cannot_be_reached_is_as_if_it_were_not_there(minimum):
    data, completed = senior(minimum, [5])
    bare, _ = senior(None, [5])
    assert plan(data, completed=completed).to_dict() == plan(bare, completed=completed).to_dict()


# ---------------------------------------------------------------- AC-40

@pytest.mark.parametrize("field,value", [
    ("counts_as", 5), ("counts_as", ["M 101"]), ("counts_as", True), ("counts_as", "H 101"),
    ("min_credits", True), ("min_credits", -1), ("min_credits", 1.5), ("min_credits", "135"),
])
def test_ac40_a_bad_value_is_a_catalog_error(field, value):
    courses = honors_courses()
    courses["H 101"][field] = value
    with pytest.raises(CatalogError):
        parse_catalog(made_up(courses))


def test_ac40_zero_is_a_good_minimum():
    assert quarter_of(plan(made_up({"M 101": course(min_credits=0)})), "M 101") == "AU2026"


# ---------------------------------------------------------------- the real catalogs

def test_ac35_the_courses_have_exactly_the_fields_of_the_table():
    courses = all_courses()
    # specs/math-chem-bio.md, section 5: CHEM 143 and 145 count as CHEM 142
    assert {c: v["counts_as"] for c, v in courses.items() if "counts_as" in v} == {
        **dict(zip(HONORS, REGULAR)), "CHEM 143": "CHEM 142", "CHEM 145": "CHEM 142"}
    assert {c: v["min_credits"] for c, v in courses.items() if "min_credits" in v} == {
        c: 135 for c in SENIOR}


@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
def test_ac35_physics_honors_student_gets_no_regular_course(path):
    result = build("physics", path, completed=HONORS)
    assert not set(planned_ids(result)) & set(REGULAR)
    assert recount("physics", result, path, completed=HONORS) == []


def test_ac35_cs_honors_calculus_meets_the_three_required_courses():
    done = span("MATH", 134, 135, 136)
    result = build("cs", completed=done)
    assert not set(planned_ids(result)) & set(span("MATH", 124, 125, 126))
    assert recount("cs", result, completed=done) == []


def test_ac36_only_math_134_completed():
    result = build("physics", "admitted", completed=["MATH 134"])
    ids = planned_ids(result)
    assert "MATH 124" not in ids and "MATH 125" in ids
    assert recount("physics", result, "admitted", completed=["MATH 134"]) == []


def test_ac36_phys_121_completed_does_not_stand_in_for_the_honors_course():
    assert "counts_as" not in all_courses()["PHYS 121"]
    ids = planned_ids(build("physics", "admitted", completed=["PHYS 121"]))
    assert len({"PHYS 122", "PHYS 142"} & set(ids)) == 1


@pytest.mark.parametrize("max_credits", [15, 18])
@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
def test_ac37_senior_seminars_come_after_135_credits(path, max_credits):
    """At 15 credits there is no plan by SP2030 (12 quarters x 15 = 180 leaves no room), with
    or without the field, so that case runs to SP2031."""
    end = "SP2030" if max_credits == 18 else "SP2031"
    result = make_plan(catalog("physics"), "AU2026", end, max_credits=max_credits,
                       admission=path, starting_points={"math": "MATH 124"})
    courses = all_courses()
    slot = degree_file("physics")["gen_ed"]["slot_credits"]
    before, seen = 0, []
    for quarter in result.quarters:
        for cid in quarter.courses:
            if cid in SENIOR:
                seen.append(cid)
                assert before >= 135, (cid, quarter.term, before)
        before += sum(courses[c]["credits"] for c in quarter.courses) + slot * len(quarter.slots)
    assert sorted(seen) == SENIOR


@pytest.mark.parametrize("major", ["cs", "hcde"])
def test_ac39_without_honors_courses_cs_and_hcde_plans_are_as_before(major):
    content = json.loads(real(major))
    bare = copy.deepcopy(content)
    for c in bare["courses"].values():
        c.pop("counts_as", None)
        c.pop("min_credits", None)
    some = sorted(c for c in used_ids(major) if "counts_as" not in all_courses()[c])[:12:3]

    def outcome(content, completed, max_credits):
        try:
            return make_plan(parse_catalog(content), "AU2026", "SP2030", completed=completed,
                             max_credits=max_credits).to_dict()
        except InfeasiblePlanError as e:
            return "no plan", e.unscheduled, e.unscheduled_slots

    for completed in ([], ["MATH 124"], some):
        for max_credits in (15, 18):
            assert outcome(content, completed, max_credits) == outcome(
                bare, completed, max_credits), (completed, max_credits)
