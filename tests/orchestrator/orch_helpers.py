"""Fakes for tests/orchestrator (spec: specs/orchestrator.md). No network, key or model.

`advisor.orchestrator` and `advisor.advisor_agent` are imported inside functions, so each test
fails on its own while they don't exist.
"""
import copy
import importlib
import json
from types import SimpleNamespace

import anthropic

from agent_helpers import (FakeRetriever, ScriptedClient, redacted_thinking, resp, text,
                           thinking, tool_use, two_chunks)
from advisor.tools import Toolbox

Q = "What does CSE 311 unlock?"


def orch_mod():
    return importlib.import_module("advisor.orchestrator")


def adv_mod():
    return importlib.import_module("advisor.advisor_agent")


def prompt(name):
    """A prompt constant. The spec doesn't say which of the two modules exports each one."""
    for mod in (orch_mod(), adv_mod()):
        if hasattr(mod, name):
            return getattr(mod, name)
    raise AssertionError(f"{name} is exported by neither module")


def hand_off(agent="advisor", id="h1"):
    return tool_use(id, "hand_off", {"agent": agent})


def done_gathering():
    return resp(text("DONE"))


def course(id="c1", cid="CSE 332"):
    return tool_use(id, "get_course", {"course_id": cid})


def unlocks(id="u1", cid="CSE 311"):
    return tool_use(id, "get_unlocks", {"course_id": cid})


def plan(id="p1"):
    return tool_use(id, "make_plan", {"start": "AU2026", "graduate_by": "SP2030",
                                      "max_credits": 18, "total_credits_earned": None})


def search(id="s1", query="admissions"):
    return tool_use(id, "search_knowledge", {"query": query})


def toolbox(**kw):
    kw.setdefault("retriever", FakeRetriever(two_chunks()))
    return Toolbox(**kw)


# ---------------------------------------------------------------- SDK-like stream

def ns(**kw):
    return SimpleNamespace(**kw)


class FakeStream:
    """What messages.stream(...) returns: a context manager over SDK-like events.

    pieces: the text deltas. `pulled` counts the pieces handed to the caller so far.
    stop_reason: None stands for a stream that ended early, so it has no message_delta or
    message_stop event and the final message carries no stop reason.
    fail: None, "enter", "final", or an int k (raise after k pieces).
    """

    def __init__(self, pieces=(), stop_reason="end_turn", fail=None, exc=None):
        self.pieces = list(pieces)
        self.stop_reason = stop_reason
        self.fail = fail
        self.exc = exc or RuntimeError("stream broke")
        self.pulled = 0
        self.entered = False
        self.exited = False

    def __enter__(self):
        if self.fail == "enter":
            raise self.exc
        self.entered = True
        return self

    def __exit__(self, *a):
        self.exited = True
        return False

    def _message(self):
        return ns(id="msg", type="message", role="assistant", stop_reason=self.stop_reason,
                  content=[thinking("secret reasoning"), text("".join(self.pieces))])

    def __iter__(self):
        yield ns(type="message_start", message=ns(content=[]))
        yield ns(type="content_block_start", index=0,
                 content_block=ns(type="thinking", thinking="", signature=""))
        yield ns(type="content_block_delta", index=0,
                 delta=ns(type="thinking_delta", thinking="secret reasoning [1]"))
        yield ns(type="thinking", thinking="secret reasoning [1]", snapshot="secret reasoning [1]")
        yield ns(type="content_block_delta", index=0,
                 delta=ns(type="signature_delta", signature="sig"))
        yield ns(type="content_block_stop", index=0, content_block=thinking("secret reasoning"))
        yield ns(type="content_block_start", index=1, content_block=ns(type="text", text=""))
        snapshot = ""
        for i, piece in enumerate(self.pieces):
            if self.fail == i:
                raise self.exc
            snapshot += piece
            self.pulled = i + 1
            yield ns(type="content_block_delta", index=1,
                     delta=ns(type="text_delta", text=piece))
            # the real SDK follows each raw delta with this convenience event
            yield ns(type="text", text=piece, snapshot=snapshot)
        if self.fail == len(self.pieces):
            raise self.exc
        yield ns(type="content_block_stop", index=1, content_block=text(snapshot))
        if self.stop_reason is None:
            return
        yield ns(type="message_delta", delta=ns(stop_reason=self.stop_reason), usage=ns())
        yield ns(type="message_stop", message=self._message())

    @property
    def text_stream(self):
        for e in self:
            if e.type == "text":
                yield e.text

    def get_final_message(self):
        if self.fail == "final":
            raise self.exc
        return self._message()


class Claude:
    """One fake for both agents, with one ordered log of every API call.

    route: the response (or an exception / callable) for calls offering hand_off.
    gather: responses (or exceptions) for the other create calls, in order.
    write: a FakeStream, a list of text pieces, or an exception raised by messages.stream.
    """

    def __init__(self, route=None, gather=(), write=None):
        self.route = route if route is not None else resp(hand_off())
        self.gather = list(gather)
        if isinstance(write, list):
            write = FakeStream(write)
        self.write = write
        self.log = []  # (kind, kwargs)
        self.messages = ns(create=self._create, stream=self._stream)

    def _create(self, **kw):
        kw = copy.deepcopy(kw)
        is_route = [t.get("name") for t in kw.get("tools", [])] == ["hand_off"]
        self.log.append(("route" if is_route else "gather", kw))
        if is_route:
            item = self.route
        else:
            assert self.gather, "unscripted advisor API call"
            item = self.gather.pop(0)
        if isinstance(item, BaseException):
            raise item
        if callable(item):
            return item(kw)
        return item

    def _stream(self, **kw):
        self.log.append(("write", copy.deepcopy(kw)))
        if isinstance(self.write, BaseException):
            raise self.write
        assert self.write is not None, "unscripted write call"
        return self.write

    def kinds(self):
        return [k for k, _ in self.log]

    def calls(self, kind):
        return [kw for k, kw in self.log if k == kind]


def make(claude, tb=None, agents=None, advisor_kw=None, **kw):
    """Orchestrator over the real AdvisorAgent, both using `claude`."""
    if agents is None:
        agents = [adv_mod().AdvisorAgent(tb or toolbox(), client=claude, **(advisor_kw or {}))]
    return orch_mod().Orchestrator(agents, client=claude, **kw)


def run(claude, question=Q, history=None, **kw):
    return list(make(claude, **kw).stream(question, history))


def scripted(written, gather=None, route=None):
    """A hand-off with one get_course lookup (one source) and `written` pieces."""
    return Claude(route=route, write=written,
                  gather=[resp(course()), done_gathering()] if gather is None else gather)


def statuses(events):
    return [e["stage"] for e in events if e["type"] == "status"]


def deltas(events):
    return [e["text"] for e in events if e["type"] == "delta"]


def final(events):
    assert [e["type"] for e in events].count("done") == 1, events
    assert events[-1]["type"] == "done"
    return events[-1]["answer"]


def agent_answer(final_text, gather=(), question=Q, history=None, tb=None, **kw):
    """The oracle: what today's Agent.ask gives for the same tools and final text."""
    from advisor.agent import Agent
    client = ScriptedClient(list(gather) + [resp(text(final_text))])
    return Agent(tb or toolbox(), client=client, **kw).ask(question, history)


class FakeAgent:
    """A second kind of agent: name, description, gather."""

    def __init__(self, name, description=None, stages=(), sources=(), tool_calls=(),
                 step_limit=False):
        self.name = name
        self.description = description or f"Handles {name} things."
        self.stages, self.sources = list(stages), list(sources)
        self.tool_calls, self.step_limit = list(tool_calls), step_limit
        self.calls = []

    def gather(self, messages):
        self.calls.append(copy.deepcopy(messages))
        yield from self.stages
        yield adv_mod().Findings(sources=list(self.sources), tool_calls=list(self.tool_calls),
                                 step_limit=self.step_limit)


class FakeAnthropicModule:
    """Stands in for the `anthropic` module at the two patch points."""

    def __init__(self, claude):
        self.built = []
        outer = self

        class Anthropic:
            def __init__(self, *a, **kw):
                outer.built.append(self)
                self.messages = claude.messages

        self.Anthropic = Anthropic

    def __getattr__(self, name):
        return getattr(anthropic, name)


def patch_anthropic(monkeypatch, claude):
    fake = FakeAnthropicModule(claude)
    monkeypatch.setattr(orch_mod(), "anthropic", fake)
    monkeypatch.setattr(adv_mod(), "anthropic", fake)
    return fake


def write_message(claude):
    (kw,) = claude.calls("write")
    return kw["messages"][-1]["content"]


def jd(x):
    return json.dumps(x, ensure_ascii=False)
