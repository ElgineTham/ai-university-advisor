"""make_plan: AC-7, 8, 9, 20, 27, plus defaults and validation parity with POST /plan."""
import copy

import pytest

from tools_helpers import call, expect_err, without_facts

BASE = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}


def api_plan(client, body):
    r = client.post("/plan", json=body)
    return r.status_code, r.json()


def tool_matches_api(tb, client, body, tool_body=None):
    status, api = api_plan(client, body)
    assert status == 200, api
    res = call(tb, "make_plan", copy.deepcopy(tool_body if tool_body is not None else body))
    assert res.ok is True, res.content
    assert without_facts(res.content) == api
    return res


def test_ac7_basic_plan_equals_api(tb, client):
    res = tool_matches_api(tb, client, BASE)
    assert res.content["feasible"] is True
    assert set(res.content) == {"feasible", "plan", "starting_points", "facts", "notes"}


def test_defaults_equal_api_defaults(tb, client):
    tool_matches_api(tb, client, {"start": "AU2026", "graduate_by": "SP2030"})


def test_explicit_defaults_equal_omitted(tb):
    a = call(tb, "make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18})
    b = call(tb, "make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
                               "completed": [], "include_summer": False,
                               "area_credits": None, "other_credits": None})
    assert a.content == b.content


def test_all_options_equal_api(tb, client):
    body = {"start": "WI2027", "graduate_by": "SP2030", "max_credits": 16,
            "include_summer": True, "completed": ["CSE 121", "MATH 124"]}
    status, api = api_plan(client, body)
    assert status == 200
    res = call(tb, "make_plan", copy.deepcopy(body))
    assert res.ok is True
    assert without_facts(res.content) == api


def test_include_summer_changes_result_like_api(tb, client):
    body = dict(BASE, include_summer=True)
    res = tool_matches_api(tb, client, body)
    terms = [q["term"] for q in res.content["plan"]["quarters"]]
    assert any(t.startswith("SU") for t in terms)


def test_ac8_completed_variants_resolved(tb, client):
    ref = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
           "completed": ["CSE 121", "CSE 122", "CSE 123"]}
    tool_body = dict(ref, completed=["cse121", "CSE 122", "cse-123"])
    res = tool_matches_api(tb, client, ref, tool_body)
    assert res.content["feasible"] is True
    assert res.content["plan"]["ignored_completed"] == []
    scheduled = [c for q in res.content["plan"]["quarters"] for c in q["courses"]]
    assert not {"CSE 121", "CSE 122", "CSE 123"} & set(scheduled)


def test_ac8_without_resolution_would_differ(tb, client):
    # Guard against a vacuous pass: raw lowercase entries are ignored by the API.
    raw = dict(BASE, completed=["cse121"])
    _, api_raw = api_plan(client, raw)
    assert api_raw["plan"]["ignored_completed"] == ["CSE121"]
    res = call(tb, "make_plan", raw)
    assert res.content["plan"]["ignored_completed"] == []


def test_ac8_unmatched_entry_in_ignored_completed(tb, client):
    body = dict(BASE, completed=["NOTACOURSE 1"])
    res = tool_matches_api(tb, client, body)
    assert res.content["plan"]["ignored_completed"] == ["NOTACOURSE 1"]


def test_ac8_unmatched_entries_passed_through_unchanged(tb, client):
    long = "X" * 25
    body = dict(BASE, completed=["notacourse 1", long, "CSE 121"])
    res = tool_matches_api(tb, client, body)
    ign = res.content["plan"]["ignored_completed"]
    assert "notacourse 1" in ign or "NOTACOURSE 1" in ign  # whatever the planner reports for it
    assert long in ign


def test_ac8_mixed_matched_and_unmatched(tb, client):
    tool_body = dict(BASE, completed=["cse 121", "bogus 9"])
    ref = dict(BASE, completed=["CSE 121", "bogus 9"])
    res = tool_matches_api(tb, client, ref, tool_body)
    assert "CSE 121" not in res.content["plan"]["ignored_completed"]


def test_ac9_infeasible_equals_api(tb, client):
    body = {"start": "AU2026", "graduate_by": "SP2027"}
    status, api = api_plan(client, body)
    assert status == 200 and api["feasible"] is False
    res = call(tb, "make_plan", dict(body))
    assert res.ok is True
    assert without_facts(res.content) == api
    assert set(res.content) == {"feasible", "message", "unscheduled", "unscheduled_slots",
                                "starting_points", "facts", "notes", "options"}
    assert res.content["feasible"] is False
    assert "CSE 311" in res.content["unscheduled"]


@pytest.mark.parametrize("mc", [1, 20])
def test_ac27_max_credits_boundaries_accepted(tb, client, mc):
    body = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": mc}
    tool_matches_api(tb, client, body)


def test_ac27_one_credit_is_infeasible(tb):
    res = call(tb, "make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 1})
    assert res.ok is True and res.content["feasible"] is False


@pytest.mark.parametrize("mc", [0, 21, -1, 100])
def test_ac20_max_credits_out_of_range(tb, client, mc):
    body = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": mc}
    r = client.post("/plan", json=body)
    assert r.status_code == 422
    res = call(tb, "make_plan", dict(body))
    expect_err(res, "invalid_input")
    assert res.content["message"] == r.json()["message"]


@pytest.mark.parametrize("body", [
    {"start": "Fall 2026", "graduate_by": "SP2030"},
    {"start": "AU2026", "graduate_by": "Spring 2030"},
    {"start": "AU2026", "graduate_by": "SP2026"},
    {"start": "SP2030", "graduate_by": "AU2026"},
    {"start": "", "graduate_by": "SP2030"},
])
def test_ac20_planner_rejections_have_planner_message(tb, client, body):
    r = client.post("/plan", json=body)
    assert r.status_code == 422, r.json()
    res = call(tb, "make_plan", copy.deepcopy(body))
    expect_err(res, "invalid_input")
    assert res.content["message"] == r.json()["message"]


def test_ac20_same_start_and_end_is_not_an_input_error(tb, client):
    body = {"start": "AU2026", "graduate_by": "AU2026"}
    status, api = api_plan(client, body)
    assert status == 200
    res = call(tb, "make_plan", dict(body))
    assert res.ok is True and without_facts(res.content) == api


@pytest.mark.parametrize("inp", [
    {"graduate_by": "SP2030"},
    {"start": "AU2026"},
    {},
    {"start": 2026, "graduate_by": "SP2030"},
    {"start": "AU2026", "graduate_by": None},
    {"start": "AU2026", "graduate_by": "SP2030", "max_credits": "18"},
    {"start": "AU2026", "graduate_by": "SP2030", "max_credits": True},
    {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18.0},
    {"start": "AU2026", "graduate_by": "SP2030", "max_credits": None},
    {"start": "AU2026", "graduate_by": "SP2030", "include_summer": "yes"},
    {"start": "AU2026", "graduate_by": "SP2030", "include_summer": 1},
    {"start": "AU2026", "graduate_by": "SP2030", "completed": "CSE 121"},
    {"start": "AU2026", "graduate_by": "SP2030", "completed": ["CSE 121", 5]},
    {"start": "AU2026", "graduate_by": "SP2030", "completed": None},
    {"start": "AU2026", "graduate_by": "SP2030", "area_credits": [1]},
    {"start": "AU2026", "graduate_by": "SP2030",
     "area_credits": [{"area": "MATH 124", "credits": 5, "source": "extra"}]},
    {"start": "AU2026", "graduate_by": "SP2030",
     "area_credits": [{"area": "SSc", "credits": "5", "source": "extra"}]},
    {"start": "AU2026", "graduate_by": "SP2030",
     "area_credits": [{"area": "SSc", "credits": True, "source": "extra"}]},
    {"start": "AU2026", "graduate_by": "SP2030", "completed_credits": None},
    {"start": "AU2026", "graduate_by": "SP2030", "extra": 1},
])
def test_ac17_make_plan_bad_shapes(tb, inp):
    before = copy.deepcopy(inp)
    expect_err(call(tb, "make_plan", inp), "invalid_input")
    assert inp == before


def test_make_plan_null_area_and_other_credits(tb):
    res = call(tb, "make_plan", {"start": "AU2026", "graduate_by": "SP2030",
                                 "area_credits": None, "other_credits": None})
    assert res.ok is True


def _ignored_for(tb, client, entry, canonical=None):
    ref = dict(BASE, completed=[canonical or entry])
    status, api = api_plan(client, ref)
    assert status == 200, api
    res = call(tb, "make_plan", dict(BASE, completed=[entry]))
    assert res.ok is True, res.content
    assert without_facts(res.content) == api
    return res.content["plan"]["ignored_completed"]


def test_ac8_over_20_stripped_entry_passed_through_unresolved(tb, client):
    entry = "cse" + " " * 8 + "-" + " " * 8 + "123"
    assert len(entry.strip()) > 20
    res = call(tb, "make_plan", dict(BASE, completed=[entry]))
    assert res.ok is True
    assert res.content["plan"]["ignored_completed"] == ["CSE - 123"]
    _, api = api_plan(client, dict(BASE, completed=[entry]))
    assert without_facts(res.content) == api


def test_ac8_exactly_21_stripped_compactable_entry_passed_through(tb, client):
    entry = "c s e" + " " * 4 + "-" * 3 + " " * 4 + "1 2 3"
    assert len(entry.strip()) == 21
    ign = _ignored_for(tb, client, entry)
    assert len(ign) == 1  # not resolved to CSE 123


def test_ac8_exactly_20_stripped_compactable_entry_resolves(tb, client):
    entry = "c s e" + " " * 4 + "-" * 3 + " " * 3 + "1 2 3"
    assert len(entry.strip()) == 20
    assert _ignored_for(tb, client, entry, "CSE 123") == []
    res = call(tb, "make_plan", dict(BASE, completed=[entry]))
    scheduled = [c for q in res.content["plan"]["quarters"] for c in q["courses"]]
    assert "CSE 123" not in scheduled


def test_ac8_padding_does_not_count_toward_20(tb, client):
    entry = " " * 10 + "cse121" + " " * 10
    assert len(entry) > 20 and len(entry.strip()) <= 20
    assert _ignored_for(tb, client, entry, "CSE 121") == []
    res = call(tb, "make_plan", dict(BASE, completed=[entry]))
    scheduled = [c for q in res.content["plan"]["quarters"] for c in q["courses"]]
    assert "CSE 121" not in scheduled
