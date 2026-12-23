"""/ask/stream and the default app (specs/orchestrator.md, section 3)."""
import contextlib
import copy
import http.client
import inspect
import json
import socket
import threading

import pytest
import uvicorn
from fastapi.testclient import TestClient

from advisor.agent import AgentAnswer
from advisor.api import create_app
from advisor.knowledge.errors import KnowledgeError, LLMError, LLMNotConfigured, StoreError

from agent_helpers import mk_call, mk_source, resp, text, write_mini_catalog
from chat_helpers import BROKEN, bot, exchanges, user
from orch_helpers import (Claude, FakeStream, course, done_gathering, hand_off, patch_anthropic,
                          toolbox)

HISTORY = [user("Plan AU2026 to SP2030"), bot("Here it is [1].")]


@pytest.fixture
def catalog(tmp_path):
    return write_mini_catalog(tmp_path)


def answer(q="hi"):
    s1 = mk_source(1, "chunk", "adm", "Admissions", "https://example.edu/adm")
    s2 = mk_source(2, "tool", "get_course:CSE 332", "Course catalog: CSE 332", None)
    return AgentAnswer(question=q, answer='Line "one" [1]\ncaf\u00e9 \U0001F393 [2].',
                       status="answered", refusal_reason=None, citations=[s1, s2],
                       sources=[s1, s2],
                       tool_calls=[mk_call("search_knowledge", {"query": "x"}),
                                   mk_call("get_course", {"course_id": "Z"}, False)],
                       raw="raw")


def events_for(a):
    return [{"type": "status", "stage": "lookup"}, {"type": "status", "stage": "write"},
            {"type": "delta", "text": 'Line "one" [1]\n'},
            {"type": "delta", "text": "caf\u00e9 \U0001F393 [2]."},
            {"type": "done", "answer": a}]


class Streamer:
    def __init__(self, events=None, exc=None, after=0):
        self.events = events_for(answer()) if events is None else events
        self.exc, self.after, self.calls = exc, after, []

    def __call__(self, *args):
        self.calls.append(copy.deepcopy(args))
        if self.exc is not None and self.after is None:
            raise self.exc
        return self._gen()

    def _gen(self):
        for i, e in enumerate(self.events):
            if self.exc is not None and i == self.after:
                raise self.exc
            yield e


def lines(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].split(";")[0] == "application/x-ndjson"
    assert r.headers["cache-control"] == "no-cache"
    body = r.content.decode("utf-8")
    assert body.endswith("\n")
    out = [json.loads(x) for x in body[:-1].split("\n")]
    assert all(isinstance(x, dict) for x in out)
    return out


def client(catalog, **kw):
    return TestClient(create_app(catalog, **kw))


def test_contract_create_app_signature():
    params = inspect.signature(create_app).parameters
    assert list(params)[:3] == ["catalog_path", "answerer", "streamer"]
    assert params["answerer"].default is None and params["streamer"].default is None


def test_ac9_lines_are_sent_in_order_and_done_equals_the_ask_body(catalog):
    a = answer()
    c = client(catalog, answerer=lambda q: a, streamer=Streamer(events_for(a)))
    got = lines(c.post("/ask/stream", json={"question": "hi"}))
    ask = c.post("/ask", json={"question": "hi"})
    assert ask.status_code == 200
    assert got[:-1] == events_for(a)[:-1]
    assert got[-1] == {"type": "done", "result": ask.json()}


@pytest.mark.parametrize("body,args", [
    ({"question": "  hi  "}, ("hi",)),
    ({"question": "hi", "history": None}, ("hi",)),
    ({"question": "hi", "history": []}, ("hi",)),
    ({"question": "hi", "history": HISTORY}, ("hi", HISTORY)),
    ({"question": "x" * 1000}, ("x" * 1000,)),
    ({"question": "hi", "history": exchanges(10)}, ("hi", exchanges(10))),
], ids=["stripped", "null_history", "empty_history", "history", "1000", "20_messages"])
def test_contract_streamer_is_called_with_q_and_history_only_when_present(catalog, body, args):
    s = Streamer()
    lines(client(catalog, streamer=s).post("/ask/stream", json=body))
    assert s.calls == [args]


BAD_BODIES = [{}, [], {"question": ""}, {"question": "   "}, {"question": "x" * 1001},
              {"question": 5}, {"question": None}, {"question": "hi", "extra": 1}]
BAD_BODIES += [{"question": "hi", "history": h} for _, h in BROKEN]


@pytest.mark.parametrize("body", BAD_BODIES, ids=lambda b: json.dumps(b)[:50])
def test_ac12_invalid_body_gives_the_same_422_as_ask(catalog, body):
    s, asked = Streamer(), []
    c = client(catalog, answerer=lambda *a: asked.append(a), streamer=s)
    r, ask = c.post("/ask/stream", json=body), c.post("/ask", json=body)
    assert r.status_code == ask.status_code == 422, r.text
    assert r.json() == ask.json() and r.json()["error"] == "invalid_input"
    assert r.headers["content-type"].startswith("application/json")
    assert s.calls == [] and asked == []


@pytest.mark.parametrize("raw", ["", "{not json", "null", "5"])
def test_ac12_unparseable_body_gives_422(catalog, raw):
    s = Streamer()
    r = client(catalog, streamer=s).post("/ask/stream", content=raw,
                                         headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"] == "invalid_input"
    assert s.calls == []


ERRORS = [(LLMNotConfigured("k"), "llm_not_configured"), (LLMError("u"), "llm_error"),
          (StoreError("db"), "knowledge_base_unavailable"),
          (KnowledgeError("kb"), "knowledge_base_unavailable"),
          (ValueError("secret-detail"), "internal_error"),
          (RuntimeError("secret-detail"), "internal_error")]


@pytest.mark.parametrize("after", [None, 0, 2, 4], ids=["on_call", "first", "after_status",
                                                        "after_delta"])
@pytest.mark.parametrize("exc,code", ERRORS, ids=[type(e).__name__ for e, _ in ERRORS])
def test_ac14_a_failure_sends_one_error_line_last(catalog, exc, code, after):
    def answerer(q):
        raise exc

    c = client(catalog, answerer=answerer, streamer=Streamer(exc=exc, after=after))
    ask = c.post("/ask", json={"question": "hi"}).json()
    assert ask["error"] == code
    r = c.post("/ask/stream", json={"question": "hi"})
    got = lines(r)
    assert got[:-1] == events_for(answer())[:after or 0]
    assert got[-1] == {"type": "error", "error": code, "message": ask["message"]}
    assert "secret-detail" not in r.text


# ------------------------------------------------------------------ real incremental sending

@contextlib.contextmanager
def serve(app):
    """A local uvicorn server on a free port (the in-process test client buffers responses)."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", lifespan="off"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        yield conn
    finally:
        conn.close()
        server.should_exit = True
        thread.join(10)
        sock.close()
        assert not thread.is_alive(), "the test server did not stop"


def test_ac9_each_line_is_readable_before_the_streamer_has_finished(catalog):
    events = events_for(answer())
    gates = [threading.Event() for _ in events]
    timed_out, finished = [], threading.Event()

    def streamer(q):
        for i, e in enumerate(events):
            yield e
            if not gates[i].wait(5):
                timed_out.append(i)
                for g in gates:
                    g.set()
        finished.set()

    with serve(create_app(catalog, streamer=streamer)) as conn:
        conn.request("POST", "/ask/stream", body=json.dumps({"question": "hi"}),
                     headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        assert r.status == 200
        try:
            for i, e in enumerate(events):
                got = json.loads(r.readline())
                assert not timed_out, f"line {i} only arrived after the streamer gave up waiting"
                assert not finished.is_set()
                assert got["type"] == e["type"]
                gates[i].set()
        finally:
            for g in gates:
                g.set()


# ------------------------------------------------------------------ the default app

def fake_claude():
    claude = Claude(route=resp(hand_off()))

    def gather(kw):
        if isinstance(kw["messages"][-1]["content"], str):
            return resp(course("c", "CSE 311"))
        return done_gathering()

    class Endless(list):
        def pop(self, *_):
            return gather

        def __bool__(self):
            return True

    claude.gather = Endless()
    claude.write = FakeStream(["CSE 311 is Found I [1]."])  # replayable
    return claude


def test_contract_default_app_shares_one_orchestrator_built_on_first_use(catalog, monkeypatch):
    claude = fake_claude()
    fake = patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    c = client(catalog)
    assert fake.built == []
    ask = c.post("/ask", json={"question": "What is CSE 311?"})
    assert ask.status_code == 200, ask.text
    built = len(fake.built)
    assert built >= 1
    got = lines(c.post("/ask/stream", json={"question": "What is CSE 311?"}))
    assert len(fake.built) == built
    assert got[-1] == {"type": "done", "result": ask.json()}
    assert [x.get("stage") for x in got if x["type"] == "status"] == ["lookup", "course", "write"]
    assert "".join(x["text"] for x in got if x["type"] == "delta") == "CSE 311 is Found I [1]."
    assert claude.kinds() == ["route", "gather", "gather", "write"] * 2
    assert ask.json()["tool_calls"] == [
        {"name": "get_course", "input": {"course_id": "CSE 311"}, "ok": True}]
    # the advisor works over the app's own catalog
    first = claude.calls("gather")
    assert first[0]["tools"] == toolbox(catalog_path=catalog).schemas()
    assert '"title": "Found I"' in first[1]["messages"][-1]["content"][0]["content"]


def test_contract_default_app_history_reaches_the_route_call(catalog, monkeypatch):
    claude = Claude(route=resp(text("CHAT: Sure.")))
    patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    got = lines(client(catalog).post("/ask/stream",
                                     json={"question": "thanks", "history": HISTORY}))
    assert [x["type"] for x in got] == ["done"]
    assert got[0]["result"]["status"] == "chat" and got[0]["result"]["answer"] == "Sure."
    assert claude.calls("route")[0]["messages"] == [
        user("Plan AU2026 to SP2030"), bot("Here it is."), user("thanks")]


def test_ac14_missing_key_is_llm_not_configured_on_both_endpoints(catalog, monkeypatch):
    fake = patch_anthropic(monkeypatch, Claude())
    c = client(catalog)
    ask = c.post("/ask", json={"question": "hi"})
    assert ask.status_code == 503 and ask.json()["error"] == "llm_not_configured"
    got = lines(c.post("/ask/stream", json={"question": "hi"}))
    assert got == [{"type": "error", "error": "llm_not_configured",
                    "message": ask.json()["message"]}]
    assert fake.built == []


@pytest.mark.parametrize("where", ["route", "gather", "write_early", "write_late"])
def test_ac14_api_failure_in_the_default_app_sends_llm_error_last(catalog, monkeypatch, where):
    claude = fake_claude()
    if where == "route":
        claude.route = RuntimeError("boom")
    elif where == "gather":
        claude.gather = [RuntimeError("boom")]
    else:
        claude.write = FakeStream(["CSE 311 [1].", " x"], fail=0 if where == "write_early" else 1)
    patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    got = lines(client(catalog).post("/ask/stream", json={"question": "hi"}))
    assert got[-1]["type"] == "error" and got[-1]["error"] == "llm_error"
    assert [x["type"] for x in got].count("error") == 1
    assert "done" not in [x["type"] for x in got]
    assert ("delta" in [x["type"] for x in got]) is (where == "write_late")
