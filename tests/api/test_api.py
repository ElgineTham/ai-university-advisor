"""Black-box tests for specs/planner-api.md. Test names carry the AC id."""
import copy
import importlib
import sys

import pytest

from advisor.planner import InfeasiblePlanError, InputError, load_catalog, make_plan

from conftest import C3, MINI_DATA, PRE4, REAL_PATH, make_client, write_catalog
from real_catalog import cs_course_ids, real_data

BASE = {"start": "AU2026", "graduate_by": "AU2028"}


def real_course_count():
    """Every course in the data folder: CS's 103 (still all there) and HCDE's."""
    data = real_data()
    assert len(cs_course_ids(data)) == 103
    return len(data["courses"])


def body_with(**kw):
    d = dict(BASE)
    d.update(kw)
    return d


def assert_err(r, status, code):
    assert r.status_code == status
    b = r.json()
    assert set(b.keys()) == {"error", "message"}
    assert b["error"] == code
    assert isinstance(b["message"], str) and b["message"]
    return b


# ---------------- AC-1..AC-6 ----------------
def test_ac01_health(mini):
    r = mini.get("/health")
    assert r.status_code == 200
    # specs/major-choice.md: /health also lists the major ids.
    assert r.json() == {"status": "ok", "degree_name": "Mini CS", "course_count": 8,
                        "majors": ["cs"]}


def test_ac02_courses_list(mini):
    r = mini.get("/courses")
    assert r.status_code == 200
    courses = r.json()["courses"]
    assert set(r.json().keys()) == {"courses"}
    assert [c["id"] for c in courses] == ["CSE 142", "CSE 143", "CSE 311", "CSE 332", "CSE 344", "CSE 421", "MATH 124", "MATH 125"]
    for c in courses:
        assert set(c.keys()) == {"id", "title", "credits"}
    assert {"id": "CSE 143", "title": "Intro II", "credits": 5} in courses


def test_ac03_course_detail(mini):
    r = mini.get("/courses/CSE%20143")
    assert r.status_code == 200
    assert r.json() == {"id": "CSE 143", "title": "Intro II", "credits": 5, "prereqs": [["CSE 142"]],
                        "offered": ["AU", "WI", "SP", "SU"], "gen_ed": [], "unlocks": ["CSE 311", "CSE 344"],
                        "recommended": []}


def test_ac04_course_detail_other(mini):
    j = mini.get("/courses/CSE%20421").json()
    assert j["prereqs"] == [["CSE 332"]]
    assert j["offered"] == ["AU"]
    assert j["unlocks"] == []
    j = mini.get("/courses/CSE%20311").json()
    assert j["prereqs"] == [["CSE 143"], ["MATH 125"]]
    j = mini.get("/courses/CSE%20142").json()
    assert j["prereqs"] == []


def test_ac05_offered_fixed_order(tmp_path):
    d = copy.deepcopy(MINI_DATA)
    d["courses"]["CSE 142"]["offered"] = ["SU", "SP", "AU"]
    c = make_client(write_catalog(tmp_path, d))
    assert c.get("/courses/CSE%20142").json()["offered"] == ["AU", "SP", "SU"]


def test_ac06_gen_ed(mini_ge):
    assert mini_ge.get("/courses/CSE%20142").json()["gen_ed"] == ["NSc", "A&H"]


# ---------------- AC-7..AC-12 ----------------
def test_ac07_plan_passthrough(mini, mini_path):
    r = mini.post("/plan", json=BASE)
    assert r.status_code == 200
    j = r.json()
    assert j["feasible"] is True
    assert j["plan"] == make_plan(load_catalog(mini_path), "AU2026", "AU2028").to_dict()
    assert j["plan"]["degree_name"] == "Mini CS"
    assert j["plan"]["total_credits"] == 30
    assert j["plan"]["quarters"][0] == {"term": "AU2026", "courses": ["CSE 142", "MATH 124"], "slots": [], "credits": 9}


def test_ac08_plan_pre4(mini):
    r = mini.post("/plan", json={"start": "WI2027", "graduate_by": "AU2028", "completed": PRE4})
    assert r.status_code == 200
    assert r.json()["plan"] == {
        "degree_name": "Mini CS",
        "quarters": [
            {"term": "WI2027", "courses": ["CSE 311"], "slots": [], "credits": 4},
            {"term": "SP2027", "courses": ["CSE 332"], "slots": [], "credits": 4},
            {"term": "AU2027", "courses": ["CSE 421"], "slots": [], "credits": 3},
        ],
        "ignored_completed": [],
        "total_credits": 11,
    }


def test_ac09_optional_fields(mini):
    r = mini.post("/plan", json=body_with(completed=["CSE 142"], max_credits=5))
    assert r.status_code == 200
    got = [(q["term"], q["courses"], q["credits"]) for q in r.json()["plan"]["quarters"]]
    assert got == [("AU2026", ["MATH 124"], 5), ("WI2027", ["CSE 143"], 5), ("SP2027", ["MATH 125"], 5),
                   ("AU2027", ["CSE 311"], 4), ("WI2028", ["CSE 332"], 4), ("SP2028", [], 0), ("AU2028", ["CSE 421"], 3)]


def test_ac09_include_summer_accepted(mini):
    r = mini.post("/plan", json={"start": "SU2027", "graduate_by": "SU2027", "include_summer": True,
                                 "completed": ["CSE 311", "CSE 332", "CSE 344"]})
    assert r.status_code == 200


def test_ac10_gen_ed_plan(mini_ge):
    r = mini_ge.post("/plan", json=BASE)
    assert r.status_code == 200
    j = r.json()
    assert j["feasible"] is True
    assert j["plan"]["total_credits"] == 60
    assert j["plan"]["quarters"][0] == {"term": "AU2026", "courses": ["CSE 142", "MATH 124"], "slots": ["A&H"], "credits": 14}
    assert j["plan"]["quarters"][2]["slots"] == ["DIV", "ELECTIVE"]


def test_ac11_completed_credits_passthrough(mini_ge, mini_ge_path):
    cat = load_catalog(mini_ge_path)
    r = mini_ge.post("/plan", json=body_with(completed_credits={"TOTAL": 100}))
    assert r.status_code == 200
    expected = make_plan(cat, "AU2026", "AU2028", completed_credits={"TOTAL": 100}).to_dict()
    assert r.json()["plan"] == expected
    r_null = mini_ge.post("/plan", json=body_with(completed_credits=None))
    r_omit = mini_ge.post("/plan", json=BASE)
    assert r_null.status_code == 200
    assert r_null.json()["plan"] == r_omit.json()["plan"]


def test_ac12_normalization_and_ignored(mini):
    r = mini.post("/plan", json=body_with(completed=["  cse   142 ", "ENGL 131"]))
    assert r.status_code == 200
    p = r.json()["plan"]
    assert p["ignored_completed"] == ["ENGL 131"]
    assert p["quarters"][0]["courses"] == ["CSE 143", "MATH 124"]
    r = mini.get("/courses/%20cse%20%20143%20")
    assert r.status_code == 200
    assert r.json()["id"] == "CSE 143"


# ---------------- AC-13..AC-18 ----------------
def test_ac13_infeasible_is_200(mini):
    r = mini.post("/plan", json={"start": "AU2026", "graduate_by": "SP2028"})
    assert r.status_code == 200
    j = r.json()
    assert set(j.keys()) == {"feasible", "message", "unscheduled", "unscheduled_slots"}
    assert j["feasible"] is False
    assert isinstance(j["message"], str) and j["message"]
    assert j["unscheduled"] == ["CSE 421"]
    assert j["unscheduled_slots"] == []


def test_ac14_infeasible_slots(mini_ge):
    r = mini_ge.post("/plan", json={"start": "AU2026", "graduate_by": "AU2026", "completed": C3})
    assert r.status_code == 200
    j = r.json()
    assert j["feasible"] is False
    assert j["unscheduled"] == []
    assert j["unscheduled_slots"] == ["A&H", "DIV", "ELECTIVE", "ELECTIVE", "ELECTIVE", "ELECTIVE", "ELECTIVE"]


def test_ac15_real_data():
    c = make_client(REAL_PATH)
    assert c.get("/health").json()["course_count"] == real_course_count()
    r = c.get("/courses/CSE%20332")
    assert r.status_code == 200 and r.json()["id"] == "CSE 332"
    r = c.post("/plan", json={"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18})
    assert r.status_code == 200
    j = r.json()
    assert j["feasible"] is True
    assert j["plan"]["total_credits"] >= 180


@pytest.fixture
def restore_api():
    yield
    import advisor.api as api
    importlib.reload(api)


def test_ac16_module_app_real_catalog(monkeypatch, tmp_path, restore_api):
    from fastapi.testclient import TestClient
    monkeypatch.delenv("ADVISOR_CATALOG", raising=False)
    monkeypatch.chdir(tmp_path)
    import advisor.api as api
    api = importlib.reload(api)
    r = TestClient(api.app).get("/health")
    assert r.status_code == 200
    assert r.json()["course_count"] == real_course_count()


def test_ac16_empty_env_falls_back(monkeypatch, tmp_path, restore_api):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("ADVISOR_CATALOG", "")
    monkeypatch.chdir(tmp_path)
    import advisor.api as api
    api = importlib.reload(api)
    assert TestClient(api.app).get("/health").json()["course_count"] == real_course_count()


def test_ac17_env_catalog(monkeypatch, mini_path, restore_api):
    from fastapi.testclient import TestClient
    monkeypatch.setenv("ADVISOR_CATALOG", str(mini_path))
    import advisor.api as api
    api = importlib.reload(api)
    assert TestClient(api.app).get("/health").json()["course_count"] == 8


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_ac18_cors_preflight(mini, origin):
    r = mini.options("/plan", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                       "Access-Control-Request-Headers": "content-type"})
    assert r.headers.get("access-control-allow-origin") == origin


def test_ac18_cors_simple_get(mini):
    r = mini.get("/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_ac18_cors_other_origin_denied(mini):
    r = mini.get("/health", headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers
    r = mini.options("/plan", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


# ---------------- AC-19..AC-23 ----------------
def test_ac19_unknown_course(mini):
    r = mini.get("/courses/CSE%20999")
    assert r.status_code == 404
    assert r.json() == {"error": "unknown_course", "message": "unknown course: 'CSE 999'"}
    r = mini.get("/courses/cse%20999")
    assert r.status_code == 404
    assert r.json() == {"error": "unknown_course", "message": "unknown course: 'CSE 999'"}
    r = mini.get("/courses/CSE332")
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_course"


BAD_BODIES = [
    ("missing_start", {"graduate_by": "AU2028"}),
    ("missing_grad", {"start": "AU2026"}),
    ("empty_obj", {}),
    ("array", []),
    ("start_int", body_with(start=2026)),
    ("completed_str", body_with(completed="CSE 142")),
    ("completed_mixed", body_with(completed=["CSE 142", 5])),
    ("mc_str", body_with(max_credits="15")),
    ("mc_float", body_with(max_credits=15.5)),
    ("mc_float_int", body_with(max_credits=15.0)),
    ("mc_bool", body_with(max_credits=True)),
    ("summer_int", body_with(include_summer=1)),
    ("summer_str", body_with(include_summer="true")),
    ("cc_list", body_with(completed_credits=[])),
    ("cc_str", body_with(completed_credits={"TOTAL": "5"})),
    ("cc_float", body_with(completed_credits={"TOTAL": 5.0})),
    ("cc_bool", body_with(completed_credits={"TOTAL": True})),
    ("unknown_field", body_with(foo=1)),
]


@pytest.mark.parametrize("name,body", BAD_BODIES, ids=[b[0] for b in BAD_BODIES])
def test_ac20_invalid_bodies(mini, name, body):
    assert_err(mini.post("/plan", json=body), 422, "invalid_input")


def test_ac20_non_json(mini):
    r = mini.post("/plan", content=b"not json", headers={"content-type": "application/json"})
    assert_err(r, 422, "invalid_input")


def test_ac20_no_body(mini):
    assert_err(mini.post("/plan"), 422, "invalid_input")


INPUT_ERR_CASES = [
    ("bad_start", "mini", {"start": "FA2026", "graduate_by": "AU2028"}),
    ("reversed", "mini", {"start": "SP2027", "graduate_by": "WI2027"}),
    ("mc0", "mini", body_with(max_credits=0)),
    ("mc21", "mini", body_with(max_credits=21)),
    ("summer_no_flag", "mini", {"start": "SU2027", "graduate_by": "AU2028"}),
    ("cc_unknown_key", "ge", body_with(completed_credits={"XYZ": 5})),
    ("cc_no_gen_ed", "mini", body_with(completed_credits={"TOTAL": 5})),
    ("window25", "mini", {"start": "AU2026", "graduate_by": "AU2034"}),
]


@pytest.mark.parametrize("name,which,body", INPUT_ERR_CASES, ids=[c[0] for c in INPUT_ERR_CASES])
def test_ac21_planner_input_errors(mini, mini_path, mini_ge, mini_ge_path, name, which, body):
    client, path = (mini, mini_path) if which == "mini" else (mini_ge, mini_ge_path)
    kwargs = {k: v for k, v in body.items() if k not in ("start", "graduate_by")}
    with pytest.raises(InputError) as ei:
        make_plan(load_catalog(path), body["start"], body["graduate_by"], **kwargs)
    r = client.post("/plan", json=body)
    b = assert_err(r, 422, "invalid_input")
    assert b["message"] == str(ei.value)


def test_ac22_missing_file(tmp_path):
    from advisor.api import create_app
    with pytest.raises(FileNotFoundError):
        create_app(tmp_path / "nope.json")


def test_ac22_bad_json(tmp_path):
    from advisor.api import create_app
    from advisor.planner import CatalogError
    p = tmp_path / "bad.json"
    p.write_text("{not json")
    with pytest.raises(CatalogError):
        create_app(p)


def test_ac22_bad_prereq(tmp_path):
    from advisor.api import create_app
    from advisor.planner import CatalogError
    d = copy.deepcopy(MINI_DATA)
    d["courses"]["CSE 143"]["prereqs"] = [["CSE 999"]]
    with pytest.raises(CatalogError):
        create_app(write_catalog(tmp_path, d))


def test_ac23_no_500s(mini):
    paths = ["/courses/CSE%20999", "/courses/cse%20999", "/courses/CSE332"]
    for p in paths:
        assert mini.get(p).status_code < 500
    for _, body in BAD_BODIES:
        assert mini.post("/plan", json=body).status_code < 500
    for _, _, body in INPUT_ERR_CASES:
        assert mini.post("/plan", json=body).status_code < 500
    assert mini.post("/plan", content=b"not json", headers={"content-type": "application/json"}).status_code < 500
    assert mini.post("/plan").status_code < 500


# ---------------- AC-24..AC-30 ----------------
def test_ac24_max_credits_bounds(mini):
    assert mini.post("/plan", json=body_with(max_credits=20)).status_code == 200
    r = mini.post("/plan", json=body_with(max_credits=1))
    assert r.status_code == 200
    assert r.json()["feasible"] is False
    assert mini.post("/plan", json=body_with(max_credits=0)).status_code == 422
    assert mini.post("/plan", json=body_with(max_credits=21)).status_code == 422


def test_ac25_start_equals_graduate(mini):
    r = mini.post("/plan", json={"start": "AU2026", "graduate_by": "AU2026", "completed": C3})
    assert r.status_code == 200
    j = r.json()
    assert j["feasible"] is True
    assert j["plan"]["quarters"] == []
    assert j["plan"]["total_credits"] == 0


def test_ac26_window_boundary(mini):
    assert mini.post("/plan", json={"start": "AU2026", "graduate_by": "SP2034"}).status_code == 200
    assert mini.post("/plan", json={"start": "AU2026", "graduate_by": "AU2034"}).status_code == 422


def test_ac27_empty_and_duplicates(mini, mini_ge):
    base = mini.post("/plan", json=BASE).json()
    r = mini.post("/plan", json=body_with(completed=[]))
    assert r.status_code == 200 and r.json() == base
    base_ge = mini_ge.post("/plan", json=BASE).json()
    r = mini_ge.post("/plan", json=body_with(completed_credits={}))
    assert r.status_code == 200 and r.json() == base_ge
    r = mini.post("/plan", json=body_with(completed=["CSE 142", "CSE 142", " cse 142"]))
    assert r.status_code == 200
    assert r.json()["plan"]["quarters"][0]["courses"] == ["CSE 143", "MATH 124"]


def test_ac28_unicode_and_odd(mini):
    r = mini.post("/plan", json=body_with(completed=["CSÉ 142", ""]))
    assert r.status_code == 200
    ign = r.json()["plan"]["ignored_completed"]
    assert "CSÉ 142" in ign and "" in ign
    r = mini.get("/courses/%F0%9F%98%80")
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_course"


def test_ac29_stateless(mini_path, mini):
    req = body_with()
    r1 = mini.post("/plan", json=body_with(completed=PRE4))
    assert r1.status_code == 200
    second = mini.post("/plan", json=req)
    fresh = make_client(mini_path).post("/plan", json=req)
    assert second.status_code == 200
    assert second.json() == fresh.json()
    assert mini.post("/plan", json=req).json() == second.json()


def test_ac30_catalog_not_mutated(mini):
    h0, c0 = mini.get("/health").json(), mini.get("/courses").json()
    d0 = mini.get("/courses/CSE%20311").json()
    for _ in range(3):
        mini.post("/plan", json=body_with(completed=PRE4))
        mini.post("/plan", json={"start": "AU2026", "graduate_by": "SP2028"})
        mini.post("/plan", json=body_with(max_credits=0))
        mini.get("/courses/CSE%20143")
        mini.get("/courses/CSE%20999")
    assert mini.get("/health").json() == h0
    assert mini.get("/courses").json() == c0
    assert mini.get("/courses/CSE%20311").json() == d0
