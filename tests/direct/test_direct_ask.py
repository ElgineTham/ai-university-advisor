"""Section 4: credit questions straight from code (AC-5, AC-9, AC-14)."""
import copy
import dataclasses

import pytest

from agent_helpers import mk_source, resp, text
from direct_helpers import (ASK_OTHER, ASK_UNCLEAR, BAD, NO_OPTION_PLAN, ONE, Q, QUESTION,
                            TWO, content, mp)
from orch_helpers import (Claude, FakeAgent, adv_mod, agent_answer, course, deltas,
                          done_gathering, final, make, run, search, statuses, toolbox, unlocks)

MSGS = [{"role": "user", "content": Q}]
ASK = ASK_UNCLEAR


def gather(script, **kw):
    claude = Claude(gather=script)
    messages = copy.deepcopy(MSGS)
    items = list(adv_mod().AdvisorAgent(toolbox(), client=claude, **kw).gather(messages))
    assert messages == MSGS
    return items[:-1], items[-1], claude


def assert_direct(rounds, **advisor_kw):
    """Exactly route + one advisor call per round, then the question itself."""
    claude = Claude(gather=copy.deepcopy(rounds), write=["never [1]"])
    events = run(claude, Q, advisor_kw=advisor_kw)
    assert claude.kinds() == ["route"] + ["gather"] * len(rounds)
    assert events[-1]["type"] == "done" and deltas(events) == []
    assert "write" not in statuses(events)
    a = final(events)
    assert (a.status, a.answer, a.refusal_reason) == ("clarify", QUESTION, None)
    assert a.citations == [] and a.raw is None
    assert a.question == Q
    today = agent_answer("x [1].", gather=copy.deepcopy(rounds), question=Q)
    assert a.sources == today.sources and a.tool_calls == today.tool_calls
    return events, a


def assert_claude_writes(rounds):
    claude = Claude(gather=copy.deepcopy(rounds) + [done_gathering()], write=["Reply [1]."])
    events = run(claude, Q)
    assert claude.kinds() == ["route"] + ["gather"] * (len(rounds) + 1) + ["write"]
    assert statuses(events)[-1] == "write"
    a = final(events)
    assert (a.status, a.answer) == ("answered", "Reply [1].")


def test_contract_findings_ask_student_defaults_to_none():
    Findings = adv_mod().Findings
    f = Findings(sources=[], tool_calls=[], step_limit=False)
    assert f.ask_student is None
    assert "ask_student" in [x.name for x in dataclasses.fields(Findings)]
    with pytest.raises(dataclasses.FrozenInstanceError):
        f.ask_student = "x"


def test_contract_gather_stops_and_reports_the_question():
    assert content(ASK) == {"ask_student": QUESTION}
    stages, findings, claude = gather([resp(mp(ASK))])
    assert stages == ["plan"] and len(claude.log) == 1
    assert findings.ask_student == QUESTION and findings.step_limit is False
    assert [(t.name, t.ok, t.content) for t in findings.tool_calls] == [
        ("make_plan", True, {"ask_student": QUESTION})]
    assert len(findings.sources) == 1


def test_contract_ask_student_is_none_when_claude_goes_on():
    _, findings, claude = gather([resp(mp(ONE)), done_gathering()])
    assert findings.ask_student is None and len(claude.log) == 2


def test_ac5_two_claude_calls_then_the_exact_question():
    events, a = assert_direct([resp(mp(ASK))])
    assert statuses(events) == ["lookup", "plan"]
    assert [e["type"] for e in events] == ["status", "status", "done"]
    assert a.answer == ("You said you have 28 credits in total, but the courses you listed and "
                        "your other credits add up to 38. Which is right?")


def test_ac5_ask_returns_the_same():
    claude = Claude(gather=[resp(mp(ASK))])
    a = make(claude).ask(Q)
    assert (a.status, a.answer, a.raw) == ("clarify", QUESTION, None)
    assert claude.kinds() == ["route", "gather"]


def test_contract_text_claude_wrote_beside_the_tool_call_is_not_shown():
    claude = Claude(gather=[resp(text("SECRET"), mp(ASK))])
    events = run(claude, Q)
    assert final(events).answer == QUESTION and "SECRET" not in repr(events)


def test_contract_the_same_question_twice_is_still_direct():
    assert_direct([resp(mp(ASK, "a"), mp(ASK, "b"))])


@pytest.mark.parametrize("max_steps", [1, 3])
def test_contract_a_question_on_the_last_allowed_round_is_not_a_step_limit(max_steps):
    rounds = [resp(mp(BAD, f"b{i}")) for i in range(max_steps - 1)] + [resp(mp(ASK))]
    assert_direct(rounds, max_steps=max_steps)


@pytest.mark.parametrize("rounds", [
    [resp(mp(BAD, "bad")), resp(mp(ASK))],
    [resp(mp(BAD, "bad"), mp(ASK))],
    [resp(mp(ASK), mp(BAD, "bad"))],
    [resp(mp(BAD, "b1")), resp(mp(BAD, "b2")), resp(mp(ASK))],
], ids=["earlier_round", "same_round_before", "same_round_after", "two_rounds"])
def test_ac14_failed_make_plan_calls_do_not_matter(rounds):
    assert_direct(rounds)


@pytest.mark.parametrize("rounds", [
    [resp(course(), mp(ASK))],
    [resp(mp(ASK), course())],
    [resp(mp(ASK), search())],
    [resp(mp(ASK), unlocks())],
    [resp(course()), resp(mp(ASK))],
    [resp(search()), resp(mp(ASK))],
    [resp(mp(ASK, "a"), mp(ASK_OTHER, "b"))],
    [resp(mp(ONE, "a"), mp(ASK, "b"))],
    [resp(mp(ASK, "b"), mp(ONE, "a"))],
    [resp(mp(ONE, "a")), resp(mp(ASK, "b"))],
    [resp(mp(TWO, "a")), resp(mp(ASK, "b"))],
    [resp(mp(NO_OPTION_PLAN, "a")), resp(mp(ASK, "b"))],
], ids=["course_first", "course_after", "search_same", "unlocks_same", "course_earlier",
        "search_earlier", "different_question", "plan_same", "plan_same_after", "plan_earlier",
        "options_earlier", "infeasible_earlier"])
def test_ac9_otherwise_claude_writes_the_reply(rounds):
    assert_claude_writes(rounds)


@pytest.mark.parametrize("rounds", [
    [resp(course("x", "CSE 999"), mp(ASK))],
    [resp(course("x", "CSE 999")), resp(mp(ASK))],
], ids=["same_round", "earlier_round"])
def test_ac9_a_failed_call_to_another_tool_also_means_claude_writes(rounds):
    """Ambiguity: "If any other tool was called in this turn" (literal, used here) against
    "every successful tool call so far in this turn was make_plan"."""
    assert_claude_writes(rounds)


def test_contract_step_limit_still_applies_when_the_question_did_not_come_alone():
    claude = Claude(gather=[resp(course("c")), resp(mp(ASK))], write=["never [1]"])
    a = final(run(claude, Q, advisor_kw={"max_steps": 1}))
    assert (a.status, a.refusal_reason) == ("refused", "step_limit")


class Asking(FakeAgent):
    def gather(self, messages):
        yield "plan"
        yield adv_mod().Findings(sources=[mk_source(1, "tool", "i", "T", None)], tool_calls=[],
                                 step_limit=False, ask_student="Which, [1] or {{PLAN_1}}?")


def test_contract_orchestrator_sends_findings_ask_student_exactly():
    claude = Claude(write=["never [1]"])
    events = run(claude, Q, agents=[Asking("advisor")])
    assert claude.kinds() == ["route"] and deltas(events) == []
    assert statuses(events) == ["lookup", "plan"]
    a = final(events)
    assert (a.status, a.answer) == ("clarify", "Which, [1] or {{PLAN_1}}?")
    assert a.citations == [] and a.raw is None and [s.n for s in a.sources] == [1]


def test_contract_the_students_reply_goes_to_claude_with_the_history():
    history = [{"role": "user", "content": Q}, {"role": "assistant", "content": QUESTION}]
    before = copy.deepcopy(history)
    claude = Claude(gather=[done_gathering()], write=["x"])
    run(claude, "38 is right", history=history)
    expected = before + [{"role": "user", "content": "38 is right"}]
    assert claude.calls("route")[0]["messages"] == expected
    assert claude.calls("gather")[0]["messages"] == expected
    assert claude.calls("write")[0]["messages"][:-1] == before
    assert history == before
