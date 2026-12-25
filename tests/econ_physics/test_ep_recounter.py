"""The recount of AC-6, 7, 8 and 34 itself: it must accept right plans and reject broken ones.
Everything here is made up; no data file and no planner is used."""
import copy
import random

import pytest

from ep_helpers import (gen_ed_met, labeled_assignment, overlapping_pairs, problems,
                        random_completed, removable)


def c(credits=5, prereqs=(), offered=("AU", "WI", "SP"), gen_ed=(), **extra):
    return {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
            "offered": list(offered), "gen_ed": list(gen_ed), **extra}


COURSES = {
    "MATH 120": c(), "MATH 124": c(), "MATH 134": c(overlaps=["MATH 124"]),
    "ECON 200": c(gen_ed=["SSc"]), "ECON 201": c(gen_ed=["SSc"]),
    "ECON 300": c(prereqs=[["ECON 200"]], gen_ed=["SSc"]),
    "ECON 301": c(prereqs=[["ECON 201"]], gen_ed=["SSc"]),
    "ECON 382": c(prereqs=[["ECON 300"]], majors_only=["econ"]),
    "OCT 101": c(offered=["AU"]), "HIST 101": c(gen_ed=["SSc"]),
}
MADE_UP = {
    "degree": {
        "id": "econ",
        "requirements": [
            {"type": "n_of", "n": 1, "courses": ["MATH 124", "MATH 134"]},
            {"type": "all_of", "courses": ["ECON 200", "ECON 201", "ECON 300", "ECON 301"]},
            {"type": "n_of", "n": 1, "courses": ["ECON 382"]},
        ],
        "starting_points": [{"id": "math", "question": "?", "default": "MATH 124",
                             "placement": True, "options": [
                                 {"course": "MATH 120", "label": "Pre"},
                                 {"course": "MATH 124", "label": "Calc",
                                  "done_by": ["MATH 134"]}]}],
        "admission": {"question": "?", "default": "other", "paths": [
            {"id": "admitted", "label": "Yes"},
            {"id": "other", "label": "No", "min_credits": 25,
             "requirements": [{"type": "all_of", "courses": ["ECON 200", "ECON 201"]}],
             "starts": [{"starts": "WI", "done_by": "SU"}, {"starts": "SP", "done_by": "AU"},
                        {"starts": "AU", "done_by": "WI"}]}]},
    },
    "gen_ed": {"slot_credits": 5, "total_credits": 60,
               "department_limit": {"department": "ECON", "credits": 15,
                                    "categories": ["SSc"]},
               "categories": [{"code": "SSc", "name": "Social Sciences", "credits": 25}]},
}


def q(term, courses, slots=()):
    return {"term": term, "courses": list(courses), "slots": list(slots),
            "credits": 5 * (len(courses) + len(slots))}


def good():
    # admission courses and 25 credits by WI2027 (30), so the major opens in AU2027
    return {"quarters": [q("AU2026", ["ECON 200", "ECON 201", "MATH 124"]),
                         q("WI2027", ["ECON 300", "ECON 301"], ["SSc"]),
                         q("SP2027", [], ["SSc", "ELECTIVE", "ELECTIVE"]),
                         q("AU2027", ["ECON 382"], ["ELECTIVE", "ELECTIVE"])]}


def check(plan, **kw):
    kw.setdefault("max_credits", 15)
    return problems(MADE_UP, COURSES, plan, **kw)


def test_ac6_recounter_accepts_the_right_plan():
    assert check(good()) == []


def move(plan, cid, term):
    for quarter in plan["quarters"]:
        if cid in quarter["courses"]:
            quarter["courses"].remove(cid)
            quarter["credits"] -= 5
    for quarter in plan["quarters"]:
        if quarter["term"] == term:
            quarter["courses"].append(cid)
            quarter["credits"] += 5


def too_many(plan):
    move(plan, "ECON 300", "AU2027")
    move(plan, "ECON 301", "AU2027")


BROKEN = {
    "prereq in the same quarter": (lambda p: move(p, "ECON 300", "AU2026"), "lacks one of"),
    "major-only course too early": (lambda p: move(p, "ECON 382", "SP2027"),
                                    "before the major opens"),
    "requirement course dropped": (lambda p: p["quarters"][3]["courses"].clear(),
                                   "requirement not met"),
    "starting course dropped": (lambda p: p["quarters"][0]["courses"].remove("MATH 124"),
                                "starting courses missing"),
    "planned twice": (lambda p: p["quarters"][2]["courses"].append("MATH 124"), "twice"),
    "overlapping courses": (lambda p: p["quarters"][2]["courses"].append("MATH 134"),
                            "overlapping"),
    "not offered": (lambda p: p["quarters"][1]["courses"].append("OCT 101"), "not offered"),
    "over the limit": (too_many, "limit 15"),
    "wrong quarter sum": (lambda p: p["quarters"][0].update(credits=14), "recounted"),
    "too few credits": (lambda p: p["quarters"].pop(2), "of 60 credits"),
    # 4 ECON courses with 20 SSc credits, of which only 15 count: one SSc slot is not enough
    "department limit ignored": (
        lambda p: p["quarters"][2]["slots"].__setitem__(0, "ELECTIVE"), "gen-ed is not met"),
    "summer used": (lambda p: p["quarters"].insert(3, q("SU2027", [], ["ELECTIVE"])),
                    "summer quarter"),
}


@pytest.mark.parametrize("name", BROKEN)
def test_ac6_recounter_rejects_a_broken_plan(name):
    plan = good()
    spoil, words = BROKEN[name]
    spoil(plan)
    got = check(plan)
    assert any(words in x for x in got), (name, got)


def test_ac6_recounter_rejects_a_major_only_course_of_another_major():
    data = copy.deepcopy(MADE_UP)
    data["degree"]["id"] = "physics"
    got = problems(data, COURSES, good(), max_credits=15)
    assert any("only for" in x for x in got), got


def test_ac10_recounter_checks_the_starting_order():
    plan = good()
    plan["quarters"][0]["courses"].append("MATH 120")
    got = problems(MADE_UP, COURSES, plan, starting={"math": "MATH 120"}, max_credits=20,
                   check_credits=False)
    assert any("out of order" in x for x in got), got


def test_ac7_recounter_needs_one_course_per_labeled_requirement():
    courses = {f"P {i}": c(3) for i in range(1, 5)}
    a = {"type": "n_of", "n": 1, "courses": ["P 1", "P 2"], "own_courses": True}
    b = {"type": "credits", "min": 6, "courses": ["P 1", "P 2", "P 3"], "own_courses": True}
    assert not labeled_assignment([a, b], {"P 1", "P 2"}, courses, {})
    assert labeled_assignment([a, b], {"P 1", "P 2", "P 3"}, courses, {})
    # the sharing-out is searched, not taken first come first served
    assert labeled_assignment([b, a], {"P 1", "P 2", "P 3"}, courses, {})
    overlaps = {"P 1": {"P 3"}, "P 3": {"P 1"}}
    assert not labeled_assignment([a, b], {"P 1", "P 2", "P 3"}, courses, overlaps)


def test_ac8_recounter_department_limit_boundaries():
    gen_ed = {"slot_credits": 1, "department_limit": {
        "department": "ECON", "credits": 15, "categories": ["SSc", "A&H"]},
        "categories": [{"code": "SSc", "name": "S", "credits": 10},
                       {"code": "A&H", "name": "A", "credits": 10}]}
    courses = {"ECON 1": c(10, gen_ed=["SSc"]), "ECON 2": c(10, gen_ed=["A&H"]),
               "ECONX 2": c(10, gen_ed=["A&H"])}
    both = ["ECON 1", "ECON 2"]
    assert gen_ed_met(gen_ed, courses, both, ["A&H"] * 5, set())       # 10 + 5 = 15
    assert not gen_ed_met(gen_ed, courses, both, ["A&H"] * 4, set())   # 16 would be needed
    assert gen_ed_met(gen_ed, courses, ["ECON 1", "ECONX 2"], [], set())
    assert gen_ed_met(gen_ed, courses, both, [], set(), dept_limit=False)


def test_ac34a_recounter_finds_the_forbidden_overlaps():
    calculus = [{"type": "n_of", "n": 1, "courses": ["MATH 124", "MATH 134"]}]
    pair = [("MATH 124", "MATH 134")]
    one = {"quarters": [q("AU2026", ["MATH 134"])]}
    assert overlapping_pairs(COURSES, one, ["MATH 124"], calculus) == pair
    assert overlapping_pairs(COURSES, {"quarters": []}, ["MATH 124", "MATH 134"], calculus) == []
    both = {"quarters": [q("AU2026", ["MATH 124", "MATH 134"])]}
    assert overlapping_pairs(COURSES, both, [], calculus) == pair
    # the completed course can't stand in: not on the list, no counts_as
    regular = {"quarters": [q("AU2026", ["MATH 124"])]}
    only = [{"type": "n_of", "n": 1, "courses": ["MATH 124"]}]
    assert overlapping_pairs(COURSES, regular, ["MATH 134"], only) == []
    honors = dict(COURSES, **{"MATH 134": dict(COURSES["MATH 134"], counts_as="MATH 124")})
    assert overlapping_pairs(honors, regular, ["MATH 134"], only) == pair


def test_ac34b_recounter_finds_a_course_that_is_not_needed():
    plan = good()
    assert removable(MADE_UP, COURSES, plan, max_credits=15) == []
    plan["quarters"][2] = q("SP2027", ["HIST 101"], ["SSc", "ELECTIVE"])
    # HIST 101 replaced an elective slot: with it gone the plan is short of 180 (here 60), so the
    # literal reading keeps it, and the reading where electives make up credits reports it.
    assert removable(MADE_UP, COURSES, plan, max_credits=15) == []
    assert removable(MADE_UP, COURSES, plan, max_credits=15, check_total=False) == ["HIST 101"]
    # with credits to spare, the literal reading reports it too
    plan["quarters"][3] = q("AU2027", ["ECON 382"], ["ELECTIVE"] * 3)
    assert removable(MADE_UP, COURSES, plan, max_credits=20) == ["HIST 101"]


def test_ac34_random_completed_sets_include_prerequisites_and_repeat_with_the_seed():
    pool = sorted(COURSES)
    first = [random_completed(random.Random(n), COURSES, pool) for n in range(50)]
    assert first == [random_completed(random.Random(n), COURSES, pool) for n in range(50)]
    for done in first:
        for cid in done:
            assert all(set(group) & set(done) for group in COURSES[cid]["prereqs"]), (cid, done)
