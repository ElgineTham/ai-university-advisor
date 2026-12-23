"""AC-8 and AC-9 of specs/total-credits.md: invalid input."""
import json
import re

import pytest

from advisor.agent import Agent
from agent_helpers import ScriptedClient, resp, text, tool_use
from credits_helpers import BASE, FOUR, planner_calls, reject, request, run


def rejected_without_planning(tb, inp):
    message, seen = planner_calls(lambda: reject(tb, inp))
    assert seen == [], "the planner was called"
    return message


def number(n, message):
    return re.search(rf"(?<![\w.-]){n}(?!\w|\.\d)", message) is not None


def test_ac8_guard_the_planner_spy_sees_a_valid_call(tb):
    _, seen = planner_calls(lambda: run(tb, request(60)))
    assert seen


@pytest.mark.parametrize("extra", [{}, {"completed": FOUR},
                                   {"completed_credits": {"TOTAL": 40}}], ids=repr)
def test_ac8_key_missing(tb, extra):
    message = rejected_without_planning(tb, dict(BASE, **extra))
    assert "total_credits_earned" in message
    assert re.search(r"(?i)\bnull\b", message), message
    assert re.search(r"(?i)\btotal\b", message), message


@pytest.mark.parametrize("bad", ["60", "", 60.0, 60.5, True, False, [60], {"TOTAL": 60}],
                         ids=repr)
def test_ac8_not_an_int_or_null(tb, bad):
    rejected_without_planning(tb, request(bad, completed=[]))


@pytest.mark.parametrize("bad", [-1, 401, -400, 10**9])
def test_ac8_outside_0_to_400(tb, bad):
    rejected_without_planning(tb, request(bad, completed=[]))


@pytest.mark.parametrize("cc", [{"TOTAL": 40}, {"TOTAL": 0}, {"TOTAL": 42},
                                {"SSc": 5, "TOTAL": 40}], ids=repr)
def test_ac8_total_together_with_planner_total(tb, cc):
    rejected_without_planning(tb, request(60, areas=cc))


@pytest.mark.parametrize("total,listed", [(10, 18), (17, 18), (0, 18)])
def test_ac8_total_below_listed_names_both_numbers(tb, total, listed):
    message = rejected_without_planning(tb, request(total))
    assert number(total, message) and number(listed, message), message


@pytest.mark.parametrize("total,areas,needed", [
    (30, {"SSc": 15}, 33),
    (32, {"SSc": 15}, 33),
    (40, {"SSc": 15, "A&H": 10}, 43),
])
def test_ac8_total_below_listed_plus_areas_names_total_and_sum(tb, total, areas, needed):
    message = rejected_without_planning(tb, request(total, areas=areas))
    assert number(total, message) and number(needed, message), message


@pytest.mark.parametrize("cc", [{"SSc": "15"}, {"SSc": True}, [15], "SSc", {"NOPE": 5}], ids=repr)
def test_contract_bad_areas_with_a_total_are_still_invalid_input(tb, cc):
    reject(tb, dict(request(60), completed_credits=cc))


# ---------------------------------------------------------------- AC-9

BAD = [request(10), dict(BASE, completed=FOUR), request(401), request(60, areas={"TOTAL": 40})]
IDS = ["below-listed", "missing", "range", "both-totals"]


def check_tool_error(result, id, expected):
    assert result["type"] == "tool_result" and result["tool_use_id"] == id
    assert result["is_error"] is True
    assert json.loads(result["content"]) == expected


@pytest.mark.parametrize("bad", BAD, ids=IDS)
def test_ac9_agent_passes_the_error_back_and_continues(tb, bad):
    expected = tb.run("make_plan", bad).content
    assert expected["error"] == "invalid_input"
    client = ScriptedClient([resp(tool_use("p1", "make_plan", dict(bad))),
                             resp(tool_use("p2", "make_plan", request(60))),
                             resp(text("Your plan fits [1]."))])
    answer = Agent(tb, client=client).ask("I have 60 credits. Can I finish by spring 2030?")
    assert len(client.calls) == 3
    check_tool_error(client.calls[1]["messages"][-1]["content"][0], "p1", expected)
    assert client.calls[2]["messages"][-1]["content"][0]["is_error"] is False
    assert [t.ok for t in answer.tool_calls] == [False, True]
    assert answer.status == "answered"
    assert [s.n for s in answer.sources] == [1]  # the rejected call is not a source


@pytest.mark.parametrize("bad", BAD, ids=IDS)
def test_ac9_advisor_agent_passes_the_error_back_and_continues(tb, bad):
    from orch_helpers import Claude, adv_mod, done_gathering
    expected = tb.run("make_plan", bad).content
    claude = Claude(gather=[resp(tool_use("p1", "make_plan", dict(bad))),
                            resp(tool_use("p2", "make_plan", request(60))), done_gathering()])
    items = list(adv_mod().AdvisorAgent(tb, client=claude).gather(
        [{"role": "user", "content": "I have 10 credits."}]))
    findings = items[-1]
    calls = claude.calls("gather")
    assert len(calls) == 3
    check_tool_error(calls[1]["messages"][-1]["content"][0], "p1", expected)
    assert [t.ok for t in findings.tool_calls] == [False, True]
    assert [s.n for s in findings.sources] == [1]
