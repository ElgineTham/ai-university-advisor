"""POST /ask with history (specs/chat-page.md: AC-6, AC-13, AC-18)."""
import copy
import sys

import anthropic
import pytest
from fastapi.testclient import TestClient

from advisor.agent import AgentAnswer
from advisor.api import create_app

from chat_helpers import BROKEN, ScriptedClient, bot, exchanges, resp, text, user

BODY_KEYS = {"answer", "status", "refused", "refusal_reason", "citations", "retrieved",
             "tool_calls"}
HISTORY = [user("Plan AU2026 to SP2030"), bot("Here it is [1].")]


class Recorder:
    def __init__(self, status="answered", answer="ok"):
        self.status, self.answer, self.calls = status, answer, []

    def __call__(self, *args):
        self.calls.append(copy.deepcopy(args))
        return AgentAnswer(question=args[0], answer=self.answer, status=self.status,
                           refusal_reason=None, citations=[], sources=[], tool_calls=[], raw="r")


@pytest.fixture
def catalog(tmp_path):
    import json
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"courses": {"CSE 142": {
        "title": "Intro", "credits": 4, "prereqs": [], "offered": ["AU"],
        "offered_verified": True}},
        "degree": {"name": "Mini", "requirements": [{"type": "all_of", "courses": ["CSE 142"]}]}}),
        encoding="utf-8")
    return p


def make(catalog, answerer):
    return TestClient(create_app(catalog, answerer=answerer))


def assert_invalid(r):
    assert r.status_code == 422, r.text
    body = r.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == "invalid_input"
    assert body["message"].strip()


def test_ac6_history_is_passed_as_second_argument(catalog):
    rec = Recorder()
    r = make(catalog, rec).post("/ask", json={"question": "  summers? ", "history": HISTORY})
    assert r.status_code == 200, r.text
    assert rec.calls == [("summers?", HISTORY)]
    assert set(r.json()) == BODY_KEYS


@pytest.mark.parametrize("extra", [{}, {"history": None}, {"history": []}],
                         ids=["omitted", "null", "empty"])
def test_ac6_without_history_answerer_gets_only_the_question(catalog, extra):
    rec = Recorder()
    r = make(catalog, rec).post("/ask", json={"question": "hi", **extra})
    assert r.status_code == 200, r.text
    assert rec.calls == [("hi",)]


def test_contract_server_stores_no_conversation(catalog):
    rec = Recorder()
    c = make(catalog, rec)
    c.post("/ask", json={"question": "one", "history": HISTORY})
    c.post("/ask", json={"question": "two"})
    assert rec.calls == [("one", HISTORY), ("two",)]


def test_ac6_chat_answer_is_200_not_refused(catalog):
    r = make(catalog, Recorder("chat", "You're welcome!")).post("/ask", json={"question": "thx"})
    assert r.status_code == 200
    assert r.json() == {"answer": "You're welcome!", "status": "chat", "refused": False,
                        "refusal_reason": None, "citations": [], "retrieved": [],
                        "tool_calls": []}


@pytest.mark.parametrize("history", [h for _, h in BROKEN], ids=[i for i, _ in BROKEN])
def test_ac13_broken_history_is_422_and_answerer_not_called(catalog, history):
    rec = Recorder()
    assert_invalid(make(catalog, rec).post("/ask", json={"question": "hi", "history": history}))
    assert rec.calls == []


@pytest.mark.parametrize("extra", [{"degree": "cs"}, {"histories": []},
                                   {"history": HISTORY, "degree": "cs"}])
def test_contract_unknown_fields_still_422(catalog, extra):
    rec = Recorder()
    assert_invalid(make(catalog, rec).post("/ask", json={"question": "hi", **extra}))
    assert rec.calls == []


@pytest.mark.parametrize("history", [
    exchanges(10),
    [user("u" * 1000), bot("a" * 12000)],
], ids=["20_messages", "max_content"])
def test_ac18_limits_accepted_through_api(catalog, history):
    rec = Recorder()
    r = make(catalog, rec).post("/ask", json={"question": "hi", "history": history})
    assert r.status_code == 200, r.text
    assert rec.calls == [("hi", history)]


def test_ac18_user_limit_counts_code_points_through_api(catalog):
    emoji = "\U0001F600"
    rec = Recorder()
    c = make(catalog, rec)
    ok = [user(emoji * 1000), bot("b")]
    r = c.post("/ask", json={"question": "hi", "history": ok})
    assert r.status_code == 200, r.text
    assert rec.calls == [("hi", ok)]
    assert_invalid(c.post("/ask", json={"question": "hi",
                                        "history": [user(emoji * 1001), bot("b")]}))
    assert len(rec.calls) == 1


# ------------------------------------------------------------------ default answerer

def fake_anthropic(monkeypatch, client):
    class Fake:
        def __init__(self, *a, **kw):
            self.messages = client.messages

    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    import advisor.agent  # noqa: F401
    for name, mod in list(sys.modules.items()):
        if name.startswith("advisor") and mod is not None and hasattr(mod, "Anthropic"):
            monkeypatch.setattr(mod, "Anthropic", Fake)


def test_ac6_default_answerer_sends_history_to_claude(catalog, monkeypatch):
    client = ScriptedClient(resp(text("CHAT: Sure.")))
    fake_anthropic(monkeypatch, client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    r = TestClient(create_app(catalog)).post(
        "/ask", json={"question": "thanks", "history": HISTORY})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "chat" and r.json()["answer"] == "Sure."
    assert client.calls[0]["messages"] == [
        user("Plan AU2026 to SP2030"), bot("Here it is."), user("thanks")]


def test_ac13_default_answerer_broken_history_is_422_even_without_a_key(catalog, monkeypatch):
    client = ScriptedClient()
    fake_anthropic(monkeypatch, client)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = TestClient(create_app(catalog)).post(
        "/ask", json={"question": "hi", "history": [user("a")]})
    assert_invalid(r)
    assert client.calls == []
