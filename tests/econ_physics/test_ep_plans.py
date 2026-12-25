"""AC-5 to AC-11, AC-16, AC-18, AC-22 (course details), AC-29 and AC-30: plans for the real data,
recounted from the raw files by ep_helpers, which imports no planner logic."""
import copy

import pytest

from advisor.planner import InfeasiblePlanError, load_catalog, make_plan, parse_catalog

from ep_helpers import (ADMISSION_PATHS, ALL_PATHS, DEFAULT_PATH, END, MAJORS, NEW, START, STARTS,
                        all_courses, build, degree_file, department, every_new_path,
                        labeled_assignment, level, overlap_map, planned_ids, quarter_of, recount,
                        requirement_lists, span, tkey, used_ids)

HONORS = [*span("MATH", 134, 135, 136), *span("PHYS", 141, 142, 143)]
REGULAR = [*span("MATH", 124, 125, 126), *span("PHYS", 121, 122, 123)]


def data_of(major):
    """The merged dict parse_catalog takes, built from the raw files."""
    return dict(copy.deepcopy(degree_file(major)), courses=copy.deepcopy(all_courses()))


# ---------------------------------------------------------------- AC-5, 6, 7, 8

@pytest.mark.parametrize("major,path", every_new_path())
def test_ac5_ac6_ac7_ac8_new_student_starting_in_math_124(major, path):
    plan = build(major, path)
    assert recount(major, plan, path) == []
    assert plan.admission["path"] == path and plan.admission["assumed"] is False


@pytest.mark.smoke
@pytest.mark.parametrize("major", NEW)
def test_ac5_ac6_default_admission_path(major):
    plan = build(major)
    assert plan.admission["path"] == DEFAULT_PATH[major] and plan.admission["assumed"] is True
    assert recount(major, plan) == []


@pytest.mark.parametrize("major,path", every_new_path())
def test_ac5_ac6_starting_in_math_120_works_or_names_what_does_not_fit(major, path):
    try:
        plan = build(major, path, math="MATH 120")
    except InfeasiblePlanError as e:
        assert e.unscheduled or e.unscheduled_slots, "nothing named"
        return
    assert recount(major, plan, path, math="MATH 120") == []


@pytest.mark.parametrize("major,path", every_new_path())
def test_ac6_plan_has_at_least_180_credits_and_no_course_twice(major, path):
    plan = build(major, path)
    ids = planned_ids(plan)
    assert plan.total_credits >= 180
    assert len(ids) == len(set(ids))
    assert all(q.credits <= 18 for q in plan.quarters)


@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
@pytest.mark.parametrize("math", STARTS)
def test_ac7_no_course_is_needed_for_two_physics_requirements(path, math):
    plan = build("physics", path, math=math)
    labeled = [r for r in degree_file("physics")["degree"]["requirements"] if r.get("own_courses")]
    assert len(labeled) == 12
    courses = all_courses()
    # "PHYS 324 never counts as an elective": everything is still met with 324 struck from that list
    without_324 = [dict(r, courses=[c for c in r["courses"] if c != "PHYS 324"])
                   if r["type"] == "credits" and r["min"] == 6 else r for r in labeled]
    for reqs in (labeled, without_324):
        assert labeled_assignment(reqs, set(planned_ids(plan)), courses, overlap_map(courses))


@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
def test_ac7_completed_phys_324_does_not_fill_the_electives(path):
    """A student with PHYS 324 still takes 6 credits of other electives."""
    done = ["PHYS 324"]
    plan = build("physics", path, completed=done)
    labeled = [r for r in degree_file("physics")["degree"]["requirements"] if r.get("own_courses")]
    without_324 = [dict(r, courses=[c for c in r["courses"] if c != "PHYS 324"])
                   if r["type"] == "credits" and r["min"] == 6 else r for r in labeled]
    courses = all_courses()
    assert labeled_assignment(without_324, set(planned_ids(plan)) | set(done), courses,
                              overlap_map(courses))


def limited_credits(major, plan):
    """How many credits of the major's department could at all count toward the four categories."""
    courses = all_courses()
    cats = {"A&H", "SSc", "NSc", "AoI"}
    dept = {"econ": "ECON", "physics": "PHYS"}[major]
    return sum(courses[c]["credits"] for c in planned_ids(plan)
               if department(c) == dept and cats & set(courses[c]["gen_ed"]))


@pytest.mark.parametrize("major,path", every_new_path())
def test_ac8_the_department_limit_adds_slots(major, path):
    """Without the limit the same degree would need no more (and for Economics, fewer) slots in
    A&H, SSc, NSc and AoI."""
    data = data_of(major)
    assert data["gen_ed"]["department_limit"]["credits"] == 15
    del data["gen_ed"]["department_limit"]
    free = make_plan(parse_catalog(data), START, END, max_credits=18, admission=path)
    limited = build(major, path)

    def slots(plan):
        return sum(s in ("A&H", "SSc", "NSc", "AoI") for q in plan.quarters for s in q.slots)

    assert slots(limited) >= slots(free)
    if major == "econ":
        assert limited_credits(major, limited) > 15, "no ECON courses over the limit to check"
        assert slots(limited) > slots(free)


# ---------------------------------------------------------------- AC-9

@pytest.mark.parametrize("math", STARTS)
def test_ac9_econ_382_is_never_before_the_major_opens(math):
    plan = build("econ", "other", math=math)
    assert plan.admission["opens"] is not None
    if "ECON 382" in planned_ids(plan):
        assert tkey(quarter_of(plan, "ECON 382")) >= tkey(plan.admission["opens"])


def test_ac9_new_student_reaches_45_credits_in_sp2027_so_opens_wi2028():
    plan = build("econ", "other")
    total, reached = 0, None
    for q in plan.quarters:
        total += q.credits
        if total >= 45:
            reached = q.term
            break
    assert reached == "SP2027"
    assert plan.admission == {"path": "other", "assumed": False, "opens": "WI2028"}
    assert "ECON 382" in planned_ids(plan)
    assert tkey(quarter_of(plan, "ECON 382")) >= tkey("WI2028")


def test_ac9_admitted_economics_student_does_not_wait():
    plan = build("econ", "admitted")
    assert plan.admission["opens"] is None
    assert recount("econ", plan, "admitted") == []


# ---------------------------------------------------------------- AC-10, 11

@pytest.mark.parametrize("major,path", every_new_path())
def test_ac10_math_120_comes_before_math_124(major, path):
    plan = build(major, path, math="MATH 120")
    assert tkey(quarter_of(plan, "MATH 120")) < tkey(quarter_of(plan, "MATH 124"))


@pytest.mark.parametrize("major,path", every_new_path())
def test_ac10_the_default_has_no_math_120(major, path):
    assert "MATH 120" not in planned_ids(build(major, path, math=None))
    assert "MATH 124" in planned_ids(build(major, path, math=None))


@pytest.mark.parametrize("major,path", every_new_path())
@pytest.mark.parametrize("math", STARTS)
def test_ac11_honors_students_are_not_given_the_regular_versions(major, path, math):
    plan = build(major, path, math=math, completed=HONORS)
    planned = planned_ids(plan)
    given = sorted(set(planned) & {*REGULAR, "MATH 120"})
    courses = all_courses()
    # for the message: the planned courses whose prerequisites name the regular course only
    why = {r: [c for c in planned for g in courses[c]["prereqs"]
               if r in g and not set(g) & set(HONORS)] for r in given}
    assert not given, (f"regular versions planned: {given}; asked for by these prerequisites "
                       f"without an honors alternative: {why}")
    assert recount(major, plan, path, math=math, completed=HONORS) == []


# ---------------------------------------------------------------- AC-16

PLAN_BODY = {"start": START, "graduate_by": END, "max_credits": 18}


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from advisor.api import create_app

    missing = [p.name for p in ALL_PATHS if not p.is_file()]
    assert not missing, f"degree files that do not exist yet: {missing}"
    return TestClient(create_app(ALL_PATHS))


@pytest.mark.smoke
def test_ac16_the_same_body_gives_four_plans(client):
    seen = {}
    for major in MAJORS:
        r = client.post("/plan", json=dict(PLAN_BODY, major=major))
        assert r.status_code == 200, (major, r.text)
        body = r.json()
        assert body["feasible"] is True, major
        assert body["plan"]["degree_name"] == degree_file(major)["degree"]["name"]
        ids = {c for q in body["plan"]["quarters"] for c in q["courses"]}
        assert ids and ids <= used_ids(major), (major, sorted(ids - used_ids(major)))
        seen[major] = ids
    assert len({frozenset(v) for v in seen.values()}) == 4


@pytest.mark.parametrize("major", NEW)
def test_ac16_plan_endpoint_takes_admission_and_starting_point(client, major):
    for path in ADMISSION_PATHS[major]:
        r = client.post("/plan", json=dict(PLAN_BODY, major=major, admission=path,
                                           starting_points={"math": "MATH 124"}))
        assert r.status_code == 200, r.text
        assert r.json()["plan"] == build(major, path).to_dict()


@pytest.mark.parametrize("major", NEW)
@pytest.mark.parametrize("extra", [{"admission": "engineering"},
                                   {"starting_points": {"programming": "CSE 121"}},
                                   {"starting_points": {"math": "MATH 126"}}], ids=repr)
def test_ac16_another_majors_options_are_refused(client, major, extra):
    r = client.post("/plan", json=dict(PLAN_BODY, major=major, **extra))
    assert r.status_code == 422 and r.json()["error"] == "invalid_input", r.text


# ---------------------------------------------------------------- AC-18

def test_ac18_econ_382_is_limited_to_economics():
    assert all_courses()["ECON 382"]["majors_only"] == ["econ"]


@pytest.mark.parametrize("major", ["cs", "hcde", "physics"])
def test_ac18_econ_382_is_never_planned_for_other_majors(major):
    data = degree_file(major)
    assert not [r for r in requirement_lists(data) if "ECON 382" in r["courses"]]
    assert "ECON 382" in all_courses()
    paths = [p["id"] for p in data["degree"].get("admission", {}).get("paths", [])] or [None]
    for path in paths:
        for done in ([], ["ECON 200", "ECON 201", "ECON 300", "MATH 124", "STAT 311"]):
            plan = build(major, path, math=None, completed=done)
            assert "ECON 382" not in planned_ids(plan), (major, path, done)


# ---------------------------------------------------------------- AC-22: every course has details

@pytest.mark.smoke
@pytest.mark.parametrize("major", NEW)
def test_ac22_every_course_of_a_plan_has_details(client, major):
    for path in ADMISSION_PATHS[major]:
        for cid in planned_ids(build(major, path, math="MATH 124")):
            r = client.get(f"/courses/{cid}")
            assert r.status_code == 200, cid
            body = r.json()
            assert body["title"] and type(body["credits"]) is int and body["offered"], cid
            assert isinstance(body["prereqs"], list), cid


# ---------------------------------------------------------------- AC-29

def extra_econ_courses():
    """200- and 300-level ECON courses other than the core and ECON 382."""
    used_ids("econ")
    return sorted(c for c in all_courses() if department(c) == "ECON" and 200 <= level(c) < 400
                  and level(c) not in (200, 201, 300, 301, 382, 399))


def is_400(cid):
    return department(cid) == "ECON" and 400 <= level(cid) < 500


@pytest.mark.parametrize("path", ADMISSION_PATHS["econ"])
def test_ac29_completed_econ_482_needs_no_econ_382(path):
    plan = build("econ", path, completed=["ECON 482"])
    assert "ECON 382" not in planned_ids(plan)
    assert recount("econ", plan, path, completed=["ECON 482"]) == []


@pytest.mark.parametrize("path", ADMISSION_PATHS["econ"])
def test_ac29_econ_482_also_counts_as_one_of_the_five(path):
    """With other ECON courses completed to make up the 50 credits, a student with ECON 482 needs
    four more 400-level courses, not five."""
    extra = extra_econ_courses()
    assert extra, "no other 200- or 300-level ECON course to fill the 50 credits with"
    done = ["ECON 200", "ECON 201", "ECON 300", "ECON 301", "ECON 482", *extra]
    plan = build("econ", path, completed=done)
    ids = planned_ids(plan)
    assert "ECON 382" not in ids
    assert len([c for c in ids if is_400(c)]) == 4, ids


# ---------------------------------------------------------------- AC-30

LAB_NUMBERS = span("PHYS", 331, 335, 417, 431, 432, 433, 434) + span("ASTR", 480, 481)


def without_417(kind):
    data = data_of("physics")
    for r in data["degree"]["requirements"]:
        is_lab = r["type"] == "n_of" and set(r["courses"]) == set(LAB_NUMBERS)
        is_elective = r["type"] == "credits" and r["min"] == 6
        if (kind == "lab" and is_lab) or (kind == "elective" and is_elective):
            r["courses"] = [c for c in r["courses"] if c != "PHYS 417"]
            if "suggested" in r:
                r["suggested"] = [c for c in r["suggested"] if c != "PHYS 417"]
    return parse_catalog(data)


@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
def test_ac30_phys_417_counts_once_where_it_leaves_less_to_take(path):
    done = ["PHYS 417"]
    plan = build("physics", path, completed=done)
    # as a lab or as an elective, never both: the recount shares the courses out
    assert recount("physics", plan, path, completed=done) == []
    forced = {}
    for kind in ("lab", "elective"):  # 417 struck from this list, so it can only be the other
        other = make_plan(without_417(kind), START, END, completed=done, max_credits=18,
                          admission=path)
        forced[kind] = len(planned_ids(other))
    assert len(planned_ids(plan)) == min(forced.values()), forced
    assert len(planned_ids(plan)) < len(planned_ids(build("physics", path))), "417 saved nothing"


@pytest.mark.parametrize("path", ADMISSION_PATHS["physics"])
def test_ac30_phys_417_both_ways_at_once_is_rejected_by_the_recount(path):
    """The recount would see a plan that used 417 twice: one lab and no electives short."""
    reqs = degree_file("physics")["degree"]["requirements"]
    lab = next(r for r in reqs if set(r["courses"]) == set(LAB_NUMBERS))
    elective = next(r for r in reqs if r["type"] == "credits" and r["min"] == 6)
    one_of_417 = [dict(lab, n=1), dict(elective, min=1)]
    courses = all_courses()
    assert not labeled_assignment(one_of_417, {"PHYS 417"}, courses, overlap_map(courses))
