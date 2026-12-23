"""AC-12 of specs/credit-logic-in-code.md: ask_student reaches the reply as a clarify answer."""
import json

import pytest

from advisor.agent import Agent
from agent_helpers import ScriptedClient, resp, text, tool_use
from cl_helpers import FOUR, SIX, T1, T4, request

CASES = {"total-below": (request(FOUR, 10), T1.format(10, 18)),
         "unclear": (request(SIX, None, [("NSc", 10, "unclear")]),
                     T4.format("10 Natural Sciences"))}


def check_tool_result(block, id, question):
    assert block["type"] == "tool_result" and block["tool_use_id"] == id
    assert block["is_error"] is False
    body = block["content"]
    assert json.loads(body[body.index("{"):]) == {"ask_student": question}


@pytest.mark.parametrize("name", CASES)
def test_ac12_agent(tb, name):
    inp, question = CASES[name]
    client = ScriptedClient([resp(tool_use("p1", "make_plan", dict(inp))),
                             resp(text("ASK " + question))])
    a = Agent(tb, client=client).ask("Can I finish by spring 2030?")
    check_tool_result(client.calls[1]["messages"][-1]["content"][0], "p1", question)
    assert (a.status, a.answer) == ("clarify", question)
    assert [(t.ok, t.content) for t in a.tool_calls] == [(True, {"ask_student": question})]


@pytest.mark.parametrize("name", CASES)
def test_ac12_advisor_agent_through_the_orchestrator(tb, name):
    # specs/direct-from-code.md section 4: the question is sent by code, with no further call.
    from orch_helpers import Claude, final, run
    inp, question = CASES[name]
    claude = Claude(gather=[resp(tool_use("p1", "make_plan", dict(inp)))])
    a = final(run(claude, "Can I finish by spring 2030?", tb=tb))
    assert claude.kinds() == ["route", "gather"]
    assert (a.status, a.answer) == ("clarify", question)
    assert [(t.ok, t.content) for t in a.tool_calls] == [(True, {"ask_student": question})]
