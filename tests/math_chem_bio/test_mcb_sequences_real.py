"""AC-19 of specs/math-chem-bio.md (and the real-data side of AC-13 and AC-22): every option of
each real sequence, completed fully, half, and one course only, is continued as section 1 says.
The expected option comes from mcb_helpers.expected_option, written from the spec's five rules.

The sequences and their options are listed here from section 4, so a missing one fails. 20 credits a
quarter, so that nothing is infeasible for lack of room."""
from functools import lru_cache
from math import ceil

import pytest

from mcb_helpers import (all_courses, build, degree_file, expected_option, expanded, option,
                         planned, problems, removable, sequence)

OPTIONS = {
    ("math", "calculus"): ["regular", "honors"],
    ("chemistry", "math"): ["regular", "honors"],
    ("chemistry", "physics"): ["calculus", "algebra", "honors"],
    ("chemistry", "general"): ["regular", "accelerated", "honors"],
    ("chemistry", "organic"): ["regular", "honors"],
    ("biology", "chemistry"): ["full-regular", "full-accelerated", "full-honors",
                               "middle-regular", "middle-accelerated", "middle-honors", "short"],
    ("biology", "physics"): ["algebra", "calculus", "honors"],
    ("cs", "mathematics"): ["regular", "honors"],
}
CHOICE_OF = {o: o.split("-")[0] for o in OPTIONS[("biology", "chemistry")]}
CASES = [(m, s, o) for (m, s), options in OPTIONS.items() for o in options]
IDS = [f"{m}-{s}-{o}" for m, s, o in CASES]


def path_of(major):
    return None if major == "cs" else "admitted"


@lru_cache(maxsize=None)
def run(major, completed, choice=None, path=None):
    return build(major, path or path_of(major), completed=completed, choice=choice,
                 max_credits=20).to_dict()


def assert_continued(major, sid, completed, choice=None, path=None):
    """The plan is right, and it goes on with exactly the option the spec picks."""
    completed = tuple(completed)
    path = path or path_of(major)
    courses = all_courses()
    req = sequence(major, sid)
    want = expected_option(req, completed, courses, choice)
    choices = {sid: choice} if choice else None
    plan = run(major, completed, choice, path)
    ids = set(planned(plan))
    have = ids | set(completed)
    standing = {courses[c]["counts_as"] for c in completed if "counts_as" in courses[c]}
    where = f"completed={list(completed)} choice={choice}: expected option {want['id']}"
    unfilled = [s for s in want["slots"] if not set(s) & (have | standing)]
    assert not unfilled, (where, "slots left empty", unfilled, sorted(ids))
    assert problems(major, plan, completed=completed, path=path, choice=choices,
                    max_credits=20) == [], where
    # nothing only another option asks for
    elsewhere = {c for r in expanded(major, completed, choices)["degree"]["requirements"]
                 for c in r["courses"]} | {c for s in want["slots"] for c in s}
    needed = {c for p in ids for g in courses[p]["prereqs"] for c in g}
    others = {c for o in req["options"] for s in o["slots"] for c in s}
    stray = sorted(ids & (others - elsewhere - needed))
    assert not stray, (where, "courses of another option are planned", stray)
    assert removable(major, plan, completed=completed, path=path, choice=choices,
                     max_credits=20) == [], where
    return want["id"], ids


def only_courses(opt):
    """The courses of one-course slots. (A course of a slot with several may still be planned for
    another requirement, such as MATH 207 as a Chemistry science elective; assert_continued checks
    that nothing planned is unnecessary.)"""
    return {slot[0] for slot in opt["slots"] if len(slot) == 1}


def firsts(opt):
    return [slot[0] for slot in opt["slots"]]


@pytest.mark.parametrize("major,sid,oid", CASES, ids=IDS)
def test_ac19_completed_fully_nothing_of_the_sequence_is_planned(major, sid, oid):
    opt = option(sequence(major, sid), oid)
    done = firsts(opt)
    choice = CHOICE_OF.get(oid) if sid == "chemistry" and major == "biology" else None
    for given in {None, choice}:
        got, ids = assert_continued(major, sid, done, choice=given)
        assert got == oid, f"{oid} is complete, but {got} was picked"
        assert not ids & only_courses(opt)


@pytest.mark.parametrize("major,sid,oid", CASES, ids=IDS)
def test_ac19_completed_with_the_last_course_of_each_slot(major, sid, oid):
    """The alternatives of a slot with several courses fill it just as well."""
    opt = option(sequence(major, sid), oid)
    done = [slot[-1] for slot in opt["slots"]]
    got, ids = assert_continued(major, sid, done)
    assert not ids & set(done)
    if got == oid:
        assert not ids & only_courses(opt)


@pytest.mark.parametrize("major,sid,oid", CASES, ids=IDS)
def test_ac19_completed_half(major, sid, oid):
    opt = option(sequence(major, sid), oid)
    done = firsts(opt)[:ceil(len(opt["slots"]) / 2)]
    assert_continued(major, sid, done)
    if major == "biology" and sid == "chemistry":
        got, _ = assert_continued(major, sid, done, choice=CHOICE_OF[oid])
        assert option(sequence(major, sid), got)["choice"] == CHOICE_OF[oid]


@pytest.mark.parametrize("major,sid,oid", CASES, ids=IDS)
def test_ac19_one_course_only(major, sid, oid):
    """Each course of the option on its own, the alternatives of a slot too."""
    opt = option(sequence(major, sid), oid)
    failures = []
    for cid in sorted({c for s in opt["slots"] for c in s}):
        try:
            assert_continued(major, sid, [cid])
        except AssertionError as e:
            failures.append(f"{cid}: {str(e)[:600]}")
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize("major,sid", [k for k in OPTIONS], ids=[f"{m}-{s}" for m, s in OPTIONS])
def test_ac19_courses_of_two_options_are_not_combined(major, sid):
    """The first course of the first option and the last of each other one."""
    req = sequence(major, sid)
    first = req["options"][0]
    failures = []
    for other in req["options"][1:]:
        done = sorted({first["slots"][0][0], other["slots"][-1][0]})
        try:
            assert_continued(major, sid, done)
        except AssertionError as e:
            failures.append(f"{done}: {str(e)[:600]}")
    assert not failures, "\n".join(failures)


# ---------------------------------------------------------------- literal cases

@pytest.mark.parametrize("path", [None, "other"])
def test_ac13_full_with_chem_143_gives_153_then_the_organic_series(path):
    got, ids = assert_continued("biology", "chemistry", ["CHEM 143"], choice="full",
                                path=path or "admitted")
    assert got == "full-accelerated"
    assert {"CHEM 153", "CHEM 237", "CHEM 238", "CHEM 239"} <= ids
    assert not ids & {"CHEM 142", "CHEM 152", "CHEM 162", "CHEM 145"}


@pytest.mark.parametrize("done,choice,option_id", [
    # rule 2: these are in the first choice too, so the shorter sets stay closed
    (["CHEM 143"], None, "full-accelerated"),
    (["CHEM 145"], None, "full-honors"),
    (["CHEM 143", "CHEM 153"], None, "full-accelerated"),
    (["CHEM 143"], "full", "full-accelerated"),
    # 143 counts as 142 now, so after it the regular set (152 left) is shorter than 153 (step 5)
    (["CHEM 143"], "middle", "middle-regular"),
    # rule 2: a course outside the first choice opens every set
    (["CHEM 220"], None, "short"),
    (["CHEM 143", "CHEM 223"], None, "middle-regular"),
    (["CHEM 223"], None, "middle-regular"),
    (["CHEM 120"], None, "short"),
    (["CHEM 142"], None, "full-regular"),
    (["CHEM 120", "CHEM 220", "CHEM 221"], "full", "full-regular"),
    (["CHEM 142", "CHEM 152", "CHEM 162"], "short", "short"),
    (["CHEM 143", "CHEM 153"], "middle", "middle-accelerated"),
    (["CHEM 145"], "middle", "middle-honors"),
])
def test_ac13_completed_courses_decide_unless_a_choice_is_given(done, choice, option_id):
    got, _ = assert_continued("biology", "chemistry", done, choice=choice)
    assert got == option_id


def test_ac13_why_143_leads_to_152_in_the_shorter_set():
    """The premise of the two `middle-regular` cases above."""
    courses = all_courses()
    assert courses["CHEM 143"]["counts_as"] == "CHEM 142"
    assert courses["CHEM 152"]["credits"] < courses["CHEM 153"]["credits"]


@pytest.mark.parametrize("done,sid,major,option_id", [
    (["MATH 134"], "calculus", "math", "honors"),
    (["MATH 124"], "calculus", "math", "regular"),
    (["PHYS 141"], "physics", "chemistry", "honors"),
    (["PHYS 114"], "physics", "chemistry", "algebra"),
    (["CHEM 143"], "general", "chemistry", "accelerated"),
    (["CHEM 145"], "general", "chemistry", "honors"),
    (["MATH 134"], "mathematics", "cs", "honors"),
    (["MATH 125"], "mathematics", "cs", "regular"),
    (["PHYS 121"], "physics", "biology", "calculus"),
])
def test_ac19_one_course_picks_this_option(done, sid, major, option_id):
    got, _ = assert_continued(major, sid, done)
    assert got == option_id


# ---------------------------------------------------------------- AC-8 on real data: admission

@pytest.mark.parametrize("done", [
    [], ["CHEM 143"], ["CHEM 145"], ["MATH 134"], ["PHYS 114"], ["PHYS 141"],
    ["CHEM 143", "MATH 134", "PHYS 114"],
], ids=lambda d: "+".join(d).replace(" ", "") or "new")
def test_ac19_chemistry_admission_follows_the_degrees_options(done):
    for sid in ("general", "physics", "math"):
        assert_continued("chemistry", sid, done, path="other")


@pytest.mark.parametrize("done", [[], ["MATH 134"], ["MATH 208"]],
                         ids=["new", "MATH134", "MATH208"])
def test_ac19_math_admission_follows_the_degrees_option(done):
    for path in ("standard", "early"):
        assert_continued("math", "calculus", done, path=path)


# ---------------------------------------------------------------- AC-22: CS honors students

HONORS = ["MATH 134", "MATH 135", "MATH 136"]
REGULAR = {"MATH 124", "MATH 125", "MATH 126", "MATH 208"}


def only_208_is_asked(plan_ids, done):
    """Planned courses with a prerequisite group that nothing but MATH 208 can satisfy here."""
    courses = all_courses()
    return sorted(c for c in plan_ids for g in courses[c]["prereqs"]
                  if "MATH 208" in g and not set(g) & (set(plan_ids) - {"MATH 208"} | set(done)))


def test_ac22_cs_is_listed_as_two_options():
    req = sequence("cs", "mathematics")
    assert [(o["id"], o["slots"]) for o in req["options"]] == [
        ("regular", [[c] for c in sorted(REGULAR)]), ("honors", [[c] for c in HONORS])]
    assert degree_file("cs")["degree"].get("admission") is None


@pytest.mark.parametrize("extra", [[], ["CSE 123"], ["CSE 143", "CSE 311"],
                                   ["MATH 224", "STAT 390"]], ids=repr)
def test_ac22_cs_with_a_complete_honors_sequence_needs_no_208(extra):
    done = HONORS + extra
    plan = run("cs", tuple(done))
    ids = set(planned(plan))
    assert not ids & (REGULAR - {"MATH 208"}), sorted(ids & REGULAR)
    if "MATH 208" in ids:
        asked_by = only_208_is_asked(ids, done)
        print(f"\nAC-22: MATH 208 is planned for {asked_by}")
        assert asked_by, "MATH 208 is planned although no prerequisite names only MATH 208"
    assert problems("cs", plan, completed=done, max_credits=20) == []
