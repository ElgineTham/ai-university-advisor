"""AC-30: the written reply's final stop_reason (specs/orchestrator.md, sections 2 and 3)."""
import pytest

from advisor.knowledge.errors import LLMError

from agent_helpers import resp
from orch_helpers import (Q, FakeStream, agent_answer, course, deltas, final, make,
                          patch_anthropic, run, scripted)
from test_orch_api import catalog, client, fake_claude, lines  # noqa: F401

INCOMPLETE = [None, "refusal"]
COMPLETE = ["end_turn", "max_tokens"]

# Written pieces after which no delta may have been sent.
BEFORE = {
    "no_text": [],
    "uncited": ["I cannot help with that."],
    "refuse_word": ["REFUSE"],
    "unfinished_citation": ["Yes [1"],
}
# Written pieces that are sent as deltas (the lookup gives source [1]).
AFTER = {"one_delta": ["CSE 332 needs it [1]."], "two_deltas": ["CSE 332 [1].", " And more"]}


@pytest.mark.parametrize("pieces", BEFORE.values(), ids=list(BEFORE))
@pytest.mark.parametrize("stop_reason", INCOMPLETE, ids=repr)
def test_ac30_incomplete_reply_before_deltas_raises_llm_error(stop_reason, pieces):
    stream = FakeStream(pieces, stop_reason=stop_reason)
    seen = []
    with pytest.raises(LLMError):
        for e in make(scripted(stream)).stream(Q):
            seen.append(e)
    assert [e.get("stage") for e in seen] == ["lookup", "course", "write"]
    assert stream.exited


@pytest.mark.parametrize("pieces", AFTER.values(), ids=list(AFTER))
@pytest.mark.parametrize("stop_reason", INCOMPLETE, ids=repr)
def test_ac30_incomplete_reply_after_deltas_raises_llm_error(stop_reason, pieces):
    stream = FakeStream(pieces, stop_reason=stop_reason)
    seen = []
    with pytest.raises(LLMError):
        for e in make(scripted(stream)).stream(Q):
            seen.append(e)
    assert "".join(deltas(seen)) == "".join(pieces)  # they really came first
    assert all(e["type"] != "done" for e in seen)
    assert stream.exited


@pytest.mark.parametrize("pieces", [BEFORE["uncited"], AFTER["two_deltas"]],
                         ids=["before", "after"])
@pytest.mark.parametrize("stop_reason", INCOMPLETE, ids=repr)
def test_ac30_ask_raises_llm_error_too(stop_reason, pieces):
    with pytest.raises(LLMError):
        make(scripted(FakeStream(pieces, stop_reason=stop_reason))).ask(Q)


@pytest.mark.parametrize("pieces,sent", [
    (BEFORE["no_text"], False), (BEFORE["uncited"], False), (BEFORE["refuse_word"], False),
    (AFTER["one_delta"], True), (AFTER["two_deltas"], True),
], ids=["no_text", "uncited", "refuse_word", "one_delta", "two_deltas"])
@pytest.mark.parametrize("stop_reason", COMPLETE)
def test_ac30_end_turn_and_max_tokens_give_an_answer(stop_reason, pieces, sent):
    events = run(scripted(FakeStream(pieces, stop_reason=stop_reason)))
    a = final(events)
    assert a == agent_answer("".join(pieces), gather=[resp(course())])
    assert "".join(deltas(events)) == ("".join(pieces) if sent else "")


def _default_app(catalog, monkeypatch, pieces, stop_reason):
    claude = fake_claude()
    claude.write = FakeStream(pieces, stop_reason=stop_reason)
    patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    return client(catalog)


@pytest.mark.parametrize("pieces,sent", [
    (["I cannot help with that."], []),
    (["CSE 311 [1].", " And more"], ["CSE 311 [1].", " And more"]),
], ids=["before_deltas", "after_deltas"])
@pytest.mark.parametrize("stop_reason", INCOMPLETE, ids=repr)
def test_ac30_api_sends_an_llm_error_line_last(catalog, monkeypatch, stop_reason, pieces, sent):
    c = _default_app(catalog, monkeypatch, pieces, stop_reason)
    ask = c.post("/ask", json={"question": "hi"})
    assert ask.json()["error"] == "llm_error"
    got = lines(c.post("/ask/stream", json={"question": "hi"}))
    assert got[-1] == {"type": "error", "error": "llm_error", "message": ask.json()["message"]}
    assert [x["type"] for x in got[:-1]] == ["status"] * 3 + ["delta"] * len(sent)
    assert [x["text"] for x in got if x["type"] == "delta"] == sent


@pytest.mark.parametrize("stop_reason", COMPLETE)
def test_ac30_api_ends_with_done_for_a_complete_reply(catalog, monkeypatch, stop_reason):
    c = _default_app(catalog, monkeypatch, ["CSE 311 [1].", " And more"], stop_reason)
    got = lines(c.post("/ask/stream", json={"question": "hi"}))
    assert got[-1]["type"] == "done"
    assert got[-1]["result"]["answer"] == "CSE 311 [1]. And more"
    assert got[-1]["result"]["status"] == "answered"
