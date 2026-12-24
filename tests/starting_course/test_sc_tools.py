"""Tool behavior for specs/starting-course.md (AC-11, 12, 13, 19, 20, 22)."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.planner import load_catalog
from advisor.tools import Toolbox
from real_catalog import cs_course_ids, real_data
from sc_helpers import (BAD_STARTING_POINTS, REAL_PATH, REAL_RECOMMENDED, REAL_STARTING_POINTS,
                        START_POINT, course, plain_data, start_data, state, two_point_data,
                        without_facts, write)

PLAN = {"start": "AU2026", "graduate_by": "AU2028"}
REAL_PLAN = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
COURSES = real_data()["courses"]


@pytest.fixture(scope="module")
def tb():
    return Toolbox()


@pytest.fixture
def start_path(tmp_path):
    return write(tmp_path, start_data())


@pytest.fixture
def start(start_path):
    return Toolbox(catalog_path=start_path)


@pytest.fixture
def plain(tmp_path):
    return Toolbox(catalog_path=write(tmp_path, plain_data(), "plain.json"))


def tool_input(inp):
    """make_plan needs total_credits_earned (specs/total-credits.md); null unless given."""
    return {"total_credits_earned": None, **inp}


def ok(t, name, inp):
    if name == "make_plan":
        inp = tool_input(inp)
    before = copy.deepcopy(inp)
    res = t.run(name, inp)
    assert res.ok is True, res.content
    assert inp == before
    json.dumps(res.content, allow_nan=False)
    return res.content


def invalid(t, inp):
    res = t.run("make_plan", tool_input(inp))
    assert res.ok is False, res.content
    assert set(res.content) == {"error", "message"}
    assert res.content["error"] == "invalid_input", res.content


def schema(t, name):
    return {s["name"]: s for s in t.schemas()}[name]


# ---------------------------------------------------------------- AC-11

def test_ac11_get_course_recommended(tb):
    api = TestClient(create_app(REAL_PATH))
    for cid, expected in (("CSE 123", [["CSE 122"]]), ("CSE 332", []),
                          ("CSE 447", [["MATH 208"], ["CSE 446"]])):
        c = ok(tb, "get_course", {"course_id": cid})
        assert c["recommended"] == expected
        assert c["recommended"] == api.get(f"/courses/{cid}").json()["recommended"]
        keys = {"id", "title", "credits", "prereqs", "offered", "offered_verified",
                "gen_ed", "unlocks", "description", "source", "recommended"}
        # get_course has `overlaps` and `credit_note` only for a course that overlaps one. Among the courses CS had,
        # that is CSE 123 (with CSE 143); HCDE's new courses may overlap the others.
        others = set(COURSES[cid].get("overlaps", [])) | {
            x for x, v in COURSES.items() if cid in v.get("overlaps", [])}
        old = set(cs_course_ids())
        assert sorted(others & old) == (["CSE 143"] if cid == "CSE 123" else [])
        assert set(c) == (keys | {"overlaps", "credit_note"} if others else keys)
        assert c.get("overlaps", []) == sorted(others)


def test_ac22_get_course_result_is_isolated(tb):
    a = ok(tb, "get_course", {"course_id": "CSE 478"})
    a["recommended"][0].append("zzz")
    a["recommended"].clear()
    assert ok(tb, "get_course", {"course_id": "CSE 478"})["recommended"] == [["CSE 312"], ["MATH 208"]]


# ---------------------------------------------------------------- AC-12

def titled(*ids):
    return [{"id": c, "title": COURSES[c]["title"]} for c in ids]


def unlocked_by(cid):
    return sorted(c for c, v in COURSES.items() if any(cid in g for g in v["prereqs"]))


# specs/major-choice.md: `unlocks` has only the courses the major uses; the ids of the rest are in
# `other_unlocks`.
def check_unlocks(j, cid):
    used = set(cs_course_ids())
    full = unlocked_by(cid)
    assert j["unlocks"] == titled(*[c for c in full if c in used])
    assert j.get("other_unlocks", []) == [c for c in full if c not in used]


def test_ac12_cse121(tb):
    j = ok(tb, "get_unlocks", {"course_id": "CSE 121"})
    assert set(j) - {"other_unlocks", "note"} == {"id", "unlocks", "recommended_for"}
    assert j["recommended_for"] == titled("CSE 122")
    check_unlocks(j, "CSE 121")


def test_ac12_cse332_has_none(tb):
    j = ok(tb, "get_unlocks", {"course_id": "CSE 332"})
    assert j["recommended_for"] == []
    check_unlocks(j, "CSE 332")


@pytest.mark.parametrize("cid", ["CSE 121", "CSE 122", "CSE 312", "CSE 446", "CSE 451",
                                 "CSE 452", "MATH 208", "CSE 123"])
def test_ac12_recommended_for_on_real_data(tb, cid):
    expected = sorted(c for c, groups in REAL_RECOMMENDED.items()
                      if any(cid in g for g in groups) and c not in unlocked_by(cid))
    assert ok(tb, "get_unlocks", {"course_id": cid})["recommended_for"] == titled(*expected)


def test_ac12_sorted_and_unlocked_courses_left_out(tmp_path):
    d = {"courses": {
        "A 100": course(),
        "D 100": course(recommended=[["A 100"]]),
        "B 100": course(recommended=[["E 100"], ["A 100", "E 100"]]),
        "C 100": course(prereqs=[["A 100"]], recommended=[["A 100"]]),
        "E 100": course()},
        "degree": {"name": "R", "requirements": [{"type": "all_of", "courses": ["C 100"]}]}}
    j = ok(Toolbox(catalog_path=write(tmp_path, d)), "get_unlocks", {"course_id": "a100"})
    assert j.pop("other_unlocks", []) == []  # specs/major-choice.md
    assert j == {"id": "A 100", "unlocks": [{"id": "C 100", "title": "T"}],
                 "recommended_for": [{"id": "B 100", "title": "T"}, {"id": "D 100", "title": "T"}]}


# ---------------------------------------------------------------- AC-13: values

@pytest.mark.parametrize("value", ["cse122", "CSE-122", "  cse   122 ", "CSE 122"])
def test_ac13_lenient_values(tb, value):
    got = ok(tb, "make_plan", dict(REAL_PLAN, starting_points={"programming": value}))
    ref = ok(tb, "make_plan", dict(REAL_PLAN, starting_points={"programming": "CSE 122"}))
    assert got == ref
    assert got["starting_points"] == [state("programming", "CSE 122", False)]
    courses = [c for q in got["plan"]["quarters"] for c in q["courses"]]
    assert "CSE 122" in got["plan"]["quarters"][0]["courses"]
    assert "CSE 121" not in courses and "CSE 123" in courses


def test_ac13_tool_equals_api(start, start_path):
    api = TestClient(create_app(start_path))
    for body in (PLAN, dict(PLAN, starting_points={"prog": "P 102"}),
                 {"start": "AU2026", "graduate_by": "SP2027"},
                 dict(PLAN, completed=["P 110"])):
        got = ok(start, "make_plan", copy.deepcopy(body))
        assert without_facts(got) == api.post("/plan", json=body).json()


def test_ac10_tool_result_has_the_key(start):
    assert ok(start, "make_plan", dict(PLAN))["starting_points"] == [state("prog", "P 101", True)]
    j = ok(start, "make_plan", {"start": "AU2026", "graduate_by": "SP2027"})
    assert j["feasible"] is False
    assert j["starting_points"] == [state("prog", "P 101", True)]
    assert ok(start, "make_plan", dict(PLAN, starting_points={"prog": "p103"}))["starting_points"] == [
        state("prog", "P 103", False)]


def test_ac8_tool_content_without_points_has_no_key(plain):
    assert set(ok(plain, "make_plan", dict(PLAN))) == {"feasible", "plan", "facts", "notes"}


@pytest.mark.parametrize("bad", BAD_STARTING_POINTS + [5, True, {"prog": ["P 101"]}], ids=repr)
def test_ac19_invalid_input(start, bad):
    invalid(start, dict(PLAN, starting_points=bad))


def test_ac19_mapping_on_catalog_without_points(plain):
    invalid(plain, dict(PLAN, starting_points={"prog": "P 101"}))


@pytest.mark.parametrize("empty", [None, {}])
def test_ac20_null_and_empty_equal_omitted(start, empty):
    assert ok(start, "make_plan", dict(PLAN, starting_points=empty)) == ok(start, "make_plan", dict(PLAN))


@pytest.mark.parametrize("empty", [None, {}], ids=["null", "empty"])
def test_ac20_null_and_empty_on_catalog_without_points(plain, empty):
    got = ok(plain, "make_plan", dict(PLAN, starting_points=empty))
    assert got == ok(plain, "make_plan", dict(PLAN))
    assert set(got) == {"feasible", "plan", "facts", "notes"}


# ---------------------------------------------------------------- schemas

def test_ac13_descriptions_recommended(tb):
    assert "recommend" in schema(tb, "get_course")["description"].lower()
    d = schema(tb, "get_unlocks")["description"]
    assert "recommended_for" in d
    low = " ".join(d.lower().split())
    assert any("requir" in s and any(n in s for n in ("not ", "n't", "never"))
               and "recommend" in s for s in low.split(". ")), d


def test_ac13_make_plan_description_real(tb):
    d = schema(tb, "make_plan")["description"]
    for text in ("starting_points", "programming", "CSE 121", "CSE 122", "CSE 123",
                 "New to programming", "Some experience", "A lot of experience", "AU2026"):
        assert text in d, text
    assert "default" in d.lower()


def test_ac13_make_plan_description_comes_from_the_loaded_catalog(tmp_path):
    d = two_point_data()
    d["degree"]["starting_points"][0]["default"] = "P 102"
    text = schema(Toolbox(catalog_path=write(tmp_path, d)), "make_plan")["description"]
    for t in ("prog", "lang", "P 101", "P 102", "P 103", "Q 101", "Q 102",
              "Beginner label", "Middle label", "Expert label", "Lots"):
        assert t in text, t
    assert "default" in text.lower()
    assert "CSE 12" not in text and "programming" not in text


def test_ac13_schema_property_is_object_of_strings_or_null(tb):
    s = schema(tb, "make_plan")["input_schema"]
    assert "starting_points" not in s["required"]
    p = s["properties"]["starting_points"]
    if "type" in p:
        assert sorted(p["type"]) == ["null", "object"]
        obj = p
    else:
        assert len(p["anyOf"]) == 2
        assert sorted(b["type"] for b in p["anyOf"]) == ["null", "object"]
        obj = next(b for b in p["anyOf"] if b["type"] == "object")
    add = obj.get("additionalProperties")
    if add is not None and add is not False:
        assert add == {"type": "string"}
    else:  # or each id listed explicitly
        assert set(obj["properties"]) == {"programming"}
        assert obj["properties"]["programming"]["type"] == "string"


def test_ac8_no_property_or_text_without_starting_points(plain):
    s = schema(plain, "make_plan")
    assert set(s["input_schema"]["properties"]) == {
        "start", "graduate_by", "completed", "max_credits", "include_summer", "area_credits",
        "other_credits", "total_credits_earned"}
    assert "starting_points" not in json.dumps(s)


def test_ac22_schemas_are_fresh(start):
    base = copy.deepcopy(start.schemas())
    s = start.schemas()
    s[2]["input_schema"]["properties"]["starting_points"].clear()
    s[2]["description"] = ""
    assert start.schemas() == base


# ---------------------------------------------------------------- Toolbox.starting_points()

def test_ac15_toolbox_starting_points(tb, start, plain, start_path):
    assert tb.starting_points() == REAL_STARTING_POINTS
    assert start.starting_points() == [START_POINT] == load_catalog(start_path).starting_points
    assert plain.starting_points() == []


def test_ac22_toolbox_starting_points_is_isolated(start):
    a = start.starting_points()
    a[0]["options"].clear()
    a.clear()
    assert start.starting_points() == [START_POINT]


# ---------------------------------------------------------------- AC-26

@pytest.mark.parametrize("first", ["CSE 121", "CSE 122"])
def test_ac26_heavier_quarters_make_the_real_plan_fit(tb, first):
    base = {"start": "AU2026", "graduate_by": "SP2030", "starting_points": {"programming": first}}
    default = ok(tb, "make_plan", copy.deepcopy(base))
    assert default["feasible"] is False
    assert default["starting_points"] == [state("programming", first, False)]

    heavier = ok(tb, "make_plan", dict(base, max_credits=18))
    assert heavier["feasible"] is True
    assert heavier["starting_points"] == [state("programming", first, False)]
    quarters_ = heavier["plan"]["quarters"]
    assert quarters_ and first in quarters_[0]["courses"]
    for q in quarters_:
        assert not q["term"].startswith("SU"), q
        assert sum(COURSES[c]["credits"] for c in q["courses"]) <= 18, q
