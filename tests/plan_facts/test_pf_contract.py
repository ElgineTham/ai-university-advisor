"""AC-6, AC-7, AC-9, AC-17 of specs/plan-facts.md."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from advisor.agent import Agent
from advisor.api import create_app
from advisor.tools import Toolbox
from pf_agent_fakes import ScriptedClient, resp, text, tool_use
from pf_helpers import BASE, REAL_PATH, run, small_data, tool_input, write


@pytest.fixture(scope="module")
def tb():
    return Toolbox()


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app(REAL_PATH))


# ---------------------------------------------------------------- AC-6

BODIES = [
    BASE,
    dict(BASE, include_summer=True),
    dict(BASE, max_credits=18),
    {"start": "AU2026", "graduate_by": "AU2028"},
    {"start": "SU2026", "graduate_by": "SP2030", "include_summer": True},
    {"start": "AU2026", "graduate_by": "AU2032"},
    dict(BASE, max_credits=18, completed=["CSE 121", "bogus 9"], completed_credits=None,
         starting_points={"programming": "CSE 122"}),
]


@pytest.mark.parametrize("body", BODIES, ids=repr)
def test_ac6_result_without_facts_is_the_plan_body_and_plan_has_no_facts(tb, api, body):
    r = api.post("/plan", json=body)
    assert r.status_code == 200
    assert "facts" not in r.json()
    content = run(tb, copy.deepcopy(body))
    content.pop("facts")
    assert content == r.json()


def test_ac6_plan_has_no_facts_after_the_tool_ran(api, tb):
    run(tb, dict(BASE, include_summer=True))
    j = api.post("/plan", json=dict(BASE, include_summer=True)).json()
    assert set(j) == {"feasible", "plan", "starting_points"}
    assert "facts" not in json.dumps(j)


# ---------------------------------------------------------------- AC-7

COMPLETED_CREDITS_TEXT = (
    "Credits per gen-ed category (C, RSN, W, A&H, SSc, NSc, AoI, DIV), when the student said "
    "which categories their credits are in. If the student gave a number of credits on top of "
    "the courses in completed instead of an overall total, pass null in total_credits_earned "
    "and that number as TOTAL here; TOTAL includes any category credits. No other keys are "
    "allowed.")
TOTAL_CREDITS_EARNED_TEXT = (
    "Every credit the student says they have earned so far, including the courses in "
    "completed. Copy the number they gave, now or earlier in the conversation; don't add or "
    "subtract anything. null if they never gave a total.")


def make_plan_schema(t):
    return next(s for s in t.schemas() if s["name"] == "make_plan")


def test_ac7_description_mentions_facts_and_lowest_credit_limit(tb):
    d = make_plan_schema(tb)["description"].lower()
    assert "facts" in d
    assert "lowest credit limit" in " ".join(d.split())


def test_ac7_description_mentions_them_for_a_catalog_without_starting_points(tmp_path):
    d = make_plan_schema(Toolbox(catalog_path=write(tmp_path, small_data())))["description"]
    assert "facts" in d.lower() and "lowest credit limit" in " ".join(d.lower().split())


def test_ac7_schema_properties_unchanged(tb):
    s = make_plan_schema(tb)["input_schema"]
    assert s["required"] == ["start", "graduate_by", "total_credits_earned"]
    assert s["additionalProperties"] is False
    assert s["properties"] == {
        "start": {"type": "string"},
        "graduate_by": {"type": "string"},
        "completed": {"type": "array", "items": {"type": "string"}},
        "max_credits": {"type": "integer"},
        "include_summer": {"type": "boolean"},
        "completed_credits": {"type": ["object", "null"],
                              "additionalProperties": {"type": "integer"},
                              "description": COMPLETED_CREDITS_TEXT},
        "total_credits_earned": {"type": ["integer", "null"],
                                 "description": TOTAL_CREDITS_EARNED_TEXT},
        "starting_points": {"type": ["object", "null"],
                            "additionalProperties": {"type": "string"}},
    }


# ---------------------------------------------------------------- AC-9

INVALID = [
    {}, {"start": "AU2026"}, {"graduate_by": "SP2030"},
    {"start": 2026, "graduate_by": "SP2030"},
    {"start": "Fall 2026", "graduate_by": "SP2030"},
    {"start": "AU2026", "graduate_by": "Spring 2030"},
    {"start": "SP2030", "graduate_by": "AU2026"},
    dict(BASE, max_credits=0), dict(BASE, max_credits=21), dict(BASE, max_credits=None),
    dict(BASE, max_credits="15"), dict(BASE, max_credits=True), dict(BASE, max_credits=15.0),
    dict(BASE, include_summer="yes"), dict(BASE, include_summer=None),
    dict(BASE, completed="CSE 121"), dict(BASE, completed=["CSE 121", 5]),
    dict(BASE, completed_credits=[1]), dict(BASE, completed_credits={"NOPE 1": 3}),
    dict(BASE, starting_points={"x": "CSE 121"}), dict(BASE, starting_points=[]),
    dict(BASE, extra=1),
    # Requests the planner rejects even though the other summer variant would be accepted.
    {"start": "SU2026", "graduate_by": "SP2030"},
    {"start": "AU2026", "graduate_by": "SU2030"},
    {"start": "AU2026", "graduate_by": "AU2032", "include_summer": True},
]


@pytest.mark.parametrize("inp", INVALID, ids=repr)
def test_ac9_invalid_input_stays_exactly_error_and_message(tb, inp):
    before = copy.deepcopy(inp)
    sent = tool_input(inp)
    res = tb.run("make_plan", sent)
    assert sent == tool_input(before)
    assert res.ok is False, res.content
    assert set(res.content) == {"error", "message"}
    assert res.content["error"] == "invalid_input"
    assert isinstance(res.content["message"], str) and res.content["message"]
    assert inp == before


@pytest.mark.parametrize("body", [
    {"start": "SU2026", "graduate_by": "SP2030"},
    {"start": "AU2026", "graduate_by": "AU2032", "include_summer": True},
    dict(BASE, max_credits=21),
], ids=repr)
def test_ac9_message_is_the_plan_endpoint_message(tb, api, body):
    r = api.post("/plan", json=body)
    assert r.status_code == 422
    assert tb.run("make_plan", tool_input(body)).content["message"] == r.json()["message"]


# ---------------------------------------------------------------- AC-17

@pytest.mark.parametrize("inp", [BASE, dict(BASE, include_summer=True)],
                         ids=["infeasible", "feasible"])
def test_ac17_agent_passes_facts_to_claude(tb, inp):
    expected = run(tb, dict(inp))
    client = ScriptedClient([resp(tool_use("p1", "make_plan", tool_input(inp))),
                             resp(text("Here is the answer [1]."))])
    answer = Agent(tb, client=client).ask("Can I finish by spring 2030?")
    assert len(client.calls) == 2
    (result,) = client.calls[1]["messages"][-1]["content"]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "p1"
    header, body = result["content"].split("\n", 1)
    assert header.startswith("[1] ")
    assert json.loads(body) == expected
    assert json.loads(body)["facts"] == expected["facts"]
    assert answer.tool_calls[0].content["facts"] == expected["facts"]
