"""Orchestrator: routing, gathering, writing, events (specs/orchestrator.md, section 2)."""
import copy
import inspect
import json
import threading

import anthropic
import pytest
from anthropic.resources.messages import Messages

from advisor.agent import OFF_TOPIC_MESSAGE, Agent, AgentAnswer
from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.knowledge.errors import LLMError, LLMNotConfigured

from agent_helpers import (ScriptedClient, SpyToolbox, mk_source, resp, text,
                           thinking, tool_use)
from chat_helpers import BROKEN, exchanges
from orch_helpers import (Q, Claude, FakeAgent, FakeStream, adv_mod, agent_answer, course,
                          deltas, done_gathering, final, hand_off, make, orch_mod,
                          patch_anthropic, plan, prompt, run, scripted, search, statuses,
                          toolbox, unlocks, write_message)

HISTORY = [{"role": "user", "content": "  Plan AU2026 to SP2030 "},
           {"role": "assistant", "content": "Here it is [1] [2]."},
           {"role": "user", "content": "thanks"},
           {"role": "assistant", "content": "[1]"}]
CLEANED = [{"role": "user", "content": "Plan AU2026 to SP2030"},
           {"role": "assistant", "content": "Here it is."},
           {"role": "user", "content": "thanks"},
           {"role": "assistant", "content": "(no text)"}]


# ------------------------------------------------------------------ contract

def test_contract_signatures():
    cls = orch_mod().Orchestrator
    params = inspect.signature(cls).parameters
    # specs/major-choice.md adds `major` and `other_majors`.
    assert list(params)[:4] == ["agents", "client", "model", "max_tokens"]
    assert set(list(params)[4:]) == {"major", "other_majors"}
    assert [params[n].default for n in list(params)[1:4]] == [None, None, 8192]
    for name in ("stream", "ask"):
        p = inspect.signature(getattr(cls, name)).parameters
        assert list(p) == ["self", "question", "history"]
        assert p["history"].default is None


def test_contract_ask_returns_the_streams_answer():
    a = make(scripted(["CSE 332 needs CSE 311 [1]."])).ask(Q)
    b = final(run(scripted(["CSE 332 needs CSE 311 [1]."])))
    assert isinstance(a, AgentAnswer) and a == b
    assert a.question == Q


# ------------------------------------------------------------------ AC-1, direct replies

def test_ac1_thanks_is_answered_directly_with_one_call():
    claude = Claude(route=resp(text("CHAT: You're welcome!")))
    events = run(claude, "Thanks!")
    assert [e["type"] for e in events] == ["done"]
    a = events[0]["answer"]
    assert (a.status, a.answer, a.refusal_reason) == ("chat", "You're welcome!", None)
    assert a.citations == [] and a.sources == [] and a.tool_calls == []
    assert claude.kinds() == ["route"]


@pytest.mark.parametrize("reply", [
    "CHAT: Hello.", "  \n CHAT Hello.", "CHAT", "CHAT: " + "x" * 400, "CHAT: " + "x" * 401,
    "REFUSE", "REFUSE personal records", "OFFTOPIC", "OFFTOPIC: weather",
    "ASK: Which quarter do you start?", "ASK Which quarter?",
], ids=lambda r: r[:30])
def test_ac1_direct_words_give_the_same_answer_as_agent_ask(reply):
    claude = Claude(route=resp(thinking(), text(reply)))
    events = run(claude, "hello")
    assert [e["type"] for e in events] == ["done"]
    assert events[0]["answer"] == agent_answer(reply, question="hello")
    assert events[0]["answer"].sources == [] and events[0]["answer"].tool_calls == []
    assert claude.kinds() == ["route"]


def test_ac1_offtopic_and_refuse_use_the_fixed_messages():
    a = final(run(Claude(route=resp(text("OFFTOPIC")))))
    assert (a.status, a.refusal_reason, a.answer) == ("refused", "off_topic", OFF_TOPIC_MESSAGE)
    b = final(run(Claude(route=resp(text("REFUSE")))))
    assert (b.status, b.refusal_reason, b.answer) == ("refused", "llm", REFUSAL_MESSAGE)


# ------------------------------------------------------------------ AC-16

@pytest.mark.parametrize("reply", [
    "You need 180 credits.", "CHATTING is fun", "ASKING now", "REFUSED", "OFFTOPICS",
    "chat: hi", "Sure. CHAT", "CHAT_ hi", "CHAT2", "",
], ids=repr)
def test_ac16_route_text_with_no_known_word_goes_to_the_first_agent_unshown(reply):
    first, second = FakeAgent("alpha"), FakeAgent("beta")
    claude = Claude(route=resp(text(reply)), write=["Nothing found."])
    events = run(claude, agents=[first, second])
    assert len(first.calls) == 1 and second.calls == []
    assert claude.kinds() == ["route", "write"]
    assert statuses(events) == ["lookup", "write"]
    assert deltas(events) == []
    a = final(events)
    assert (a.status, a.refusal_reason) == ("refused", "uncited")
    assert a.raw == "Nothing found."
    if reply:
        assert reply not in write_message(claude)


def test_ac16_unknown_agent_name_goes_to_the_first_agent():
    first, second = FakeAgent("alpha"), FakeAgent("beta")
    run(Claude(route=resp(hand_off("appointments")), write=["x"]), agents=[first, second])
    assert len(first.calls) == 1 and second.calls == []


@pytest.mark.parametrize("words", ["CHAT: hi there", "REFUSE", "OFFTOPIC", "ASK: when?"])
def test_ac16_text_next_to_hand_off_is_ignored(words):
    for blocks in ((text(words), hand_off()), (hand_off(), text(words))):
        claude = scripted(["CSE 332 needs it [1]."], route=resp(*blocks))
        a = final(run(claude))
        assert a.status == "answered" and a.answer == "CSE 332 needs it [1]."
        assert claude.kinds() == ["route", "gather", "gather", "write"]


# ------------------------------------------------------------------ AC-7

def test_ac7_hand_off_tool_lists_both_agents():
    a, b = FakeAgent("alpha", "Looks up courses zq1."), FakeAgent("beta", "Books times zq2.")
    claude = Claude(route=resp(text("CHAT: hi")))
    run(claude, agents=[a, b])
    (tool,) = claude.calls("route")[0]["tools"]
    assert tool["name"] == "hand_off"
    schema = tool["input_schema"]
    assert schema["type"] == "object"
    assert list(schema["properties"]) == ["agent"] and schema["required"] == ["agent"]
    agent_prop = schema["properties"]["agent"]
    assert agent_prop["type"] == "string" and agent_prop["enum"] == ["alpha", "beta"]
    described = tool.get("description", "") + "\n" + agent_prop.get("description", "")
    for needle in ("alpha", "Looks up courses zq1.", "beta", "Books times zq2."):
        assert needle in described


@pytest.mark.parametrize("chosen", ["alpha", "beta"])
def test_ac7_only_the_chosen_agent_gathers(chosen):
    agents = {n: FakeAgent(n) for n in ("alpha", "beta")}
    run(Claude(route=resp(hand_off(chosen)), write=["x"]), agents=list(agents.values()))
    assert {n: len(a.calls) for n, a in agents.items()} == {
        "alpha": int(chosen == "alpha"), "beta": int(chosen == "beta")}


def test_ac7_the_first_of_several_hand_offs_is_used():
    a, b = FakeAgent("alpha"), FakeAgent("beta")
    run(Claude(route=resp(hand_off("beta", "1"), hand_off("alpha", "2")), write=["x"]),
        agents=[a, b])
    assert a.calls == [] and len(b.calls) == 1


# ------------------------------------------------------------------ AC-2, AC-4, AC-5

def test_ac2_plan_question_statuses_deltas_answer_citations_and_tool_calls():
    pieces = ["Your plan fits [1]", ". It starts in ", "Autumn 2026."]
    claude = Claude(gather=[resp(plan()), done_gathering()], write=pieces)
    events = run(claude, "Make me a plan from autumn 2026 to spring 2030.")
    kinds = [e["type"] for e in events]
    assert statuses(events) == ["lookup", "plan", "write"]
    assert kinds[:3] == ["status"] * 3 and kinds[-1] == "done"
    assert set(kinds[3:-1]) == {"delta"}
    a = final(events)
    assert "".join(deltas(events)).strip() == a.answer == "".join(pieces)
    assert a == agent_answer("".join(pieces), gather=[resp(plan())],
                             question="Make me a plan from autumn 2026 to spring 2030.")
    assert [s.n for s in a.citations] == [1]
    assert a.citations[0].title == "Degree planner: AU2026 to SP2030"
    assert [t.name for t in a.tool_calls] == ["make_plan"]
    assert claude.kinds() == ["route", "gather", "gather", "write"]
    for e in events:
        assert set(e) == {"status": {"type", "stage"}, "delta": {"type", "text"},
                          "done": {"type", "answer"}}[e["type"]]


def test_ac2_each_status_comes_before_the_work_it_names():
    spy = SpyToolbox(toolbox())
    claude = scripted(["Yes [1]."])
    it = make(claude, tb=spy).stream(Q)
    assert next(it) == {"type": "status", "stage": "lookup"}
    assert claude.kinds() == ["route"]
    assert next(it) == {"type": "status", "stage": "course"}
    assert spy.runs == []
    assert next(it) == {"type": "status", "stage": "write"}
    assert claude.kinds() == ["route", "gather", "gather"]
    assert next(it)["type"] == "delta"
    assert claude.kinds()[-1] == "write"


def test_ac4_route_and_write_call_arguments_are_exact():
    claude = scripted(["Yes [1]."])
    run(claude)
    (route,), (write,) = claude.calls("route"), claude.calls("write")
    assert set(route) == {"model", "max_tokens", "system", "tools", "messages", "output_config"}
    assert [t["name"] for t in route["tools"]] == ["hand_off"]
    assert route["system"] == prompt("ROUTE_PROMPT")
    assert route["messages"] == [{"role": "user", "content": Q}]
    assert set(write) == {"model", "max_tokens", "system", "messages", "output_config"}
    assert write["system"] == prompt("WRITE_PROMPT")
    for kw in (route, write):
        assert kw["max_tokens"] == 8192
        assert kw["output_config"] == {"effort": "low"}
    for kw in claude.calls("gather"):
        assert kw["tools"] == toolbox().schemas()


def test_ac4_custom_max_tokens_is_sent_on_route_and_write():
    claude = scripted(["Yes [1]."])
    run(claude, max_tokens=123)
    assert claude.calls("route")[0]["max_tokens"] == 123
    assert claude.calls("write")[0]["max_tokens"] == 123


def test_ac4_all_kwargs_bind_to_the_installed_sdk():
    claude = Claude(gather=[resp(search()), resp(course()), done_gathering()],
                    write=["Yes [1]."])
    run(claude, history=copy.deepcopy(HISTORY))
    assert claude.kinds() == ["route", "gather", "gather", "gather", "write"]
    for kind, kw in claude.log:
        method = Messages.stream if kind == "write" else Messages.create
        inspect.signature(method).bind(None, **kw)


def test_ac5_write_message_is_the_question_and_every_source_with_its_number():
    rounds = [resp(search()), resp(course())]
    claude = Claude(gather=rounds + [done_gathering()], write=["Yes [1]."])
    a = final(run(claude, f"  {Q}  "))
    assert len(a.sources) == 3
    body = "\n\n".join(s.text for s in a.sources)
    assert [s.text[:3] for s in a.sources] == ["[1]", "[2]", "[3]"]
    assert claude.calls("write")[0]["messages"] == [
        {"role": "user", "content": f"{Q}\n\n<tool_results>\n{body}\n</tool_results>"}]


def test_ac5_advisor_text_never_reaches_the_writer_or_the_student():
    claude = Claude(gather=[resp(text("SECRETPREAMBLE"), course()),
                            resp(text("SECRETDRAFT [1]"))],
                    write=["Real answer [1]."])
    events = run(claude)
    assert "SECRET" not in repr(claude.calls("write"))
    assert "SECRET" not in repr(events)


def test_contract_history_is_cleaned_for_route_gather_and_write():
    history = copy.deepcopy(HISTORY)
    claude = scripted(["Yes [1]."])
    a = final(run(claude, "  and summers? ", history=history))
    assert history == HISTORY  # AC-19: not mutated
    q = {"role": "user", "content": "and summers?"}
    assert claude.calls("route")[0]["messages"] == CLEANED + [q]
    assert claude.calls("gather")[0]["messages"] == CLEANED + [q]
    written = claude.calls("write")[0]["messages"]
    assert written[:-1] == CLEANED
    assert written[-1] == {"role": "user", "content":
                           f"and summers?\n\n<tool_results>\n{a.sources[0].text}\n</tool_results>"}
    assert a.question == "and summers?"


@pytest.mark.parametrize("history", [None, []])
def test_contract_no_history_means_one_user_message(history):
    claude = scripted(["Yes [1]."])
    run(claude, history=history)
    assert claude.calls("route")[0]["messages"] == [{"role": "user", "content": Q}]
    assert len(claude.calls("write")[0]["messages"]) == 1


# ------------------------------------------------------------------ AC-6

def test_ac6_no_agent_starts_until_the_route_call_has_returned():
    entered, release = threading.Event(), threading.Event()

    def slow_route(kw):
        entered.set()
        assert release.wait(10)
        return resp(hand_off())

    agent = FakeAgent("advisor")
    claude = Claude(route=slow_route, write=["x"])
    orch = make(claude, agents=[agent])
    worker = threading.Thread(target=lambda: list(orch.stream(Q)), daemon=True)
    worker.start()
    try:
        assert entered.wait(10)
        threading.Event().wait(0.3)
        assert agent.calls == [] and claude.kinds() == ["route"]
    finally:
        release.set()
        worker.join(10)
    assert len(agent.calls) == 1


# ------------------------------------------------------------------ AC-17, AC-18

def test_ac17_max_steps_rounds_then_write():
    rounds = [resp(course(f"c{i}")) for i in range(5)]
    claude = Claude(gather=rounds + [done_gathering()], write=["Yes [5]."])
    a = final(run(claude))
    assert a.status == "answered" and [s.n for s in a.citations] == [5]
    assert claude.kinds() == ["route"] + ["gather"] * 6 + ["write"]


def test_ac17_one_round_more_is_todays_step_limit_refusal_with_no_write():
    rounds = [resp(course(f"c{i}")) for i in range(6)]
    claude = Claude(gather=rounds, write=["never [1]"])
    events = run(claude)
    a = final(events)
    client = ScriptedClient(rounds)
    expected = Agent(toolbox(), client=client).ask(Q)
    assert a == expected
    assert (a.status, a.refusal_reason, a.answer) == ("refused", "step_limit", REFUSAL_MESSAGE)
    assert "write" not in claude.kinds()
    assert statuses(events) == ["lookup", "course"] and deltas(events) == []


def test_ac17_step_limit_from_any_agent_means_nothing_is_written():
    agent = FakeAgent("advisor", step_limit=True,
                      sources=[mk_source(1, "tool", "i", "T", None)])
    claude = Claude(write=["never [1]"])
    events = run(claude, agents=[agent])
    assert final(events).refusal_reason == "step_limit"
    assert claude.kinds() == ["route"] and statuses(events) == ["lookup"]


def test_ac18_no_tools_gives_a_write_call_with_no_results():
    claude = Claude(gather=[done_gathering()], write=["I found nothing."])
    events = run(claude)
    assert write_message(claude) == f"{Q}\n\n<tool_results>\nNo results.\n</tool_results>"
    assert statuses(events) == ["lookup", "write"]


def test_ac18_a_failed_tool_alone_appears_as_a_tool_error():
    tb = toolbox()
    claude = Claude(gather=[resp(course("e", "CSE 999")), done_gathering()],
                    write=["I could not find it."])
    a = final(run(claude, tb=tb))
    head = f"{Q}\n\n<tool_results>\nTool error: "
    tail = "\n</tool_results>"
    msg = write_message(claude)
    assert msg.startswith(head) and msg.endswith(tail), msg
    assert json.loads(msg[len(head):-len(tail)]) == tb.run(
        "get_course", {"course_id": "CSE 999"}).content
    assert "No results." not in msg
    assert [(t.name, t.ok) for t in a.tool_calls] == [("get_course", False)]


def test_ac18_sources_come_first_then_one_error_per_failed_call():
    claude = Claude(gather=[resp(course("e1", "CSE 999")), resp(course("ok")),
                            resp(tool_use("e2", "get_grades", {})), done_gathering()],
                    write=["Yes [1]."])
    a = final(run(claude))
    msg = write_message(claude)
    head = f"{Q}\n\n<tool_results>\n{a.sources[0].text}"
    assert msg.startswith(head), msg
    rest = msg[len(head):]
    assert rest.endswith("\n</tool_results>")
    errors = rest[: -len("\n</tool_results>")].split("Tool error: ")
    assert errors[0].strip() == ""
    assert [json.loads(e)["error"] for e in errors[1:]] == ["unknown_course", "unknown_tool"]
    assert [t.ok for t in a.tool_calls] == [False, True, False]
    assert all(t.name != "hand_off" for t in a.tool_calls)


# ------------------------------------------------------------------ AC-8 and the hold rule

def trace(pieces, gather=None):
    """Run event by event; return (deltas as (pieces pulled, text), answer, stream)."""
    stream = FakeStream(pieces)
    out, answer = [], None
    for e in make(scripted(stream, gather=gather)).stream(Q):
        if e["type"] == "delta":
            assert isinstance(e["text"], str) and e["text"] != ""
            out.append((stream.pulled, e["text"]))
        elif e["type"] == "done":
            answer = e["answer"]
    return out, answer, stream


def sent_by(out, pulled):
    return "".join(t for p, t in out if p <= pulled)


def test_ac8_nothing_is_sent_until_the_citation_is_complete():
    pieces = ["The plan ", "fits [", "1", "]. Take ", "CSE 121."]
    out, a, stream = trace(pieces)
    assert out[0][0] == 4
    assert out[0][1].startswith("The plan fits [1]")
    assert sent_by(out, 4) == "The plan fits [1]. Take "
    assert [p for p, _ in out] == [4, 5]  # the rest is sent as it arrives
    assert "".join(t for _, t in out) == a.answer == "".join(pieces)
    assert stream.exited, "the stream must be used as a context manager"


def test_contract_after_the_first_delta_text_is_sent_as_it_arrives():
    out, a, _ = trace(["A [1].", " B", " C", " D"])
    assert out == [(1, "A [1]."), (2, " B"), (3, " C"), (4, " D")]


@pytest.mark.parametrize("n,shown", [(0, False), (1, True), (2, True), (3, False)])
def test_ac13_only_a_source_number_from_1_to_the_last_releases_text(n, shown):
    gather = [resp(course("a"), unlocks("b")), done_gathering()]  # two sources
    written = f"Fact [{n}]."
    out, a, _ = trace(["Fact [", f"{n}]."], gather=gather)
    assert bool(out) is shown
    assert a == agent_answer(written, gather=gather[:1])
    if shown:
        assert "".join(t for _, t in out) == written


@pytest.mark.parametrize("pieces", [
    ["No citation at all."],
    ["Only a source that ", "doesn't exist [7", "]."],
    ["REFUSE ", "because [1]."],
    ["REF", "USE [1]"],
    ["OFFTOPIC [1]"],
    ["OFF", "TOPIC: [1] weather"],
    ["ASK: which [1]", " quarter?"],
    ["CHAT: hello [1]"],
    ["CH", "AT [1] hi"],
    ["  \n", "CHAT [1]"],
    ["CHAT"],
    [],
    ["see [", "below] and [1"],
], ids=repr)
def test_ac13_uncited_and_special_replies_send_no_deltas_and_match_agent_ask(pieces):
    out, a, _ = trace(pieces)
    assert out == []
    assert a == agent_answer("".join(pieces), gather=[resp(course())])


@pytest.mark.parametrize("pieces", [
    ["CHAT", "TING is fine [1]."],
    ["REFUSED", " before [1]."],
    ["ASKING [1]."],
    ["OFFTOPIC", "S are fun [1]."],
    ["chat [1] lower case"],
    ["Please do not REFUSE or CHAT [1]."],
], ids=repr)
def test_ac13_words_that_only_look_special_are_sent(pieces):
    out, a, _ = trace(pieces)
    assert a.status == "answered"
    assert "".join(t for _, t in out).strip() == a.answer == "".join(pieces)


def test_ac8_an_unfinished_bracket_at_the_end_is_held():
    pieces = ["A [1]. More [", "1", "2", "] here."]
    out, a, _ = trace(pieces)
    for pulled, _t in out:
        if pulled < len(pieces):
            assert not sent_by(out, pulled).rstrip().endswith(("[", "[1", "[12")), out
    assert sent_by(out, 1).startswith("A [1]. More")
    assert "".join(t for _, t in out).strip() == a.answer == "".join(pieces)


def test_ac20_see_below_is_released_once_it_is_clearly_not_a_citation():
    pieces = ["Sure [1]. ", "[", "see below", "] ok"]
    out, a, _ = trace(pieces)
    assert not sent_by(out, 2).rstrip().endswith("[")
    assert "[see below" in sent_by(out, 3)
    assert "".join(t for _, t in out) == a.answer == "Sure [1]. [see below] ok"


@pytest.mark.parametrize("pieces", [["Yes [1]. See [1"], ["Yes [1]. See ", "[", "1"],
                                    ["Yes [1]. See ", "["], ["Yes [1]. See [12"]], ids=repr)
def test_ac20_an_unfinished_bracket_at_the_very_end_is_not_lost(pieces):
    out, a, _ = trace(pieces)
    assert "".join(t for _, t in out).strip() == a.answer == "".join(pieces)


def test_ac20_quotes_line_breaks_and_emoji_split_across_pieces_arrive_intact():
    pieces = ['He said "go', '" [1].\n', "\n- caf\u00e9 \\ ", "\U0001F468\u200d",
              "\U0001F4BB", "\r\nend ", "\ud83c\udf93".encode("utf-16", "surrogatepass")
              .decode("utf-16")]
    out, a, _ = trace(pieces)
    assert "".join(t for _, t in out).strip() == a.answer == "".join(pieces).strip()


def test_contract_joined_deltas_stripped_equal_the_answer_with_padding():
    out, a, _ = trace(["  \n", "Yes [1].", "\n\n"])
    assert "".join(t for _, t in out).strip() == a.answer == "Yes [1]."


def test_contract_thinking_is_never_sent():
    out, a, _ = trace(["Yes [1]."])
    assert "secret reasoning" not in "".join(t for _, t in out) + a.answer + str(a.raw)


def test_ac21_a_reply_cut_off_by_max_tokens_gives_the_text_received():
    cut = "Your plan fits [1]. Autumn 2026: CSE 1"
    stream = FakeStream(["Your plan fits [1]. ", "Autumn 2026: CSE 1"], stop_reason="max_tokens")
    events = run(scripted(stream))
    a = final(events)
    assert a.status == "answered" and a.answer == cut
    assert "".join(deltas(events)) == cut


# ------------------------------------------------------------------ AC-24

def test_ac24_two_stages_the_same_in_a_row_give_one_status():
    agent = FakeAgent("advisor", stages=["lookup", "plan", "plan", "search", "plan", "write"])
    events = run(Claude(write=["x"]), agents=[agent])
    assert statuses(events) == ["lookup", "plan", "search", "plan", "write"]


def test_ac24_two_course_lookups_give_one_course_status():
    claude = Claude(gather=[resp(course("a")), resp(unlocks("b")), done_gathering()],
                    write=["x"])
    assert statuses(run(claude)) == ["lookup", "course", "write"]


# ------------------------------------------------------------------ AC-12

BAD_QUESTIONS = ["", "   ", "x" * 1001, None, 5, ["hi"]]


@pytest.mark.parametrize("question", BAD_QUESTIONS, ids=lambda q: repr(q)[:20])
@pytest.mark.parametrize("method", ["stream", "ask"])
def test_ac12_bad_question_raises_when_called_with_no_api_call(question, method):
    with pytest.raises(ValueError):
        Agent(toolbox(), client=ScriptedClient([])).ask(question)  # same rule as today
    claude = Claude()
    orch = make(claude)
    with pytest.raises(ValueError):
        getattr(orch, method)(question)  # stream(...) is not iterated
    assert claude.log == []


@pytest.mark.parametrize("history", [h for _, h in BROKEN], ids=[n for n, _ in BROKEN])
def test_ac12_bad_history_raises_when_called_with_no_api_call(history):
    claude = Claude()
    orch = make(claude)
    with pytest.raises(ValueError):
        orch.stream("hi", history)
    with pytest.raises(ValueError):
        orch.ask("hi", history)
    assert claude.log == []


@pytest.mark.parametrize("question,history", [
    ("x" * 1000, None), ("  " + "x" * 1000 + " ", None), ("hi", exchanges(10)),
], ids=["1000", "1000_padded", "20_messages"])
def test_ac12_limits_themselves_are_accepted(question, history):
    claude = Claude(route=resp(text("CHAT: ok")))
    assert final(run(claude, question, history=history)).status == "chat"


@pytest.mark.parametrize("names", [[], ["a", "a"], ["a", "b", "a"]], ids=repr)
def test_ac12_empty_or_duplicate_agents_raise_value_error(names):
    claude = Claude()
    with pytest.raises(ValueError):
        orch_mod().Orchestrator([FakeAgent(n) for n in names], client=claude)
    assert claude.log == []


# ------------------------------------------------------------------ AC-14

API_ERRORS = [RuntimeError("boom"), anthropic.APIConnectionError(request=None)]


def consume(claude):
    seen = []
    with pytest.raises(LLMError):
        for e in make(claude).stream(Q):
            seen.append(e)
    assert all(e["type"] != "done" for e in seen)
    return seen


@pytest.mark.parametrize("exc", API_ERRORS, ids=["runtime", "connection"])
def test_ac14_failure_while_routing(exc):
    claude = Claude(route=exc)
    assert consume(claude) == []
    assert claude.kinds() == ["route"]


@pytest.mark.parametrize("exc", API_ERRORS, ids=["runtime", "connection"])
@pytest.mark.parametrize("round_", [0, 1])
def test_ac14_failure_while_gathering(exc, round_):
    claude = Claude(gather=[resp(course())] * round_ + [exc])
    seen = consume(claude)
    assert statuses(seen)[0] == "lookup"
    assert "write" not in claude.kinds()


@pytest.mark.parametrize("fail", ["call", "enter", 0, 1, 2, "final"])
@pytest.mark.parametrize("exc", API_ERRORS, ids=["runtime", "connection"])
def test_ac14_failure_while_writing_before_or_after_deltas(exc, fail):
    write = exc if fail == "call" else FakeStream(["Yes [1].", " More."], fail=fail, exc=exc)
    claude = scripted(write)
    seen = consume(claude)
    assert statuses(seen) == ["lookup", "course", "write"]
    if fail in (1, 2):
        assert "".join(deltas(seen)).startswith("Yes [1].")
    if fail in ("call", "enter", 0):
        assert deltas(seen) == []


def test_ac14_ask_raises_llm_error_too():
    with pytest.raises(LLMError):
        make(Claude(route=RuntimeError("boom"))).ask(Q)


def test_ac14_no_client_and_no_key_raises_llm_not_configured(monkeypatch):
    fake = patch_anthropic(monkeypatch, Claude())
    with pytest.raises(LLMNotConfigured):
        orch_mod().Orchestrator([FakeAgent("advisor")])
    assert fake.built == []


def test_contract_with_key_and_no_client_builds_one_from_the_patch_point(monkeypatch):
    claude = Claude(route=resp(text("CHAT: hi")))
    fake = patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    orch_mod().Orchestrator([FakeAgent("advisor")]).ask("hi")
    assert len(fake.built) == 1 and claude.kinds() == ["route"]


# ------------------------------------------------------------------ AC-22

@pytest.mark.parametrize("stop_at,kinds", [
    ("lookup", ["route"]),
    ("course", ["route", "gather"]),
    ("write", ["route", "gather", "gather"]),
    (None, ["route", "gather", "gather", "write"]),  # at the first delta
])
def test_ac22_closing_the_iterator_early_makes_no_further_api_calls(stop_at, kinds):
    spy = SpyToolbox(toolbox())
    stream = FakeStream(["Yes [1].", " two", " three"])
    claude = scripted(stream)
    it = make(claude, tb=spy).stream(Q)
    for e in it:
        if (e["type"] == "delta" and stop_at is None) or e.get("stage") == stop_at is not None:
            break
    else:
        pytest.fail("never reached the stopping point")
    it.close()
    assert claude.kinds() == kinds
    if stop_at in ("lookup", "course"):
        assert spy.runs == []
    if stop_at is None:
        assert stream.pulled == 1 and stream.exited


# ------------------------------------------------------------------ AC-3

def models(monkeypatch, env=(), orch_model=None, adv_model=None):
    for k in ("ADVISOR_ORCHESTRATOR_MODEL", "ADVISOR_AGENT_MODEL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env:
        monkeypatch.setenv(k, v)
    claude = scripted(["Yes [1]."])
    agent = adv_mod().AdvisorAgent(toolbox(), client=claude, model=adv_model)
    orch = orch_mod().Orchestrator([agent], client=claude, model=orch_model)
    orch.ask(Q)
    used = {k: {kw["model"] for kind, kw in claude.log if kind == k}
            for k in ("route", "gather", "write")}
    return orch.model, agent.model, used


ENV = [("ADVISOR_ORCHESTRATOR_MODEL", "env-orch"), ("ADVISOR_AGENT_MODEL", "env-adv")]


# Both agents default to the same model, so every case below gives them different models:
# otherwise the route/gather/write check couldn't tell whose model a call used.
SONNET = "claude-sonnet-5-6"


@pytest.mark.parametrize("env,args,expected", [
    ([], (None, "arg-adv"), (SONNET, "arg-adv")),
    ([], ("arg-orch", None), ("arg-orch", SONNET)),
    (ENV, (None, None), ("env-orch", "env-adv")),
    (ENV, ("arg-orch", "arg-adv"), ("arg-orch", "arg-adv")),
    ([], ("arg-orch", "arg-adv"), ("arg-orch", "arg-adv")),
    (ENV[:1], (None, None), ("env-orch", SONNET)),
    (ENV[1:], (None, None), (SONNET, "env-adv")),
], ids=["orch_default", "agent_default", "env", "arg_over_env", "arg", "only_orch_env",
        "only_agent_env"])
def test_ac3_each_call_uses_its_agents_model(monkeypatch, env, args, expected):
    om, am, used = models(monkeypatch, env, *args)
    assert (om, am) == expected
    assert used == {"route": {expected[0]}, "gather": {expected[1]}, "write": {expected[0]}}
