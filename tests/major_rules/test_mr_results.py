"""Section 5: to_dict, POST /plan, the make_plan and get_course tools (AC-10, AC-11, AC-13)."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.planner import load_catalog, make_plan
from advisor.tools import Toolbox
from mr_helpers import (QUESTION, admission, all_of, c, data, major_data, n_of, plan, und_path,
                        write)

LABELS = ["Already in the major", "Undeclared engineer", "Other UW student"]
BODY = {"start": "AU2026", "graduate_by": "AU2029", "max_credits": 5}
PLAIN_KEYS = {"degree_name", "quarters", "ignored_completed", "total_credits"}


def everything_data():
    """Overlap, admission and suggested all at once."""
    courses = {"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"]),
               "ELE 200": c(), "ELE 201": c(),
               "OLD 100": c(overlaps=["MAJ 301"])}
    return major_data(courses,
                      [all_of("MAJ 301"), n_of(1, "ELE 200", "ELE 201", suggested=["ELE 201"])],
                      adm=admission(und_path(all_of("PRE 101"))))


def plain_data():
    return data({"A 100": c(), "B 100": c()}, [all_of("A 100", "B 100")])


def overlap_data():
    return data({"A 100": c(overlaps=["B 100"]), "B 100": c()}, [all_of("A 100", "B 100")])


def suggested_data():
    return data({"A 100": c(), "B 100": c()}, [n_of(1, "A 100", "B 100", suggested=["B 100"])])


@pytest.fixture
def path(tmp_path):
    return write(tmp_path, everything_data())


@pytest.fixture
def client(path):
    return TestClient(create_app(path), raise_server_exceptions=False)


def box(tmp_path, content):
    return Toolbox(catalog_path=write(tmp_path, content, "tool.json"))


def run(tb, inp, ok=True):
    inp = {"total_credits_earned": None, **inp}
    before = copy.deepcopy(inp)
    res = tb.run("make_plan", inp)
    assert res.ok is ok, res.content
    assert inp == before
    json.dumps(res.content, allow_nan=False)
    return res.content


def make_plan_schema(tb):
    return next(s for s in tb.schemas() if s["name"] == "make_plan")


# ---------------------------------------------------------------- to_dict

def test_contract_to_dict_has_the_three_new_keys(path):
    d = plan(load_catalog(path), completed=["OLD 100"]).to_dict()
    assert set(d) == PLAIN_KEYS | {"overlaps", "admission", "suggested"}
    assert d["overlaps"] == [{"course": "MAJ 301", "with": "OLD 100"}]
    assert d["admission"] == {"path": "und", "assumed": True, "opens": "AU2027"}
    assert d["suggested"] == ["ELE 201"]
    json.dumps(d)


def test_contract_to_dict_leaves_empty_keys_out(tmp_path):
    d = plan(load_catalog(write(tmp_path, plain_data()))).to_dict()
    assert set(d) == PLAIN_KEYS


def test_contract_to_dict_keeps_admission_with_null_opens(path):
    d = plan(load_catalog(path), admission="in").to_dict()
    assert d["admission"] == {"path": "in", "assumed": False, "opens": None}


# ---------------------------------------------------------------- AC-11, AC-13: API

def test_ac11_post_plan_without_admission_uses_the_default(client, path):
    r = client.post("/plan", json=BODY)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["feasible"] is True
    assert body["plan"]["admission"] == {"path": "und", "assumed": True, "opens": "AU2027"}
    assert body["plan"] == make_plan(load_catalog(path), "AU2026", "AU2029",
                                     max_credits=5).to_dict()


def test_ac11_null_is_the_same_as_omitted(client):
    a = client.post("/plan", json={**BODY, "admission": None})
    b = client.post("/plan", json=BODY)
    assert a.status_code == 200, a.text
    assert a.json() == b.json()


@pytest.mark.parametrize("chosen,opens", [("und", "AU2027"), ("in", None)])
def test_ac11_post_plan_with_admission(client, chosen, opens):
    r = client.post("/plan", json={**BODY, "admission": chosen})
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["admission"] == {"path": chosen, "assumed": False, "opens": opens}


@pytest.mark.parametrize("bad", ["nope", "", 5, True, ["und"], {"id": "und"}], ids=repr)
def test_ac13_api_rejects_a_bad_admission(client, bad):
    r = client.post("/plan", json={**BODY, "admission": bad})
    assert r.status_code == 422, r.text
    assert set(r.json()) == {"error", "message"}
    assert r.json()["error"] == "invalid_input" and r.json()["message"]


def test_ac13_api_admission_for_a_degree_without_it(tmp_path):
    client = TestClient(create_app(write(tmp_path, plain_data())))
    r = client.post("/plan", json={**BODY, "admission": "und"})
    assert (r.status_code, r.json()["error"]) == (422, "invalid_input")


def test_contract_course_endpoints_do_not_change(client):
    detail = client.get("/courses/MAJ%20301").json()
    assert set(detail) == {"id", "title", "credits", "prereqs", "offered", "gen_ed", "unlocks",
                           "recommended"}
    listed = client.get("/courses").json()["courses"]
    assert all(set(x) == {"id", "title", "credits"} for x in listed)


# ---------------------------------------------------------------- tool schema

def test_ac10_schema_requires_admission(tmp_path):
    schema = make_plan_schema(box(tmp_path, everything_data()))
    inp = schema["input_schema"]
    assert "admission" in inp["required"]
    prop = inp["properties"]["admission"]
    text = json.dumps(prop)
    for value in ('"in"', '"und"', '"oth"', "null"):
        assert value in text, (value, text)
    described = schema["description"] + " " + prop.get("description", "")
    assert QUESTION in described
    for label in LABELS:
        assert label in described


def test_ac10_schema_of_other_degrees_has_no_admission(tmp_path):
    plain = make_plan_schema(box(tmp_path, plain_data()))["input_schema"]
    assert "admission" not in plain["properties"]
    assert plain["required"] == ["start", "graduate_by", "total_credits_earned"]
    assert "admission" not in make_plan_schema(Toolbox())["input_schema"]["properties"]


# ---------------------------------------------------------------- AC-10: asking

def test_ac10_null_admission_only_asks(tmp_path):
    out = run(box(tmp_path, everything_data()), {**BODY, "admission": None})
    assert set(out) == {"ask_student"}
    text = out["ask_student"]
    positions = [text.index(QUESTION)] + [text.index(label) for label in LABELS]
    assert positions == sorted(positions), text


def test_ac10_missing_admission_is_invalid(tmp_path):
    out = run(box(tmp_path, everything_data()), BODY, ok=False)
    assert out["error"] == "invalid_input"


@pytest.mark.parametrize("bad", ["nope", "", 5, True, ["und"]], ids=repr)
def test_ac13_tool_rejects_a_bad_admission(tmp_path, bad):
    out = run(box(tmp_path, everything_data()), {**BODY, "admission": bad}, ok=False)
    assert set(out) == {"error", "message"} and out["error"] == "invalid_input"


@pytest.mark.parametrize("value", ["und", None])
def test_ac13_tool_admission_for_a_degree_without_it(tmp_path, value):
    out = run(box(tmp_path, plain_data()), {**BODY, "admission": value}, ok=False)
    assert out["error"] == "invalid_input"


# ---------------------------------------------------------------- AC-10: notes

def overlap_note(note):
    return note == ("Say that B 100 and A 100 overlap, that UW doesn't give full credit for both, "
                    "and to check with an adviser whether they need B 100.")


def admission_note(note):
    low = note.lower()
    return (("AU2027" in note or "Autumn 2027" in note) and "admitted" in low
            and "earliest" in low and "guarantee" in low)


def suggested_note(note):
    low = note.lower()
    return "suggest" in low and "other" in low


def test_ac10_no_new_note_for_a_plain_degree(tmp_path):
    assert run(box(tmp_path, plain_data()), BODY)["notes"] == []


def test_ac10_overlap_note(tmp_path):
    out = run(box(tmp_path, overlap_data()), BODY)
    assert out["plan"]["overlaps"] == [{"course": "B 100", "with": "A 100"}]
    (note,) = out["notes"]
    assert overlap_note(note), note


def test_ac10_overlap_notes_name_every_pair(tmp_path):
    content = data({"A 100": c(overlaps=["B 100"]), "B 100": c(),
                    "D 100": c(overlaps=["E 100"]), "E 100": c()},
                   [all_of("A 100", "B 100", "D 100", "E 100")])
    text = " ".join(run(box(tmp_path, content), BODY)["notes"])
    for cid in ("A 100", "B 100", "D 100", "E 100"):
        assert cid in text


def test_ac10_suggested_note(tmp_path):
    (note,) = run(box(tmp_path, suggested_data()), BODY)["notes"]
    assert suggested_note(note), note


def test_ac10_no_suggested_note_when_none_was_picked(tmp_path):
    # Compared with the same degree without the list, since other notes apply to completed courses.
    inp = {**BODY, "completed": ["A 100"]}
    without = data({"A 100": c(), "B 100": c()}, [n_of(1, "A 100", "B 100")])
    expected = run(box(tmp_path, without), inp)["notes"]
    out = run(box(tmp_path, suggested_data()), inp)
    assert "suggested" not in out["plan"]
    assert out["notes"] == expected


def test_ac10_admission_note(tmp_path):
    content = major_data({"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"])},
                         adm=admission(und_path(all_of("PRE 101"))))
    tb = box(tmp_path, content)
    (note,) = run(tb, {**BODY, "admission": "und"})["notes"]
    assert admission_note(note), note
    assert run(tb, {**BODY, "admission": "in"})["notes"] == []


def test_ac10_all_three_notes(tmp_path):
    content = everything_data()
    content["courses"]["OLD 100"].pop("overlaps")
    content["courses"]["A 100"] = c(overlaps=["B 100"])
    content["courses"]["B 100"] = c()
    content["degree"]["requirements"].append(all_of("A 100", "B 100"))
    notes = run(box(tmp_path, content), {**BODY, "admission": "und"})["notes"]
    assert len(notes) == 3, notes
    for check in (overlap_note, admission_note, suggested_note):
        assert len([n for n in notes if check(n)]) == 1, (check.__name__, notes)


def test_ac10_tool_plan_equals_the_api_plan(tmp_path, client):
    out = run(box(tmp_path, everything_data()), {**BODY, "admission": "und"})
    api = client.post("/plan", json={**BODY, "admission": "und"}).json()
    assert out["plan"] == api["plan"]


def test_ac10_lowest_limit_and_options_use_the_admission_path(tmp_path):
    """Undeclared: MAJ 301 and 302 both have to fit in AU2027, so 10 credits are needed."""
    content = major_data({"PRE 101": c(), "MAJ 301": c(majors_only=["hcde"]),
                          "MAJ 302": c(majors_only=["hcde"])},
                         [all_of("MAJ 301", "MAJ 302")],
                         adm=admission(und_path(all_of("PRE 101"))))
    tb = box(tmp_path, content)
    body = {"start": "AU2026", "graduate_by": "AU2027", "max_credits": 5}
    out = run(tb, {**body, "admission": "und"})
    assert out["feasible"] is False
    assert out["unscheduled"] == ["MAJ 302"]
    assert out["facts"]["lowest_credit_limit"]["without_summer"] == 10
    first = out["options"][0]
    assert (first["credit_limit"], first["include_summer"]) == (10, False)
    assert first["plan"]["admission"] == {"path": "und", "assumed": False, "opens": "AU2027"}
    admitted = run(tb, {**body, "admission": "in"})
    assert admitted["feasible"] is True
    assert admitted["facts"]["lowest_credit_limit"]["without_summer"] == 5


# ---------------------------------------------------------------- get_course

def get_course(tb, cid):
    res = tb.run("get_course", {"course_id": cid})
    assert res.ok is True, res.content
    return res.content


def test_contract_get_course_overlaps_sorted_and_both_ways(tmp_path):
    content = data({"A 100": c(), "B 100": c(overlaps=["D 100", "A 100"]), "D 100": c(),
                    "E 100": c(overlaps=["A 100"]), "F 100": c(overlaps=[])},
                   [all_of("A 100")])
    tb = box(tmp_path, content)
    assert get_course(tb, "A 100")["overlaps"] == ["B 100", "E 100"]
    assert get_course(tb, "B 100")["overlaps"] == ["A 100", "D 100"]
    assert get_course(tb, "D 100")["overlaps"] == ["B 100"]
    assert "overlaps" not in get_course(tb, "F 100")
