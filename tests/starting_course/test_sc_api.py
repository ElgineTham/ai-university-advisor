"""API behavior for specs/starting-course.md (AC-6, 8, 9, 10, 11, 19, 20, 23)."""
import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.planner import load_catalog, make_plan, resolve_starting_points
from sc_helpers import (BAD_STARTING_POINTS, LANG_POINT, PRECHANGE, REAL_PATH, REAL_RECOMMENDED,
                        REAL_STARTING_POINTS, START_POINT, plain_data, start_data, state,
                        two_point_data, write)

BODY = {"start": "AU2026", "graduate_by": "AU2028"}


def client_for(path):
    return TestClient(create_app(path), raise_server_exceptions=False)


@pytest.fixture
def start_path(tmp_path):
    return write(tmp_path, start_data())


@pytest.fixture
def start(start_path):
    return client_for(start_path)


@pytest.fixture(scope="module")
def real():
    return client_for(REAL_PATH)


@pytest.fixture
def plain(tmp_path):
    return client_for(write(tmp_path, plain_data(), "plain.json"))


def public(point):
    return {"id": point["id"], "question": point["question"], "default": point["default"],
            "options": [{"course": o["course"], "label": o["label"]} for o in point["options"]]}


def assert_invalid(r):
    assert r.status_code == 422, r.text
    j = r.json()
    assert set(j) == {"error", "message"} and j["error"] == "invalid_input" and j["message"]


# ---------------------------------------------------------------- AC-9

def test_ac9_starting_points_start(start):
    r = start.get("/starting-points")
    assert r.status_code == 200
    assert r.json() == {"starting_points": [public(START_POINT)]}


def test_ac9_starting_points_real(real):
    r = real.get("/starting-points")
    assert r.status_code == 200
    assert r.json() == {"starting_points": [public(REAL_STARTING_POINTS[0])]}


def test_ac9_starting_points_none(plain):
    r = plain.get("/starting-points")
    assert r.status_code == 200
    assert r.json() == {"starting_points": []}


def test_ac9_catalog_order(tmp_path):
    c = client_for(write(tmp_path, two_point_data()))
    assert c.get("/starting-points").json() == {
        "starting_points": [public(START_POINT), public(LANG_POINT)]}


# ---------------------------------------------------------------- AC-10, AC-23

def test_ac10_plan_equals_direct_planner_plus_key(start, start_path):
    r = start.post("/plan", json=BODY)
    assert r.status_code == 200
    assert r.json() == {
        "feasible": True,
        "plan": make_plan(load_catalog(start_path), "AU2026", "AU2028").to_dict(),
        "starting_points": [state("prog", "P 101", True)],
    }
    assert [q["courses"] for q in r.json()["plan"]["quarters"]] == [
        ["P 101"], ["P 102"], ["P 103"], ["X 200"]]


def test_ac10_infeasible_also_has_the_key(start):
    r = start.post("/plan", json={"start": "AU2026", "graduate_by": "SP2027"})
    assert r.status_code == 200
    j = r.json()
    assert set(j) == {"feasible", "message", "unscheduled", "unscheduled_slots", "starting_points"}
    assert j["feasible"] is False
    assert j["unscheduled"] == ["X 200"] and j["unscheduled_slots"] == []
    assert j["starting_points"] == [state("prog", "P 101", True)]


@pytest.mark.parametrize("extra,expected,first", [
    ({"starting_points": {"prog": "P 102"}}, state("prog", "P 102", False), ["P 102"]),
    ({"starting_points": {"prog": "p 103"}}, state("prog", "P 103", False), ["P 103"]),
    ({"completed": ["P 110"]}, state("prog", "P 102", False), ["P 102"]),
    ({"completed": ["P 103"]}, state("prog", None, False), ["X 200"]),
    ({"completed": ["P 102"], "starting_points": {"prog": "P 101"}},
     state("prog", "P 103", False), ["P 103"]),
])
def test_ac10_key_reflects_the_request(start, extra, expected, first):
    j = start.post("/plan", json=dict(BODY, **extra)).json()
    assert j["starting_points"] == [expected]
    assert j["plan"]["quarters"][0]["courses"] == first


def test_ac23_two_points_through_api(tmp_path):
    c = client_for(write(tmp_path, two_point_data()))
    j = c.post("/plan", json=dict(BODY, starting_points={"lang": "Q 102"})).json()
    assert j["starting_points"] == [state("prog", "P 101", True), state("lang", "Q 102", False)]
    assert j["plan"]["quarters"][0]["courses"] == ["P 101", "Q 102"]


# ---------------------------------------------------------------- AC-19, AC-20

@pytest.mark.parametrize("bad", BAD_STARTING_POINTS, ids=repr)
def test_ac19_invalid_is_422(start, bad):
    assert_invalid(start.post("/plan", json=dict(BODY, starting_points=bad)))


@pytest.mark.parametrize("bad", [5, True, {"prog": ["P 101"]}, {"prog": {}}], ids=repr)
def test_ac19_wrong_types_are_422(start, bad):
    assert_invalid(start.post("/plan", json=dict(BODY, starting_points=bad)))


def test_ac19_mapping_on_catalog_without_starting_points_is_422(plain):
    assert_invalid(plain.post("/plan", json=dict(BODY, starting_points={"prog": "P 101"})))


def test_ac19_planner_message_is_passed_through(start, start_path):
    from advisor.planner import InputError
    with pytest.raises(InputError) as ei:
        resolve_starting_points(load_catalog(start_path), {"prog": "X 200"})
    r = start.post("/plan", json=dict(BODY, starting_points={"prog": "X 200"}))
    assert r.json()["message"] == str(ei.value)


@pytest.mark.parametrize("empty", [None, {}])
def test_ac20_null_and_empty_equal_omitted(start, empty):
    r = start.post("/plan", json=dict(BODY, starting_points=empty))
    assert r.status_code == 200
    assert r.json() == start.post("/plan", json=BODY).json()


@pytest.mark.parametrize("empty", [None, {}])
def test_ac20_null_and_empty_on_catalog_without_points(plain, empty):
    r = plain.post("/plan", json=dict(BODY, starting_points=empty))
    assert r.status_code == 200
    assert r.json() == plain.post("/plan", json=BODY).json()


# ---------------------------------------------------------------- AC-8 (bodies unchanged)

def test_ac8_plain_catalog_body_is_exactly_as_before(plain):
    assert plain.post("/plan", json=BODY).json() == {
        "feasible": True,
        "plan": {"degree_name": "Start Degree",
                 "quarters": [{"term": "AU2026", "courses": ["P 103"], "slots": [], "credits": 4},
                              {"term": "WI2027", "courses": ["X 200"], "slots": [], "credits": 4}],
                 "ignored_completed": [], "total_credits": 8}}
    j = plain.post("/plan", json={"start": "AU2026", "graduate_by": "AU2026"}).json()
    assert set(j) == {"feasible", "message", "unscheduled", "unscheduled_slots"}


def _mini(gen_ed):
    def c(title, credits, prereqs, offered=("AU", "WI", "SP"), verified=True):
        return {"title": title, "credits": credits, "prereqs": prereqs,
                "offered": list(offered), "offered_verified": verified}
    allq = ("AU", "WI", "SP", "SU")
    d = {"courses": {
        "CSE 142": c("Intro I", 4, [], allq), "CSE 143": c("Intro II", 5, [["CSE 142"]], allq),
        "MATH 124": c("Calc I", 5, []), "MATH 125": c("Calc II", 5, [["MATH 124"]]),
        "CSE 311": c("Found I", 4, [["CSE 143"], ["MATH 125"]]),
        "CSE 332": c("Data Abs", 4, [["CSE 311"]]), "CSE 344": c("Data Mgmt", 4, [["CSE 143"]]),
        "CSE 421": c("Algos", 3, [["CSE 332"]], ("AU",), False)},
        "degree": {"name": "Mini CS", "requirements": [
            {"type": "all_of", "courses": ["CSE 311", "CSE 332"]},
            {"type": "n_of", "n": 1, "courses": ["CSE 421", "CSE 344"]}]}}
    if gen_ed:
        for cid, tags in (("CSE 142", ["NSc", "A&H"]), ("MATH 124", ["NSc"]), ("MATH 125", ["NSc"])):
            d["courses"][cid]["gen_ed"] = tags
        d["gen_ed"] = {"slot_credits": 5, "total_credits": 60, "categories": [
            {"code": "NSc", "name": "Natural Sciences", "credits": 10},
            {"code": "A&H", "name": "Arts and Humanities", "credits": 10},
            {"code": "DIV", "name": "Diversity", "credits": 5}]}
    return d


def _q(term, courses, slots, credits):
    return {"term": term, "courses": courses, "slots": slots, "credits": credits}


E = "ELECTIVE"
MINI_EXPECTED = {
    False: (30, [_q("AU2026", ["CSE 142", "MATH 124"], [], 9), _q("WI2027", ["CSE 143", "MATH 125"], [], 10),
                 _q("SP2027", ["CSE 311"], [], 4), _q("AU2027", ["CSE 332"], [], 4),
                 _q("WI2028", [], [], 0), _q("SP2028", [], [], 0), _q("AU2028", ["CSE 421"], [], 3)]),
    True: (60, [_q("AU2026", ["CSE 142", "MATH 124"], ["A&H"], 14),
                _q("WI2027", ["CSE 143", "MATH 125"], ["A&H"], 15),
                _q("SP2027", ["CSE 311"], ["DIV", E], 14), _q("AU2027", ["CSE 332"], [E, E], 14),
                _q("WI2028", [], [], 0), _q("SP2028", [], [], 0), _q("AU2028", ["CSE 421"], [], 3)]),
}


@pytest.mark.parametrize("gen_ed", [False, True], ids=["MINI", "MINI_GE"])
def test_ac8_mini_plan_bodies_unchanged(tmp_path, gen_ed):
    c = client_for(write(tmp_path, _mini(gen_ed)))
    total, qs = MINI_EXPECTED[gen_ed]
    assert c.post("/plan", json=BODY).json() == {
        "feasible": True,
        "plan": {"degree_name": "Mini CS", "quarters": qs, "ignored_completed": [],
                 "total_credits": total}}
    assert c.get("/starting-points").json() == {"starting_points": []}


# ---------------------------------------------------------------- AC-5, AC-6 (real data)

def test_ac5_real_default_through_api(real):
    j = real.post("/plan", json={"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}).json()
    assert j["feasible"] is True
    assert j["plan"]["total_credits"] == 180
    assert j["starting_points"] == [state("programming", "CSE 121", True)]


@pytest.mark.parametrize("name", list(PRECHANGE))
def test_ac6_cse123_body_has_the_pre_change_plan(real, name):
    case = PRECHANGE[name]
    body = dict(case["args"], starting_points={"programming": "CSE 123"})
    j = real.post("/plan", json=body).json()
    if "plan" in case:
        assert j["feasible"] is True and j["plan"] == case["plan"]
    else:
        assert j["feasible"] is False
        assert j["unscheduled"] == case["unscheduled"]
        assert j["unscheduled_slots"] == case["unscheduled_slots"]


# ---------------------------------------------------------------- AC-11

def test_ac11_course_detail_recommended(real):
    j = real.get("/courses/CSE%20123").json()
    assert j["recommended"] == [["CSE 122"]]
    assert set(j) == {"id", "title", "credits", "prereqs", "offered", "gen_ed", "unlocks", "recommended"}
    assert real.get("/courses/CSE%20332").json()["recommended"] == []


@pytest.mark.parametrize("cid", sorted(REAL_RECOMMENDED))
def test_ac11_all_recommended_groups_are_exposed(real, cid):
    assert real.get("/courses/" + quote(cid)).json()["recommended"] == REAL_RECOMMENDED[cid]


def test_ac11_start_catalog_detail(start):
    assert start.get("/courses/P%20102").json() == {
        "id": "P 102", "title": "Title P 102", "credits": 4, "prereqs": [],
        "offered": ["AU", "WI", "SP", "SU"], "gen_ed": [], "unlocks": [],
        "recommended": [["P 101"]]}
