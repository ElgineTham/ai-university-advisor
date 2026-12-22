"""OFFTOPIC replies (specs/chat-page.md, section 4: AC-25, AC-26, /ask and the evaluation)."""
import json

import pytest
from fastapi.testclient import TestClient

from advisor import agent as agent_module
from advisor.agent.evaluate import evaluate_agent, load_tool_gold
from advisor.api import create_app
from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.knowledge.evaluate import load_gold
from advisor.tools import Toolbox

from chat_helpers import bot, make_agent, resp, text, tool_use, user

MESSAGE = ("I can only help with UW CS advising. Try asking about courses, degree plans or "
           "applying to the major.")
COURSE = tool_use("t1", "get_course", {"course_id": "CSE 332"})


def direct(raw, history=None):
    agent, _ = make_agent(resp(text(raw)))
    return agent.ask("what's the weather?", history)


def after_tool(raw):
    """One get_course round (source [1]) followed by the final text."""
    agent, client = make_agent(resp(COURSE), resp(text(raw)))
    a = agent.ask("what's the weather?")
    assert len(a.sources) == 1 and len(client.calls) == 2
    return a


def assert_off_topic(a, raw):
    assert (a.status, a.refusal_reason, a.answer, a.citations) == (
        "refused", "off_topic", MESSAGE, [])
    assert a.raw == raw


def test_contract_off_topic_message_is_exported_exactly():
    assert agent_module.OFF_TOPIC_MESSAGE == MESSAGE


@pytest.mark.parametrize("raw", ["OFFTOPIC", "OFFTOPIC: weather", "  OFFTOPIC weather"])
def test_ac25_offtopic_replies(raw):
    assert_off_topic(direct(raw), raw)
    assert_off_topic(after_tool(raw), raw)


@pytest.mark.parametrize("raw", [
    "\n\tOFFTOPIC", "OFFTOPIC.", "OFFTOPIC-x", "OFFTOPIC,[1]", "OFFTOPIC\nweather",
    "OFFTOPIC: see CSE 332 [1].", "OFFTOPIC REFUSE", "OFFTOPIC ASK: which city?",
    "OFFTOPIC CHAT: hello", "OFFTOPIC " + "x" * 2000])
def test_ac25_anything_after_the_whole_word_is_ignored(raw):
    assert_off_topic(after_tool(raw), raw)


@pytest.mark.parametrize("raw", [
    "OFFTOPICS are fun [1].", "OFFTOPIC2 is a code [1].", "OFFTOPIC_X is a label [1].",
    "OFFTOPIC\u00e9 is a word [1].", "offtopic [1]", "Offtopic [1].", "Sorry. OFFTOPIC [1]"])
def test_ac25_not_the_whole_word_at_the_start_is_an_ordinary_answer(raw):
    a = after_tool(raw)
    assert (a.status, a.refusal_reason, a.answer) == ("answered", None, raw)
    assert [s.n for s in a.citations] == [1]


@pytest.mark.parametrize("raw", ["offtopic", "OFFTOPICS are fun [1].", "Offtopic: weather"])
def test_ac25_not_offtopic_without_sources_is_uncited(raw):
    a = direct(raw)
    assert (a.status, a.refusal_reason, a.answer) == ("refused", "uncited", REFUSAL_MESSAGE)


@pytest.mark.parametrize("raw", ["REFUSE", "REFUSE personal", "REFUSE OFFTOPIC"])
def test_ac25_refuse_is_still_llm_with_the_refusal_message(raw):
    a = direct(raw)
    assert (a.status, a.refusal_reason, a.answer, a.citations) == (
        "refused", "llm", REFUSAL_MESSAGE, [])
    assert REFUSAL_MESSAGE != MESSAGE


def test_ac25_offtopic_with_history():
    history = [user("a"), bot("b [1]")]
    assert_off_topic(direct("OFFTOPIC", history), "OFFTOPIC")


def test_contract_off_topic_answer_is_valid_history_for_the_next_question():
    agent, client = make_agent(resp(text("CHAT: Sure.")))
    agent.ask("ok", [user("weather?"), bot(MESSAGE)])
    assert client.calls[0]["messages"] == [user("weather?"), bot(MESSAGE), user("ok")]


def test_ac26_ask_endpoint_returns_an_off_topic_refusal(tmp_path):
    catalog = tmp_path / "c.json"
    catalog.write_text(json.dumps({"courses": {"CSE 142": {
        "title": "Intro", "credits": 4, "prereqs": [], "offered": ["AU"],
        "offered_verified": True}},
        "degree": {"name": "Mini", "requirements": [
            {"type": "all_of", "courses": ["CSE 142"]}]}}), encoding="utf-8")
    agent, _ = make_agent(resp(text("OFFTOPIC: weather")))
    r = TestClient(create_app(catalog, answerer=agent.ask)).post(
        "/ask", json={"question": "weather?"})
    assert r.status_code == 200, r.text
    assert r.json() == {"answer": MESSAGE, "status": "refused", "refused": True,
                        "refusal_reason": "off_topic", "citations": [], "retrieved": [],
                        "tool_calls": []}


def test_contract_eval_counts_off_topic_as_refused(tmp_path):
    gold = tmp_path / "g.jsonl"
    gold.write_text("".join(json.dumps(r) + "\n" for r in [
        {"id": "f1", "question": "fact?", "category": "fact", "relevant": ["c"],
         "must_mention": ["advising"]},
        {"id": "r1", "question": "refuse?", "category": "refuse", "relevant": [],
         "must_mention": []}]), encoding="utf-8")
    tool = tmp_path / "t.jsonl"
    tool.write_text(json.dumps(
        {"id": "t1", "question": "tool?", "category": "fact", "relevant": [],
         "must_mention": ["x"], "answer_must_mention": ["advising"],
         "expected_call": {"name": "get_course", "input": {"course_id": "CSE 332"}}}) + "\n",
        encoding="utf-8")
    agent, _ = make_agent(resp(text("OFFTOPIC")))
    judged = []

    def judge(system, prompt):
        judged.append(prompt)
        return '{"score": 5}'

    d = evaluate_agent(load_gold(gold), load_tool_gold(tool), agent.ask, Toolbox(),
                       judge).to_dict()
    g = d["generation"]
    assert g["refusal_accuracy"] == 1.0
    assert g["false_refusal_rate"] == 1.0
    assert g["n_answered"] == 0
    assert judged == []
    assert [i["status"] for i in d["items"]] == ["refused"] * 3
