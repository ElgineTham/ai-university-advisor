"""POST /ask default answerer with a faked Anthropic client
(spec: specs/advisor-agent.md, AC-9, AC-16, AC-19; the default answerer is now the orchestrator
with the advisor agent, specs/orchestrator.md).

anthropic.Anthropic (and any advisor module attribute named Anthropic) is replaced by a fake that
serves scripted responses. The tests assert the fake was constructed and used, so nothing passes
vacuously.
"""
import copy
import json
from types import SimpleNamespace

import anthropic
import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.tools import Toolbox

from agent_helpers import (install_fake_anthropic, resp, text, tool_use, write_mini_catalog)

BODY_KEYS = {"answer", "status", "refused", "refusal_reason", "citations", "retrieved",
             "tool_calls"}


@pytest.fixture
def catalog(tmp_path):
    return write_mini_catalog(tmp_path)


class WriteStream:
    """What messages.stream returns: a context manager over SDK events."""

    def __init__(self, reply):
        self.reply = reply

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        yield SimpleNamespace(type="content_block_delta", index=0,
                              delta=SimpleNamespace(type="text_delta", text=self.reply))

    def get_final_message(self):
        return resp(text(self.reply))


def install_orchestrated_claude(monkeypatch, gather, write):
    """One fake Claude for both agents. The router always hands off; `gather(kw)` answers the
    advisor's calls; `write` is the written reply. .log holds (kind, kwargs) in order."""
    holder = SimpleNamespace(instances=[], log=[])

    def create(**kw):
        route = [t["name"] for t in kw["tools"]] == ["hand_off"]
        holder.log.append(("route" if route else "gather", copy.deepcopy(kw)))
        return resp(tool_use("h", "hand_off", {"agent": "advisor"})) if route else gather(kw)

    def stream(**kw):
        holder.log.append(("write", copy.deepcopy(kw)))
        return WriteStream(write)

    class FakeAnthropic:
        def __init__(self, *a, **kw):
            holder.instances.append(self)
            self.messages = SimpleNamespace(create=create, stream=stream)

    monkeypatch.setattr(anthropic, "Anthropic", FakeAnthropic)
    holder.calls = lambda kind: [kw for k, kw in holder.log if k == kind]
    holder.kinds = lambda: [k for k, _ in holder.log]
    return holder


def course_then_done(kw):
    """The advisor: tool_use get_course CSE 311, then DONE."""
    if isinstance(kw["messages"][-1]["content"], str):
        return resp(tool_use("t1", "get_course", {"course_id": "CSE 311"}))
    return resp(text("DONE"))


def err_code(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == code
    assert body["message"].strip()
    return body


# ------------------------------------------------------------------ AC-9

def test_ac9_default_answerer_runs_the_agent_with_the_apps_catalog(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    holder = install_orchestrated_claude(monkeypatch, course_then_done, "CSE 311 is Found I [1].")
    c = TestClient(create_app(catalog))
    r = c.post("/ask", json={"question": "  What is CSE 311?  "})
    assert r.status_code == 200, r.text
    assert len(holder.instances) >= 1, "the fake Anthropic client was never constructed"
    assert holder.kinds() == ["route", "gather", "gather", "write"]
    calls = holder.calls("gather")
    assert calls[0]["messages"] == [{"role": "user", "content": "What is CSE 311?"}]
    body = r.json()
    assert set(body) == BODY_KEYS
    assert body["status"] == "answered" and body["refused"] is False
    assert body["answer"] == "CSE 311 is Found I [1]."
    assert body["tool_calls"] == [
        {"name": "get_course", "input": {"course_id": "CSE 311"}, "ok": True}]
    (cit,) = body["citations"]
    assert cit["n"] == 1 and cit["kind"] == "tool"
    assert cit["id"] == "get_course:CSE 311"
    assert cit["title"] == "Course catalog: CSE 311"
    assert body["retrieved"] == []
    # the tool ran against the app's catalog (mini title "Found I"), not the real one
    tr = calls[1]["messages"][2]["content"][0]
    assert '"title": "Found I"' in tr["content"]
    assert calls[0]["tools"] == Toolbox(catalog_path=catalog).schemas()


def test_ac9_default_answerer_is_built_once_and_cached(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    holder = install_orchestrated_claude(monkeypatch, course_then_done, "CSE 311 is Found I [1].")
    c = TestClient(create_app(catalog))
    assert c.post("/ask", json={"question": "one?"}).status_code == 200
    built = len(holder.instances)
    assert built >= 1
    assert c.post("/ask", json={"question": "two?"}).status_code == 200
    assert len(holder.instances) == built
    assert holder.kinds() == ["route", "gather", "gather", "write"] * 2


def test_ac9_missing_kb_still_200_and_search_gets_a_tool_error(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    missing = tmp_path / "no" / "such" / "db"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))

    def gather(kw):
        if isinstance(kw["messages"][-1]["content"], str):
            return resp(tool_use("s1", "search_knowledge", {"query": "admissions"}))
        return resp(text("DONE"))

    holder = install_orchestrated_claude(monkeypatch, gather, "ASK: Which quarter do you start?")
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "admissions?"})
    assert r.status_code == 200, r.text
    assert len(holder.instances) >= 1
    body = r.json()
    assert body["status"] == "clarify"
    assert body["answer"] == "Which quarter do you start?"
    assert body["tool_calls"] == [
        {"name": "search_knowledge", "input": {"query": "admissions"}, "ok": False}]
    tr = holder.calls("gather")[1]["messages"][2]["content"][0]
    assert tr["is_error"] is True
    assert json.loads(tr["content"])["error"] == "knowledge_base_unavailable"
    assert not missing.exists() and not missing.parent.exists()


def test_ac9_missing_kb_without_any_search_is_200(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "absent"))
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE personal"))])
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "my gpa?"})
    assert r.status_code == 200, r.text
    assert len(holder.instances) >= 1
    body = r.json()
    assert body["status"] == "refused" and body["refused"] is True
    assert body["refusal_reason"] == "llm"
    assert body["citations"] == [] and body["retrieved"] == [] and body["tool_calls"] == []


def test_ac9_failed_build_is_retried_on_next_request(catalog, monkeypatch):
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE personal"))], repeat=True)
    c = TestClient(create_app(catalog))
    r1 = c.post("/ask", json={"question": "hi"})
    err_code(r1, 503, "llm_not_configured")
    assert holder.instances == []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    r2 = c.post("/ask", json={"question": "hi"})
    assert r2.status_code == 200, r2.text
    built = len(holder.instances)
    assert built >= 1
    assert c.post("/ask", json={"question": "hi"}).status_code == 200
    assert len(holder.instances) == built  # cached after the successful build


def test_ac9_model_env_is_used_by_the_default_answerer(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    monkeypatch.setenv("ADVISOR_ORCHESTRATOR_MODEL", "env-model-x")
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE x"))])
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert r.status_code == 200
    assert [c["model"] for c in holder.calls()] == ["env-model-x"]


# ------------------------------------------------------------------ AC-16 / AC-19

def test_ac16_llm_failure_through_ask_is_502_llm_error(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    holder = install_fake_anthropic(monkeypatch, exc=RuntimeError("boom"))
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    body = err_code(r, 502, "llm_error")
    assert len(holder.instances) >= 1 and len(holder.calls()) == 1


def test_ac19_no_key_is_503_llm_not_configured_and_no_client_built(catalog, monkeypatch):
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE x"))])
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    err_code(r, 503, "llm_not_configured")
    assert holder.instances == []


def test_ac19_empty_key_is_503_llm_not_configured(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE x"))])
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    err_code(r, 503, "llm_not_configured")
    assert holder.instances == []


def test_ac19_validation_422_unchanged_and_agent_never_called(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    holder = install_fake_anthropic(monkeypatch, [resp(text("REFUSE x"))], repeat=True)
    c = TestClient(create_app(catalog))
    for body in ({}, {"question": ""}, {"question": "   "}, {"question": "x" * 1001},
                 {"question": 5}, {"question": "hi", "extra": 1}):
        err_code(c.post("/ask", json=body), 422, "invalid_input")
    assert holder.calls() == []
    # exactly 1000 characters is accepted
    assert c.post("/ask", json={"question": "x" * 1000}).status_code == 200
    assert holder.calls()[0]["messages"][0]["content"] == "x" * 1000
