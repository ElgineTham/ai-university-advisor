"""Agent.ask with history and CHAT replies (specs/chat-page.md: AC-1..4, 13, 14, 18, 23)."""
import copy
import inspect

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT, Agent, AgentAnswer
from advisor.knowledge.answer import REFUSAL_MESSAGE

from chat_helpers import (BROKEN, bot, exchanges, make_agent, resp, text, tool_use, user)

COURSE = tool_use("t1", "get_course", {"course_id": "CSE 332"})


def first_messages(history, question="next?"):
    agent, client = make_agent()
    agent.ask(question, history)
    return client.calls[0]["messages"]


def test_contract_ask_signature():
    p = inspect.signature(Agent.ask).parameters
    assert list(p) == ["self", "question", "history"]
    assert p["history"].default is None


def test_ac1_no_history_none_and_empty_send_identical_calls():
    calls = []
    for args in (("hi",), ("hi", None), ("hi", [])):
        agent, client = make_agent()
        assert isinstance(agent.ask(*args), AgentAnswer)
        calls.append(client.calls)
    assert calls[0] == calls[1] == calls[2]
    assert len(calls[0]) == 1
    assert calls[0][0]["messages"] == [user("hi")]
    assert set(calls[0][0]) == {"model", "max_tokens", "system", "tools", "messages"}
    assert calls[0][0]["system"] == AGENT_SYSTEM_PROMPT


def test_ac1_history_keyword_is_accepted():
    agent, client = make_agent()
    agent.ask("hi", history=[user("a"), bot("b")])
    assert client.calls[0]["messages"] == [user("a"), bot("b"), user("hi")]


def test_ac2_history_precedes_question_with_markers_removed():
    got = first_messages([user("Plan AU2026 to SP2030"), bot("Here it is [1] [2].")],
                         "  what if I take summers?  ")
    assert got == [user("Plan AU2026 to SP2030"), bot("Here it is."),
                   user("what if I take summers?")]


def test_ac2_contents_are_stripped_and_order_is_oldest_first():
    got = first_messages([user("  one \n"), bot("\n two  "), user(" three"), bot("four ")])
    assert got == [user("one"), bot("two"), user("three"), bot("four"), user("next?")]


def test_ac2_only_numeric_markers_in_assistant_content_are_removed():
    got = first_messages([user("what is [1]?"), bot("A [1], B[2][3]\n[10] end [n] [a] [1a]")])
    assert got[0] == user("what is [1]?")
    assert got[1] == bot("A, B end [n] [a] [1a]")


def test_ac2_history_stays_in_front_during_the_tool_loop():
    agent, client = make_agent(resp(COURSE), resp(text("Data structures [1].")))
    agent.ask("next?", [user("a"), bot("b [4]")])
    assert len(client.calls) == 2
    msgs = client.calls[1]["messages"]
    assert msgs[:3] == [user("a"), bot("b"), user("next?")]
    assert [m["role"] for m in msgs[3:]] == ["assistant", "user"]


def test_ac3_source_numbers_start_at_1_with_history():
    agent, client = make_agent(resp(COURSE), resp(text("It is CSE 332 [1].")))
    a = agent.ask("and CSE 332?", [user("a"), bot("b [1] [2] [7]")])
    assert [s.n for s in a.sources] == [1]
    assert [s.n for s in a.citations] == [1]
    assert client.calls[1]["messages"][-1]["content"][0]["content"].startswith("[1] ")
    assert a.status == "answered"


def test_ac3_history_numbers_are_not_valid_citations_for_the_new_reply():
    agent, _ = make_agent(resp(text("As before [1].")))
    a = agent.ask("again?", [user("a"), bot("b [1]")])
    assert (a.status, a.refusal_reason, a.citations) == ("refused", "uncited", [])


def test_contract_step_limit_unchanged_with_history():
    agent, client = make_agent(resp(COURSE))
    a = agent.ask("loop?", exchanges(10))
    assert len(client.calls) == 6
    assert (a.status, a.refusal_reason) == ("refused", "step_limit")


def test_ac23_history_is_not_mutated():
    history = [user("  padded  "), bot("  Here [1].  "), user("x"), bot("[1]")]
    snapshot = copy.deepcopy(history)
    items = list(history)
    agent, _ = make_agent(resp(COURSE), resp(text("ok [1]")))
    agent.ask("next?", history)
    assert history == snapshot
    assert len(history) == len(items) and all(a is b for a, b in zip(history, items))


@pytest.mark.parametrize("content", ["[1]", "[1] [2]", "  [12][3]  "])
def test_ac23_marker_only_assistant_message_becomes_no_text(content):
    got = first_messages([user("a"), bot(content)])
    assert got == [user("a"), bot("(no text)"), user("next?")]


# ------------------------------------------------------------------ AC-13 / AC-18

@pytest.mark.parametrize("history", [h for _, h in BROKEN], ids=[i for i, _ in BROKEN])
def test_ac13_broken_history_raises_value_error_without_api_call(history):
    agent, client = make_agent()
    with pytest.raises(ValueError):
        agent.ask("next?", history)
    assert client.calls == []


def test_ac13_tuple_is_not_a_list():
    agent, client = make_agent()
    with pytest.raises(ValueError):
        agent.ask("next?", (user("a"), bot("b")))
    assert client.calls == []


def test_ac18_20_messages_accepted():
    got = first_messages(exchanges(10))
    assert got == exchanges(10) + [user("next?")]


@pytest.mark.parametrize("length", [21, 22])
def test_ac18_more_than_20_messages_rejected(length):
    agent, client = make_agent()
    with pytest.raises(ValueError):
        agent.ask("next?", exchanges(11)[:length])
    assert client.calls == []


def test_ac18_exact_content_limits_accepted_after_stripping():
    got = first_messages([user("  " + "u" * 1000 + " \n"), bot("\n " + "a" * 12000 + "  ")])
    assert got[:2] == [user("u" * 1000), bot("a" * 12000)]


@pytest.mark.parametrize("history", [[user("u" * 1001), bot("b")], [user("a"), bot("a" * 12001)]],
                         ids=["user", "assistant"])
def test_ac18_one_over_the_limit_rejected(history):
    agent, client = make_agent()
    with pytest.raises(ValueError):
        agent.ask("next?", history)
    assert client.calls == []


def test_ac18_user_limit_counts_code_points():
    emoji = "\U0001F600"
    got = first_messages([user(emoji * 1000), bot("b")])
    assert got[0] == user(emoji * 1000)
    agent, client = make_agent()
    with pytest.raises(ValueError):
        agent.ask("next?", [user(emoji * 1001), bot("b")])
    assert client.calls == []


def test_ac2_leading_marker_leaves_no_leading_space():
    got = first_messages([user("a"), bot("[1] Sure thing.")])
    assert got == [user("a"), bot("Sure thing."), user("next?")]


# ------------------------------------------------------------------ AC-4 / AC-14

def reply(raw, history=None):
    agent, _ = make_agent(resp(text(raw)))
    return agent.ask("hi", history)


@pytest.mark.parametrize("raw,answer", [
    ("CHAT: You're welcome!", "You're welcome!"),
    ("CHAT You're welcome!", "You're welcome!"),
    ("CHAT:You're welcome!", "You're welcome!"),
    ("  CHAT ::  \n Hello.  ", "Hello."),
    ("CHAT\n\nHello.", "Hello."),
    ("CHAT: REFUSE and ASK are words.", "REFUSE and ASK are words."),
])
def test_ac4_chat_reply(raw, answer):
    a = reply(raw)
    assert (a.status, a.answer, a.refusal_reason, a.citations) == ("chat", answer, None, [])
    assert a.raw == raw


def test_ac4_chat_works_with_history():
    a = reply("CHAT: You're welcome!", [user("a"), bot("b")])
    assert (a.status, a.answer) == ("chat", "You're welcome!")


def test_ac4_chat_is_checked_before_citations():
    agent, _ = make_agent(resp(COURSE), resp(text("CHAT: Glad to help [1].")))
    a = agent.ask("thanks")
    assert (a.status, a.answer, a.citations) == ("chat", "Glad to help [1].", [])
    assert len(a.sources) == 1 and len(a.tool_calls) == 1


@pytest.mark.parametrize("raw", ["CHATTING...", "CHAT_MODE: hi", "CHAT2 hi", "chat: hi",
                                 "Chat: hi", "Sure. CHAT: hi"])
def test_ac4_not_the_whole_word_chat_at_the_start(raw):
    a = reply(raw)
    assert (a.status, a.refusal_reason) == ("refused", "uncited")


@pytest.mark.parametrize("raw,status,reason", [("REFUSE CHAT: hi", "refused", "llm"),
                                               ("ASK: CHAT?", "clarify", None)])
def test_contract_refuse_and_ask_are_checked_first(raw, status, reason):
    a = reply(raw)
    assert (a.status, a.refusal_reason) == (status, reason)


def assert_uncited(a):
    assert (a.status, a.refusal_reason, a.answer, a.citations) == (
        "refused", "uncited", REFUSAL_MESSAGE, [])


@pytest.mark.parametrize("raw", ["CHAT", "CHAT:", "  CHAT :: \n  ", "CHAT: " + "x" * 401])
def test_ac14_empty_or_too_long_chat_is_refused_uncited(raw):
    a = reply(raw)
    assert_uncited(a)
    assert a.raw == raw


@pytest.mark.parametrize("raw", ["CHAT: " + "x" * 400, "CHAT:    " + "x" * 400 + "   \n"],
                         ids=["plain", "padded"])
def test_ac14_400_characters_accepted(raw):
    a = reply(raw)
    assert (a.status, a.answer) == ("chat", "x" * 400)
