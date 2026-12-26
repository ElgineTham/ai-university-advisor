"""AC-17 (every path, starting point and choice), AC-20 (the checks per major) and the plan side of
AC-23 of specs/math-chem-bio.md, on the real files. Every plan is recounted by mcb_helpers, which
imports no planner logic."""
import warnings
from functools import lru_cache
from itertools import product

import pytest

import ep_helpers as ep
from mcb_helpers import (ADMISSION_PATHS, ALL_PATHS, CHEM_STARTS, CHOICES, END, MATH_STARTS, NEW,
                         START, all_courses, build, degree_file, expanded, level,
                         planned, problems, removable, used_ids, when)

COMBOS = ([("math", p, None, m, None) for p, m in product(ADMISSION_PATHS["math"], MATH_STARTS)]
          + [("chemistry", p, None, m, c) for p, m, c in
             product(ADMISSION_PATHS["chemistry"], MATH_STARTS, CHEM_STARTS)]
          + [("biology", p, ch, m, c) for p, ch, m, c in
             product(ADMISSION_PATHS["biology"], CHOICES, MATH_STARTS, CHEM_STARTS)])


def combo_id(combo):
    return "-".join(str(x) for x in combo if x).replace(" ", "")


@lru_cache(maxsize=None)
def new_student(major, path=None, choice=None, math="MATH 124", chem="CHEM 142", completed=()):
    """(plan dict, None) or (None, (courses, slots) that don't fit)."""
    from advisor.planner import InfeasiblePlanError

    try:
        return build(major, path, completed=completed, choice=choice, math=math,
                     chem=chem).to_dict(), None
    except InfeasiblePlanError as e:
        return None, (tuple(e.unscheduled), tuple(e.unscheduled_slots))


def the_plan(major, **kw):
    plan, missing = new_student(major, **kw)
    assert plan is not None, f"no plan; does not fit: {missing}"
    return plan


def recount(major, plan, completed=(), path=None, choice=None):
    return problems(major, plan, completed=completed, path=path,
                    choice={"chemistry": choice} if choice else None)


# ---------------------------------------------------------------- AC-17

@pytest.mark.parametrize("combo", COMBOS, ids=[combo_id(c) for c in COMBOS])
def test_ac17_a_plan_or_the_names_of_what_does_not_fit(combo):
    major, path, choice, math, chem = combo
    plan, missing = new_student(major, path=path, choice=choice, math=math, chem=chem)
    if plan is None:
        assert missing[0] or missing[1], "infeasible, but nothing is named"
        assert set(missing[0]) <= set(used_ids(major)), missing
        print(f"\nAC-17 {combo_id(combo)}: does not fit: {missing}")
        return
    assert recount(major, plan, path=path, choice=choice) == []
    assert len(plan["quarters"]) <= 15, "summers are not used"


def test_ac17_the_combinations_that_do_not_fit_are_listed():
    """The list AC-17 asks the report for. Printed and given as a warning; no assertion on which."""
    out = []
    for combo in COMBOS:
        major, path, choice, math, chem = combo
        plan, missing = new_student(major, path=path, choice=choice, math=math, chem=chem)
        if plan is None:
            out.append(f"{combo_id(combo)}: {missing}")
    text = f"AC-17: {len(out)} of {len(COMBOS)} combinations do not fit\n" + "\n".join(out)
    print("\n" + text)
    warnings.warn(text)


@pytest.mark.smoke
@pytest.mark.parametrize("major", NEW)
def test_ac17_the_new_student_with_every_default(major):
    plan, missing = new_student(major)
    if plan is None:
        assert missing[0] or missing[1]
        return
    assert recount(major, plan) == []


# ---------------------------------------------------------------- what a new student is given

def assert_order(plan, *ids):
    missing = [c for c in ids if c not in planned(plan)]
    assert not missing, (missing, planned(plan))
    terms = [when(plan, c) for c in ids]
    assert terms == sorted(terms) and len(set(terms)) == len(terms), list(zip(ids, terms))


def test_ac17_new_math_student_takes_the_regular_calculus_sequence():
    ids = set(planned(the_plan("math")))
    assert {"MATH 124", "MATH 125", "MATH 126", "MATH 207", "MATH 208"} <= ids
    assert not {"MATH 120", "MATH 134", "MATH 135", "MATH 136"} & ids
    assert {"MATH 200", "MATH 224", "MATH 300"} <= ids


def test_ac17_new_chemistry_student_takes_the_first_option_of_every_sequence():
    ids = set(planned(the_plan("chemistry")))
    assert {"MATH 124", "MATH 125", "MATH 126", "MATH 208", "PHYS 121", "PHYS 122", "PHYS 123",
            "CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 239",
            "CHEM 241", "CHEM 455", "CHEM 456", "CHEM 457", "CHEM 312"} <= ids
    other = {"MATH 134", "MATH 135", "MATH 136", "PHYS 114", "PHYS 115", "PHYS 116", "PHYS 141",
             "PHYS 142", "PHYS 143", "CHEM 143", "CHEM 153", "CHEM 145", "CHEM 155", "CHEM 165",
             "CHEM 257", "CHEM 258", "CHEM 259", "CHEM 110"}
    assert not other & ids, sorted(other & ids)


BIO_CHOICE = {
    None: {"CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 239"},
    "full": {"CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 239"},
    "middle": {"CHEM 142", "CHEM 152", "CHEM 223", "CHEM 224"},
    "short": {"CHEM 120", "CHEM 220", "CHEM 221"},
}
BIO_ALL_CHEM = set().union(*BIO_CHOICE.values()) | {
    "CHEM 143", "CHEM 153", "CHEM 145", "CHEM 155", "CHEM 165", "CHEM 257", "CHEM 258", "CHEM 259"}


@pytest.mark.parametrize("choice", CHOICES, ids=str)
def test_ac17_new_biology_student_takes_the_chosen_chemistry_set_and_algebra_physics(choice):
    ids = set(planned(the_plan("biology", choice=choice)))
    assert ids & BIO_ALL_CHEM == BIO_CHOICE[choice]
    assert {"PHYS 114", "PHYS 115", "BIOL 180", "BIOL 200", "BIOL 220", "MATH 124",
            "Q SCI 381"} <= ids
    assert not {"PHYS 121", "PHYS 122", "PHYS 141", "PHYS 142", "MATH 134"} & ids


def test_settled_biology_short_meets_prerequisites_with_the_picked_courses():
    """"If a prerequisite group includes a course of a picked option, that course is chosen.
    (Biology `short`: BIOL 200 gets CHEM 220, not CHEM 143.)\""""
    plan = the_plan("biology", choice="short")
    courses = all_courses()
    group = next((g for g in courses["BIOL 200"]["prereqs"] if "CHEM 220" in g), None)
    assert group, f"BIOL 200 doesn't name CHEM 220: {courses['BIOL 200']['prereqs']}"
    assert_order(plan, "CHEM 220", "BIOL 200")
    assert set(planned(plan)) & set(group) == {"CHEM 220"}


@pytest.mark.parametrize("major,choice", [("math", None), ("chemistry", None), ("biology", None),
                                          ("biology", "middle"), ("biology", "short")], ids=str)
def test_settled_a_prerequisite_group_with_a_picked_course_gets_no_other_course(major, choice):
    """For every planned course of a new student: where a group names a course of a picked option,
    no course of that group that no requirement names is planned as well."""
    plan = the_plan(major, choice=choice)
    data = expanded(major, choice={"chemistry": choice} if choice else None)
    ids = set(planned(plan))
    courses = all_courses()
    named = {c for r in data["degree"]["requirements"] for c in r["courses"]}
    in_sequences = {c for r in degree_file(major)["degree"]["requirements"]
                    if r["type"] == "sequence" for o in r["options"] for s in o["slots"] for c in s}
    picked_courses = named & in_sequences
    bad = [(cid, g, sorted(ids & set(g) - named)) for cid in sorted(ids)
           for g in courses[cid]["prereqs"]
           if picked_courses & set(g) and ids & set(g) - named]
    assert not bad, bad


@pytest.mark.parametrize("major", ["chemistry", "biology"])
def test_ac17_starting_in_chem_110_puts_it_before_chem_142(major):
    assert_order(the_plan(major, chem="CHEM 110"), "CHEM 110", "CHEM 142")


@pytest.mark.parametrize("math", MATH_STARTS)
@pytest.mark.parametrize("chem", CHEM_STARTS)
def test_ac17_biology_short_has_neither_chem_110_nor_142(math, chem):
    ids = planned(the_plan("biology", choice="short", math=math, chem=chem))
    assert not {"CHEM 110", "CHEM 142"} & set(ids), ids


@pytest.mark.parametrize("major", NEW)
def test_ac17_starting_in_math_120_puts_it_before_math_124(major):
    assert_order(the_plan(major, math="MATH 120"), "MATH 120", "MATH 124")


@pytest.mark.parametrize("major", NEW)
def test_ac17_the_default_has_neither_precalculus_nor_preparation_chemistry(major):
    ids = set(planned(the_plan(major)))
    assert not {"MATH 120", "CHEM 110"} & ids, ids
    assert "MATH 124" in ids
    if major == "chemistry":
        assert "CHEM 142" in ids


@pytest.mark.parametrize("major,completed", [
    ("math", ("MATH 134", "MATH 135", "MATH 136")),
    ("chemistry", ("MATH 134", "MATH 135", "MATH 136", "CHEM 145", "CHEM 155", "CHEM 165",
                   "PHYS 141", "PHYS 142", "PHYS 143")),
    ("biology", ("MATH 134", "CHEM 145", "CHEM 155", "CHEM 165", "PHYS 141", "PHYS 142")),
])
@pytest.mark.parametrize("math,chem", [("MATH 124", "CHEM 142"), ("MATH 120", "CHEM 110")])
def test_ac17_honors_students_get_no_regular_or_starting_courses(major, completed, math, chem):
    plan = the_plan(major, completed=completed, math=math, chem=chem)
    regular = {"MATH 120", "MATH 124", "MATH 125", "MATH 126", "CHEM 110", "CHEM 142", "CHEM 143",
               "CHEM 152", "CHEM 153", "CHEM 162", "PHYS 114", "PHYS 115", "PHYS 116",
               "PHYS 121", "PHYS 122", "PHYS 123"}
    courses = all_courses()
    ids = planned(plan)
    if major == "math":
        regular |= {"MATH 207", "MATH 208"}  # the honors calculus sequence is enough
    given = sorted(regular & set(ids))
    why = {r: [c for c in ids for g in courses[c]["prereqs"] if r in g] for r in given}
    assert not given, f"planned {given}; asked for as prerequisites by {why}"
    assert recount(major, plan, completed=completed) == []


# ---------------------------------------------------------------- AC-20: mathematics

def math_lists():
    reqs = degree_file("math")["degree"]["requirements"]
    (three,) = [r for r in reqs if r["type"] == "n_of" and r["n"] == 3]
    (seven,) = [r for r in reqs if r["type"] == "n_of" and r["n"] == 7]
    return set(three["courses"]), set(seven["courses"])


SUGGESTED_SEVEN = {"MATH 407", "MATH 411", "MATH 412", "MATH 327", "MATH 318", "MATH 394",
                   "MATH 395"}


@pytest.mark.parametrize("path", ADMISSION_PATHS["math"])
def test_ac20_math_the_three_are_among_the_seven(path):
    three, seven = math_lists()
    assert three < seven
    ids = set(planned(the_plan("math", path=path)))
    assert ids & seven == SUGGESTED_SEVEN, sorted(ids & seven)
    assert len(ids & three) == 3


def math_case(completed):
    plan = the_plan("math", completed=tuple(completed))
    assert recount("math", plan, completed=completed) == []
    return set(planned(plan))


def test_ac20_math_420_counts_for_the_seven_not_the_three():
    three, seven = math_lists()
    assert "MATH 420" in seven - three
    ids = math_case(["MATH 420"])
    have = ids | {"MATH 420"}
    assert len(have & seven) == 7, sorted(have & seven)
    assert len(ids & seven) == 6
    assert len(have & three) == 3


@pytest.mark.parametrize("done,planned_of_seven", [
    (["MATH 407"], 6),
    (["MATH 407", "MATH 411"], 5),
    (["MATH 407", "MATH 411", "MATH 412"], 4),
    (["MATH 327", "MATH 318", "MATH 394", "MATH 395"], 3),
])
def test_ac20_math_completed_electives_count(done, planned_of_seven):
    three, seven = math_lists()
    ids = math_case(done)
    assert len(ids & seven) == planned_of_seven, sorted(ids & seven)
    assert len((ids | set(done)) & three) == 3


def test_ac20_math_seven_300_level_courses_still_need_three_at_400_level():
    three, seven = math_lists()
    lower = sorted(c for c in seven if level(c) < 400)
    done = lower[:7]
    assert len(done) == 7, f"only {len(lower)} 300-level electives in the data"
    ids = math_case(done)
    assert len(ids & three) == 3, sorted(ids & seven)


def test_ac20_math_an_excluded_course_counts_for_nothing():
    if "MATH 498" not in all_courses():
        # not in the data at all, so it can't be completed to any effect
        plan = the_plan("math", completed=("MATH 498",))
        assert set(planned(plan)) & math_lists()[1] == SUGGESTED_SEVEN
        return
    three, seven = math_lists()
    assert "MATH 498" not in seven
    assert len(math_case(["MATH 498"]) & seven) == 7


# ---------------------------------------------------------------- AC-20: chemistry

CHEM_CASES = {
    "new": [],
    "455-is-physical-not-elective": ["CHEM 455"],
    "all-physical": ["CHEM 455", "CHEM 456", "CHEM 457"],
    "stat-311": ["STAT 311"],
    "math-207-math-slot-or-elective": ["MATH 207"],
    "amath-351-and-math-207": ["AMATH 351", "MATH 207"],
    "416-inorganic-or-elective": ["CHEM 416"],
    "312-and-416": ["CHEM 312", "CHEM 416"],
    "461-lab-or-elective": ["CHEM 461"],
    "three-labs": ["CHEM 317", "CHEM 321", "CHEM 461"],
    "426-more-lab-or-elective": ["CHEM 426"],
    "242-and-426": ["CHEM 242", "CHEM 426"],
}


def chem_electives():
    (found,) = [r for r in degree_file("chemistry")["degree"]["requirements"]
                if r["type"] == "credits" and r["min"] == 11]
    return set(found["courses"])


@pytest.mark.parametrize("name", CHEM_CASES)
def test_ac20_chemistry_no_course_counts_twice(name):
    done = CHEM_CASES[name]
    plan = the_plan("chemistry", completed=tuple(done))
    assert recount("chemistry", plan, completed=done) == []
    courses = all_courses()
    data = expanded("chemistry", completed=done)
    labeled = [r for r in data["degree"]["requirements"] if r.get("own_courses")]
    assert len(labeled) == len(data["degree"]["requirements"])
    have = set(planned(plan)) | set(done)
    assert ep.labeled_assignment(labeled, have, courses, ep.overlap_map(courses))
    # 11 elective credits besides the courses the other requirements must take
    free = (have & chem_electives()) - {"CHEM 455", "CHEM 456", "CHEM 457"}
    assert sum(courses[c]["credits"] for c in free) >= 11, sorted(free)


def test_ac20_chemistry_dropped_electives_are_caught():
    """A deliberate break: the check is not passing by itself."""
    plan = the_plan("chemistry")
    used_elsewhere = {"CHEM 455", "CHEM 456", "CHEM 457", "CHEM 461", "CHEM 416", "CHEM 426"}
    taken = [c for c in planned(plan) if c in chem_electives() and c not in used_elsewhere]
    assert taken, planned(plan)
    broken = plan
    for cid in taken:
        broken = ep.without(broken, cid)
    assert recount("chemistry", broken)


# ---------------------------------------------------------------- AC-20: biology

def bio_rules():
    reqs = degree_file("biology")["degree"]["requirements"]
    areas = [r for r in reqs if r["type"] == "credits" and r["min"] == 6]
    (electives,) = [r for r in reqs if r["type"] == "credits" and r["min"] == 18]
    (foundations,) = [r for r in reqs if r["type"] == "n_of" and r.get("own_courses")]
    (labs,) = [r for r in reqs if r["type"] == "n_of" and r["n"] == 2]
    return foundations, areas, electives, labs


def assert_biology(plan, done):
    foundations, areas, electives, labs = bio_rules()
    courses = all_courses()
    have = set(planned(plan)) | set(done)
    assert len(have & set(labs["courses"])) >= 2, sorted(have & set(labs["courses"]))
    labeled = [foundations, *areas, electives]
    assert len(labeled) == 5
    assert ep.labeled_assignment(labeled, have, courses, ep.overlap_map(courses)), (
        "1 foundations course and 6 + 6 + 6 + 18 credits can't be given without using a course "
        "twice")
    lists = set().union(*(r["courses"] for r in labeled))
    assert sum(courses[c]["credits"] for c in have & lists) >= 6 + 6 + 6 + 18


@pytest.mark.parametrize("path", ADMISSION_PATHS["biology"])
@pytest.mark.parametrize("choice", CHOICES, ids=str)
def test_ac20_biology_two_labs_and_no_double_use(path, choice):
    plan = the_plan("biology", path=path, choice=choice)
    assert_biology(plan, [])
    assert recount("biology", plan, path=path, choice=choice) == []


def bio_completed_cases():
    foundations, areas, electives, labs = bio_rules()
    courses = all_courses()
    both = [c for c in sorted(labs["courses"]) if c in electives["courses"]]
    cases = {"two-labs": both[:2], "one-lab": both[:1], "four-labs": both[:4],
             "two-foundations": ["BIOL 350", "BIOL 354"],
             "all-foundations": ["BIOL 350", "BIOL 354", "BIOL 355", "BIOL 356"]}
    for i, area in enumerate(areas):
        take, total = [], 0
        for c in sorted(area["courses"]):
            take.append(c)
            total += courses[c]["credits"]
            if total >= 6:
                break
        cases[f"area-{i}-full"] = take
        cases[f"area-{i}-one"] = take[:1]
    return cases


@pytest.mark.parametrize("name", ["two-labs", "one-lab", "four-labs", "two-foundations",
                                  "all-foundations", "area-0-full", "area-0-one", "area-1-full",
                                  "area-1-one", "area-2-full", "area-2-one"])
def test_ac20_biology_completed_courses(name):
    done = bio_completed_cases()[name]
    plan = the_plan("biology", completed=tuple(done))
    assert_biology(plan, done)
    assert recount("biology", plan, completed=done) == []


def test_ac20_biology_a_completed_lab_also_counts_above():
    foundations, areas, electives, labs = bio_rules()
    done = bio_completed_cases()["two-labs"]
    plan = the_plan("biology", completed=tuple(done))
    # only labs here: AC-18's sweep checks unnecessary courses of every kind
    extra = set(removable("biology", plan, completed=done)) & set(labs["courses"])
    assert not extra, ("a completed lab was not counted", extra)
    lists = set().union(electives["courses"], *(a["courses"] for a in areas))
    courses = all_courses()
    fresh = the_plan("biology")
    assert (sum(courses[c]["credits"] for c in planned(plan) if c in lists)
            < sum(courses[c]["credits"] for c in planned(fresh) if c in lists))


def test_ac20_biology_dropped_labs_are_caught():
    _, _, _, labs = bio_rules()
    plan = the_plan("biology")
    broken = plan
    for cid in [c for c in planned(plan) if c in labs["courses"]][1:]:
        broken = ep.without(broken, cid)
    assert any("requirement not met" in p or "labeled" in p for p in recount("biology", broken))


# ---------------------------------------------------------------- AC-23 (server side)

@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from advisor.api import create_app

    missing = [p.name for p in ALL_PATHS if not p.is_file()]
    assert not missing, f"degree files that do not exist yet: {missing}"
    return TestClient(create_app(ALL_PATHS))


@pytest.mark.parametrize("major", NEW)
def test_ac23_every_planned_course_has_details(client, major):
    ids = set()
    for choice in (CHOICES if major == "biology" else [None]):
        ids |= set(planned(the_plan(major, choice=choice)))
    courses = all_courses()
    for cid in sorted(ids):
        r = client.get(f"/courses/{cid}")
        assert r.status_code == 200, cid
        body = r.json()
        assert body["title"] == courses[cid]["title"] and body["credits"] == courses[cid]["credits"]
        assert body["offered"] and isinstance(body["prereqs"], list), cid


@pytest.mark.parametrize("major", NEW)
def test_ac23_plan_endpoint_gives_the_planners_plan(client, major):
    body = {"major": major, "start": START, "graduate_by": END, "max_credits": 18}
    for path in ADMISSION_PATHS[major]:
        r = client.post("/plan", json=dict(body, admission=path))
        assert r.status_code == 200, r.text
        plan, missing = new_student(major, path=path)
        assert r.json()["feasible"] is (plan is not None)
        if plan is not None:
            assert r.json()["plan"] == plan
