"""Agent.ask loop, numbering, final-reply rules (spec: specs/advisor-agent.md, AC-1 to AC-7,
AC-17, AC-18, AC-21 to AC-26)."""
import dataclasses
import json

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT, Agent, AgentAnswer, Source, ToolCall
from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.knowledge.errors import LLMError
from advisor.knowledge.llm import DEFAULT_MODEL
from advisor.tools import Toolbox

from agent_helpers import (FakeRetriever, ScriptedClient, SpyToolbox, ask, jd, make_agent,
                           real_toolbox, redacted_thinking, resp, text, thinking, tool_use,
                           two_chunks)

Q = "What is CSE 332?"


def get_course_script(final="CSE 332 requires CSE 311 [1]."):
    return [resp(tool_use("t1", "get_course", {"course_id": "cse332"})), resp(text(final))]


def assert_refusal(a, reason):
    assert a.status == "refused"
    assert a.refusal_reason == reason
    assert a.answer == REFUSAL_MESSAGE
    assert a.citations == []


# ------------------------------------------------------------------ contract: data types

def test_types_are_frozen_dataclasses_with_contract_fields():
    for cls, fields in [
        (Source, ["n", "kind", "id", "title", "source", "text"]),
        (ToolCall, ["name", "input", "ok", "content"]),
        (AgentAnswer, ["question", "answer", "status", "refusal_reason", "citations", "sources",
                       "tool_calls", "raw"]),
    ]:
        assert dataclasses.is_dataclass(cls)
        assert [f.name for f in dataclasses.fields(cls)] == fields
    s = Source(n=1, kind="chunk", id="a", title="t", source=None, text="x")
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.n = 2
    with pytest.raises(dataclasses.FrozenInstanceError):
        ToolCall(name="get_course", input={}, ok=True, content={}).ok = False


def test_ask_returns_agent_answer_with_stripped_question_and_list_fields():
    a, _ = ask([resp(text("REFUSE personal"))], question="  What is my GPA?  ")
    assert isinstance(a, AgentAnswer)
    assert a.question == "What is my GPA?"
    assert isinstance(a.citations, list) and isinstance(a.sources, list)
    assert isinstance(a.tool_calls, list)


# ------------------------------------------------------------------ AC-1

def test_ac1_refuse_without_tools_makes_one_exact_api_call():
    tb = real_toolbox()
    client = ScriptedClient([resp(text("REFUSE personal"))])
    agent = Agent(tb, client=client)
    a = agent.ask("What is my GPA?")
    assert a.status == "refused"
    assert a.refusal_reason == "llm"
    assert a.answer == REFUSAL_MESSAGE
    assert a.tool_calls == []
    assert a.citations == []
    assert a.raw == "REFUSE personal"
    assert len(client.calls) == 1
    kw = client.calls[0]
    assert set(kw) == {"model", "max_tokens", "system", "tools", "messages"}
    assert "temperature" not in kw
    assert kw["model"] == DEFAULT_MODEL
    assert kw["max_tokens"] == 2048
    assert kw["system"] == AGENT_SYSTEM_PROMPT
    assert kw["tools"] == tb.schemas()
    assert kw["messages"] == [{"role": "user", "content": "What is my GPA?"}]


def test_ac1_custom_max_tokens_is_sent():
    a, client = ask([resp(text("REFUSE x"))], max_tokens=77)
    assert client.calls[0]["max_tokens"] == 77


# ------------------------------------------------------------------ AC-2

def test_ac2_one_tool_round_result_and_second_call_messages_exact():
    tb = real_toolbox()
    a, client = ask(get_course_script(), question=Q, toolbox=tb)
    assert a.status == "answered"
    assert a.refusal_reason is None
    assert a.answer == "CSE 332 requires CSE 311 [1]."
    assert a.raw == "CSE 332 requires CSE 311 [1]."
    content = tb.run("get_course", {"course_id": "cse332"}).content
    assert content["id"] == "CSE 332"
    assert len(a.tool_calls) == 1
    tc = a.tool_calls[0]
    assert (tc.name, tc.input, tc.ok, tc.content) == (
        "get_course", {"course_id": "cse332"}, True, content)
    header = f"[1] Course catalog: CSE 332 ({content['source'] or 'advisor tool'})\n"
    expected_text = header + jd(content)
    assert a.sources == a.citations
    assert len(a.citations) == 1
    s = a.citations[0]
    assert s == Source(n=1, kind="tool", id="get_course:CSE 332",
                       title="Course catalog: CSE 332", source=content["source"],
                       text=expected_text)

    assert len(client.calls) == 2
    msgs = client.calls[1]["messages"]
    assert len(msgs) == 3
    assert msgs[0] == {"role": "user", "content": Q}
    assert msgs[1] == {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t1", "name": "get_course", "input": {"course_id": "cse332"}}]}
    assert msgs[2]["role"] == "user"
    assert len(msgs[2]["content"]) == 1
    tr = msgs[2]["content"][0]
    assert set(tr) == {"type", "tool_use_id", "content", "is_error"}
    assert tr["type"] == "tool_result"
    assert tr["tool_use_id"] == "t1"
    assert tr["is_error"] is False
    assert tr["content"].startswith("[1] Course catalog: CSE 332 (")
    assert tr["content"].split("\n", 1)[1] == jd(content)
    assert tr["content"] == expected_text
    # other API-call arguments stay identical on the second call
    kw = client.calls[1]
    assert set(kw) == {"model", "max_tokens", "system", "tools", "messages"}
    assert kw["system"] == AGENT_SYSTEM_PROMPT and kw["tools"] == tb.schemas()


def test_ac2_tool_content_json_keeps_non_ascii(tmp_path):
    desc = tmp_path / "d.json"
    desc.write_text(json.dumps({"CSE 332": {"description": "Caf\u00e9 \u2013 donn\u00e9es",
                                            "source": "https://example.edu/332"}},
                               ensure_ascii=False), encoding="utf-8")
    tb = Toolbox(descriptions_path=desc)
    a, client = ask(get_course_script(), toolbox=tb)
    tr = client.calls[1]["messages"][2]["content"][0]
    assert "Caf\u00e9 \u2013 donn\u00e9es" in tr["content"]
    assert "\\u00e9" not in tr["content"]
    assert tr["content"].startswith("[1] Course catalog: CSE 332 (https://example.edu/332)\n")
    assert a.citations[0].source == "https://example.edu/332"


def test_ac2_course_without_description_uses_advisor_tool_header_and_none_source(tmp_path):
    desc = tmp_path / "d.json"
    desc.write_text("{}", encoding="utf-8")
    tb = Toolbox(descriptions_path=desc)
    a, client = ask(get_course_script(), toolbox=tb)
    s = a.citations[0]
    assert s.source is None
    assert s.text.startswith("[1] Course catalog: CSE 332 (advisor tool)\n")
    tr = client.calls[1]["messages"][2]["content"][0]
    assert tr["content"] == s.text


def test_ac2_tool_inputs_are_passed_to_toolbox_exactly():
    spy = SpyToolbox(real_toolbox())
    ask(get_course_script(), toolbox=spy)
    assert spy.runs == [("get_course", {"course_id": "cse332"})]


# ------------------------------------------------------------------ source numbering per tool

def test_get_unlocks_source_fields_and_canonical_id():
    tb = real_toolbox()
    a, client = ask([resp(tool_use("u1", "get_unlocks", {"course_id": "cse311"})),
                     resp(text("It unlocks things [1]."))], toolbox=tb)
    content = tb.run("get_unlocks", {"course_id": "cse311"}).content
    assert content["id"] == "CSE 311"
    (s,) = a.sources
    assert s == Source(n=1, kind="tool", id="get_unlocks:CSE 311",
                       title="Course catalog: courses unlocked by CSE 311", source=None,
                       text="[1] Course catalog: courses unlocked by CSE 311 (advisor tool)\n"
                            + jd(content))
    assert client.calls[1]["messages"][2]["content"][0]["content"] == s.text


def test_make_plan_source_fields_use_raw_input_quarters():
    tb = real_toolbox()
    inp = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
           "total_credits_earned": None}
    a, client = ask([resp(tool_use("p1", "make_plan", inp)),
                     resp(text("Here is the plan [1]."))], toolbox=tb)
    content = tb.run("make_plan", inp).content
    assert content["feasible"] is True
    (s,) = a.sources
    assert s == Source(n=1, kind="tool", id="make_plan:AU2026-SP2030",
                       title="Degree planner: AU2026 to SP2030", source=None,
                       text="[1] Degree planner: AU2026 to SP2030 (advisor tool)\n" + jd(content))
    assert a.tool_calls[0].input == inp


def test_infeasible_make_plan_is_still_a_numbered_tool_source():
    inp = {"start": "AU2026", "graduate_by": "SP2027", "total_credits_earned": None}
    a, _ = ask([resp(tool_use("p1", "make_plan", inp)), resp(text("Not feasible [1]."))])
    assert a.tool_calls[0].ok is True
    assert a.tool_calls[0].content["feasible"] is False
    assert a.status == "answered"
    assert a.citations[0].id == "make_plan:AU2026-SP2027"


# ------------------------------------------------------------------ AC-3

def test_ac3_numbering_continues_across_rounds_and_citation_order():
    chunks = two_chunks()
    retr = FakeRetriever(chunks)
    tb = Toolbox(retriever=retr)
    a, client = ask([
        resp(tool_use("s1", "search_knowledge", {"query": "  admissions  "})),
        resp(tool_use("u1", "get_unlocks", {"course_id": "CSE 311"})),
        resp(text("Unlocks [3]. Admissions [1].")),
    ], toolbox=tb)
    assert retr.calls == ["admissions"]
    assert a.status == "answered"
    assert [s.n for s in a.sources] == [1, 2, 3]
    assert [s.kind for s in a.sources] == ["chunk", "chunk", "tool"]
    c1, c2 = chunks[0].chunk, chunks[1].chunk
    assert a.sources[0] == Source(n=1, kind="chunk", id="adm-1", title="Admissions",
                                  source="https://example.edu/adm",
                                  text=f"[1] {c1.title} ({c1.source})\n{c1.text}")
    assert a.sources[1] == Source(n=2, kind="chunk", id="req-2", title="Requirements",
                                  source="https://example.edu/req",
                                  text=f"[2] {c2.title} ({c2.source})\n{c2.text}")
    assert a.sources[2].n == 3 and a.sources[2].kind == "tool"
    assert a.sources[2].id == "get_unlocks:CSE 311"
    assert [s.n for s in a.citations] == [3, 1]
    assert a.citations == [a.sources[2], a.sources[0]]
    # round 1 tool_result content: chunk blocks joined by a blank line
    tr1 = client.calls[1]["messages"][2]["content"][0]
    assert tr1["content"] == a.sources[0].text + "\n\n" + a.sources[1].text
    assert tr1["is_error"] is False
    # round 2 content carries the next number
    tr2 = client.calls[2]["messages"][4]["content"][0]
    assert tr2["content"].startswith("[3] Course catalog: courses unlocked by CSE 311 (")
    assert len(client.calls[2]["messages"]) == 5
    assert [t.name for t in a.tool_calls] == ["search_knowledge", "get_unlocks"]
    assert a.tool_calls[0].content == {"results": [
        {"id": "adm-1", "title": "Admissions", "source": "https://example.edu/adm",
         "text": c1.text},
        {"id": "req-2", "title": "Requirements", "source": "https://example.edu/req",
         "text": c2.text}]}


def test_ac3_second_assistant_message_echoes_only_that_responses_blocks():
    tb = Toolbox(retriever=FakeRetriever(two_chunks()))
    a, client = ask([
        resp(tool_use("s1", "search_knowledge", {"query": "x"})),
        resp(tool_use("u1", "get_unlocks", {"course_id": "CSE 311"})),
        resp(text("ok [1]")),
    ], toolbox=tb)
    msgs = client.calls[2]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant", "user"]
    assert msgs[1]["content"] == [{"type": "tool_use", "id": "s1", "name": "search_knowledge",
                                   "input": {"query": "x"}}]
    assert msgs[3]["content"] == [{"type": "tool_use", "id": "u1", "name": "get_unlocks",
                                   "input": {"course_id": "CSE 311"}}]
    assert msgs[4]["content"][0]["tool_use_id"] == "u1"


def chunk_block(n, retrieved):
    c = retrieved.chunk
    return f"[{n}] {c.title} ({c.source})\n{c.text}"


def chunk_source(n, retrieved):
    c = retrieved.chunk
    return Source(n=n, kind="chunk", id=c.id, title=c.title, source=c.source,
                  text=chunk_block(n, retrieved))


def course_source(n, tb):
    content = tb.run("get_course", {"course_id": "CSE 332"}).content
    return Source(n=n, kind="tool", id="get_course:CSE 332", title="Course catalog: CSE 332",
                  source=content["source"],
                  text=f"[{n}] Course catalog: CSE 332 ({content['source'] or 'advisor tool'})\n"
                       + jd(content))


def test_ac3_searches_after_another_source_keep_numbering_and_repeat_chunks_get_new_numbers():
    chunks = two_chunks()
    retr = FakeRetriever(chunks)
    tb = Toolbox(retriever=retr)
    a, client = ask([
        resp(tool_use("g1", "get_course", {"course_id": "CSE 332"})),
        resp(tool_use("s1", "search_knowledge", {"query": "admissions"})),
        resp(tool_use("s2", "search_knowledge", {"query": "admissions"})),
        resp(text("Again [5]. First time [2].")),
    ], toolbox=tb)
    assert retr.calls == ["admissions", "admissions"]
    first, second = chunks
    expected = [course_source(1, tb),
                chunk_source(2, first), chunk_source(3, second),
                chunk_source(4, first), chunk_source(5, second)]
    assert a.sources == expected

    results = [client.calls[i]["messages"][-1]["content"] for i in (1, 2, 3)]
    assert [[r["tool_use_id"] for r in rs] for rs in results] == [["g1"], ["s1"], ["s2"]]
    assert [rs[0]["is_error"] for rs in results] == [False, False, False]
    assert results[0][0]["content"] == expected[0].text
    assert results[1][0]["content"] == chunk_block(2, first) + "\n\n" + chunk_block(3, second)
    assert results[2][0]["content"] == chunk_block(4, first) + "\n\n" + chunk_block(5, second)

    assert a.status == "answered"
    assert a.answer == "Again [5]. First time [2]."
    assert a.citations == [expected[4], expected[1]]


@pytest.mark.parametrize("search_first", [True, False], ids=["search_first", "search_second"])
def test_ac3_ac4_search_and_another_tool_in_one_response_share_the_numbering(search_first):
    chunks = two_chunks()
    tb = Toolbox(retriever=FakeRetriever(chunks))
    search = tool_use("s", "search_knowledge", {"query": "admissions"})
    course = tool_use("g", "get_course", {"course_id": "CSE 332"})
    blocks = [search, course] if search_first else [course, search]
    a, client = ask([resp(*blocks), resp(text("Both [3] [1] [2]."))], toolbox=tb)

    first, second = chunks
    if search_first:
        expected = [chunk_source(1, first), chunk_source(2, second), course_source(3, tb)]
        contents = [chunk_block(1, first) + "\n\n" + chunk_block(2, second), expected[2].text]
    else:
        expected = [course_source(1, tb), chunk_source(2, first), chunk_source(3, second)]
        contents = [expected[0].text, chunk_block(2, first) + "\n\n" + chunk_block(3, second)]
    assert a.sources == expected
    results = client.calls[1]["messages"][2]["content"]
    assert [r["tool_use_id"] for r in results] == [b.id for b in blocks]
    assert [r["is_error"] for r in results] == [False, False]
    assert [r["content"] for r in results] == contents
    assert a.status == "answered"
    assert a.citations == [expected[2], expected[0], expected[1]]


# ------------------------------------------------------------------ AC-4

def test_ac4_several_tool_use_blocks_run_in_order_and_return_in_one_user_message():
    spy = SpyToolbox(real_toolbox())
    r1 = resp(tool_use("a", "get_course", {"course_id": "CSE 332"}),
              text("Checking both."),
              tool_use("b", "get_course", {"course_id": "CSE 999"}),
              tool_use("c", "get_unlocks", {"course_id": "CSE 311"}))
    a, client = ask([r1, resp(text("Done [2] [1]."))], toolbox=spy)
    assert [r[0] for r in spy.runs] == ["get_course", "get_course", "get_unlocks"]
    assert [t.name for t in a.tool_calls] == ["get_course", "get_course", "get_unlocks"]
    assert [t.ok for t in a.tool_calls] == [True, False, True]
    msgs = client.calls[1]["messages"]
    assert len(msgs) == 3  # one assistant message, one user message
    assert msgs[1] == {"role": "assistant", "content": [
        {"type": "tool_use", "id": "a", "name": "get_course", "input": {"course_id": "CSE 332"}},
        {"type": "text", "text": "Checking both."},
        {"type": "tool_use", "id": "b", "name": "get_course", "input": {"course_id": "CSE 999"}},
        {"type": "tool_use", "id": "c", "name": "get_unlocks", "input": {"course_id": "CSE 311"}},
    ]}
    results = msgs[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["a", "b", "c"]
    assert [r["is_error"] for r in results] == [False, True, False]
    assert all(r["type"] == "tool_result" for r in results)
    assert results[0]["content"].startswith("[1] Course catalog: CSE 332 (")
    assert json.loads(results[1]["content"])["error"] == "unknown_course"
    assert results[2]["content"].startswith("[2] Course catalog: courses unlocked by CSE 311 (")
    # numbering in execution order skips the failed call
    assert [s.n for s in a.sources] == [1, 2]
    assert [s.n for s in a.citations] == [2, 1]


def test_ac4_text_block_before_tool_use_is_echoed_first():
    r1 = resp(text("Let me look."), tool_use("a", "get_course", {"course_id": "CSE 332"}))
    a, client = ask([r1, resp(text("Yes [1]"))])
    assert client.calls[1]["messages"][1]["content"] == [
        {"type": "text", "text": "Let me look."},
        {"type": "tool_use", "id": "a", "name": "get_course", "input": {"course_id": "CSE 332"}}]


# ------------------------------------------------------------------ AC-5

def test_ac5_tool_error_goes_back_to_claude_and_loop_continues():
    tb = real_toolbox()
    a, client = ask([
        resp(tool_use("e1", "get_course", {"course_id": "CSE 999"})),
        resp(tool_use("e2", "get_course", {"course_id": "CSE 332"})),
        resp(text("CSE 332 is real [1].")),
    ], toolbox=tb)
    err = tb.run("get_course", {"course_id": "CSE 999"}).content
    assert err["error"] == "unknown_course"
    tr = client.calls[1]["messages"][2]["content"][0]
    assert tr["tool_use_id"] == "e1"
    assert tr["is_error"] is True
    assert tr["content"] == json.dumps(err)
    assert json.loads(tr["content"])["error"] == "unknown_course"
    assert a.tool_calls[0].ok is False
    assert a.tool_calls[0].content == err
    assert a.tool_calls[0].input == {"course_id": "CSE 999"}
    # no source number was consumed by the error
    assert [s.n for s in a.sources] == [1]
    assert a.sources[0].id == "get_course:CSE 332"
    assert a.status == "answered"
    assert len(client.calls) == 3


def test_ac5_error_only_conversation_has_no_sources_and_final_cite_is_uncited():
    a, _ = ask([resp(tool_use("e1", "get_course", {"course_id": "CSE 999"})),
                resp(text("No such course [1]."))])
    assert a.sources == []
    assert_refusal(a, "uncited")
    assert len(a.tool_calls) == 1


def test_ac5_invalid_input_and_unknown_tool_are_error_results_not_exceptions():
    a, client = ask([
        resp(tool_use("e1", "get_course", {"bad": 1}),
             tool_use("e2", "get_grades", {})),
        resp(text("REFUSE no")),
    ])
    results = client.calls[1]["messages"][2]["content"]
    assert [r["is_error"] for r in results] == [True, True]
    assert json.loads(results[0]["content"])["error"] == "invalid_input"
    assert json.loads(results[1]["content"])["error"] == "unknown_tool"
    assert [t.ok for t in a.tool_calls] == [False, False]
    assert a.sources == []


def test_ac5_search_knowledge_error_is_a_tool_error():
    from advisor.knowledge.errors import StoreError
    tb = Toolbox(retriever=FakeRetriever(exc=StoreError("down")))
    a, client = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})),
                     resp(text("ASK: Which quarter?"))], toolbox=tb)
    tr = client.calls[1]["messages"][2]["content"][0]
    assert tr["is_error"] is True
    assert json.loads(tr["content"])["error"] == "knowledge_base_unavailable"
    assert a.tool_calls[0].ok is False
    assert a.status == "clarify"


# ------------------------------------------------------------------ AC-6

def test_ac6_clarify():
    raw = "ASK: Which quarter do you start and plan to graduate?"
    a, client = ask([resp(text(raw))], question="Make me a plan")
    assert a.status == "clarify"
    assert a.answer == "Which quarter do you start and plan to graduate?"
    assert a.refusal_reason is None
    assert a.citations == []
    assert a.raw == raw
    assert a.tool_calls == []
    assert len(client.calls) == 1


@pytest.mark.parametrize("reply,expected", [
    ("ASK Which quarter?", "Which quarter?"),
    ("ASK:Which quarter?", "Which quarter?"),
    ("ASK:   Which quarter?", "Which quarter?"),
    ("ASK : Which quarter?", "Which quarter?"),
    ("  \n ASK: Which quarter?  \n", "Which quarter?"),
])
def test_ac6_clarify_prefix_stripping(reply, expected):
    a, _ = ask([resp(text(reply))])
    assert a.status == "clarify"
    assert a.answer == expected
    assert a.refusal_reason is None


def test_ac6_clarify_needs_no_citations_and_keeps_inline_numbers_in_answer():
    a, _ = ask([resp(text("ASK: Do you mean CSE 311 [1] or 312?"))])
    assert a.status == "clarify"
    assert a.citations == []
    assert a.answer == "Do you mean CSE 311 [1] or 312?"


def test_ac6_clarify_after_tool_calls_keeps_sources_and_tool_calls():
    a, _ = ask(get_course_script("ASK: Which quarter?"))
    assert a.status == "clarify"
    assert a.citations == []
    assert len(a.sources) == 1 and len(a.tool_calls) == 1


# ------------------------------------------------------------------ AC-7 / constructor

def test_ac7_default_model_is_default_model_constant():
    agent, client = make_agent([resp(text("REFUSE x"))])
    assert agent.model == DEFAULT_MODEL
    agent.ask(Q)
    assert client.calls[0]["model"] == DEFAULT_MODEL


def test_ac7_env_model_beats_default(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "env-model-x")
    agent, client = make_agent([resp(text("REFUSE x"))])
    assert agent.model == "env-model-x"
    agent.ask(Q)
    assert client.calls[0]["model"] == "env-model-x"


def test_ac7_argument_beats_env(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "env-model-x")
    agent, _ = make_agent([], model="arg-model-y")
    assert agent.model == "arg-model-y"


def test_ac7_chosen_model_is_sent_on_every_call(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "env-model-x")
    a, client = ask(get_course_script(), model="arg-model-y")
    assert len(client.calls) == 2
    assert [c["model"] for c in client.calls] == ["arg-model-y", "arg-model-y"]


def test_ac7_model_is_read_only_property():
    agent, _ = make_agent([], model="m")
    with pytest.raises(AttributeError):
        agent.model = "other"
    assert agent.model == "m"


def test_ac7_empty_env_model_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("ADVISOR_LLM_MODEL", "")
    agent, _ = make_agent([])
    assert agent.model == DEFAULT_MODEL


# ------------------------------------------------------------------ AC-17

def test_ac17_uncited_text_is_refused_uncited_with_raw():
    a, client = ask([resp(text("CSE 332 is great."))])
    assert_refusal(a, "uncited")
    assert a.raw == "CSE 332 is great."
    assert a.tool_calls == []


def test_ac17_out_of_range_citation_only_is_uncited():
    a, _ = ask([
        resp(tool_use("s1", "search_knowledge", {"query": "x"})),
        resp(text("It says so [7].")),
    ], toolbox=Toolbox(retriever=FakeRetriever(two_chunks())))
    assert len(a.sources) == 2
    assert_refusal(a, "uncited")
    assert a.raw == "It says so [7]."
    assert len(a.sources) == 2 and len(a.tool_calls) == 1  # still reported


@pytest.mark.parametrize("final,cited", [
    ("A [2].", [2]),        # exactly N
    ("A [1].", [1]),        # exactly 1
    ("A [1][2].", [1, 2]),
])
def test_ac17_boundaries_valid_numbers(final, cited):
    a, _ = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})), resp(text(final))],
               toolbox=Toolbox(retriever=FakeRetriever(two_chunks())))
    assert a.status == "answered"
    assert [s.n for s in a.citations] == cited


@pytest.mark.parametrize("final", ["A [0].", "A [3].", "A [10]."])
def test_ac17_boundaries_invalid_numbers(final):
    a, _ = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})), resp(text(final))],
               toolbox=Toolbox(retriever=FakeRetriever(two_chunks())))
    assert_refusal(a, "uncited")


def test_ac17_mixed_valid_and_invalid_citations_keep_only_valid():
    a, _ = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})),
                resp(text("A [7] and B [2] and C [0]."))],
               toolbox=Toolbox(retriever=FakeRetriever(two_chunks())))
    assert a.status == "answered"
    assert a.answer == "A [7] and B [2] and C [0]."
    assert [s.n for s in a.citations] == [2]


@pytest.mark.parametrize("blocks", [[], [text("")], [text("   \n ")]])
def test_ac17_empty_reply_is_uncited(blocks):
    a, _ = ask([resp(*blocks)])
    assert_refusal(a, "uncited")


def test_ac17_cited_text_without_any_sources_is_uncited():
    a, _ = ask([resp(text("Totally sure [1]."))])
    assert a.sources == []
    assert_refusal(a, "uncited")


def test_ac17_non_brackets_do_not_count_as_citations():
    a, _ = ask(get_course_script("See (1) or [x] or [ 1 ] or 1."))
    assert_refusal(a, "uncited")


# ------------------------------------------------------------------ AC-18

@pytest.mark.parametrize("reply", ["ASK:", "ASK", "ASK:   ", "ASK :", "  ASK:\n"])
def test_ac18_ask_with_nothing_after_is_uncited_refusal(reply):
    a, _ = ask([resp(text(reply))])
    assert_refusal(a, "uncited")
    assert a.raw == reply


# ------------------------------------------------------------------ AC-21

def always_tool_use(n_calls_hint=None):
    return [resp(tool_use("x", "get_course", {"course_id": "CSE 332"}))]


def test_ac21_step_limit_two_rounds_then_refusal():
    spy = SpyToolbox(real_toolbox())
    agent, client = make_agent(always_tool_use(), toolbox=spy, max_steps=2)
    client.repeat = True
    a = agent.ask(Q)
    assert len(client.calls) == 3
    assert len(spy.runs) == 2  # the third tool_use is not executed
    assert len(a.tool_calls) == 2
    assert_refusal(a, "step_limit")
    assert a.raw is None
    assert [s.n for s in a.sources] == [1, 2]
    assert a.citations == []
    # the third call carried both completed rounds (5 messages), nothing more
    assert len(client.calls[2]["messages"]) == 5


def test_ac21_step_limit_one_round():
    spy = SpyToolbox(real_toolbox())
    agent, client = make_agent(always_tool_use(), toolbox=spy, max_steps=1)
    client.repeat = True
    a = agent.ask(Q)
    assert len(client.calls) == 2
    assert len(spy.runs) == 1
    assert len(a.tool_calls) == 1
    assert_refusal(a, "step_limit")
    assert a.raw is None


def test_ac21_default_max_steps_is_five():
    spy = SpyToolbox(real_toolbox())
    agent, client = make_agent(always_tool_use(), toolbox=spy)
    client.repeat = True
    a = agent.ask(Q)
    assert len(client.calls) == 6
    assert len(spy.runs) == 5
    assert_refusal(a, "step_limit")


def test_ac21_exactly_max_steps_rounds_then_text_is_answered():
    """Boundary just inside: 2 tool rounds with max_steps=2, then a final text."""
    script = [resp(tool_use("a", "get_course", {"course_id": "CSE 332"})),
              resp(tool_use("b", "get_unlocks", {"course_id": "CSE 332"})),
              resp(text("Done [2] [1]."))]
    a, client = ask(script, max_steps=2)
    assert len(client.calls) == 3
    assert a.status == "answered"
    assert [s.n for s in a.citations] == [2, 1]


def test_ac21_one_more_round_than_max_steps_refuses():
    script = [resp(tool_use("a", "get_course", {"course_id": "CSE 332"})),
              resp(tool_use("b", "get_unlocks", {"course_id": "CSE 332"})),
              resp(text("Done [1]."))]
    a, client = ask(script, max_steps=1)
    assert len(client.calls) == 2
    assert_refusal(a, "step_limit")
    assert a.raw is None
    assert len(a.tool_calls) == 1


def test_ac21_step_limit_response_with_several_tool_uses_executes_none():
    spy = SpyToolbox(real_toolbox())
    script = [resp(tool_use("a", "get_course", {"course_id": "CSE 332"})),
              resp(tool_use("b", "get_course", {"course_id": "CSE 311"}),
                   tool_use("c", "get_course", {"course_id": "CSE 421"}))]
    a, client = ask(script, toolbox=spy, max_steps=1)
    assert len(spy.runs) == 1
    assert_refusal(a, "step_limit")


def test_ac21_step_limit_ignores_text_in_the_last_response():
    script = [resp(tool_use("a", "get_course", {"course_id": "CSE 332"})),
              resp(text("Answer [1]"), tool_use("b", "get_course", {"course_id": "CSE 311"}))]
    a, _ = ask(script, max_steps=1)
    assert_refusal(a, "step_limit")
    assert a.raw is None


# ------------------------------------------------------------------ AC-22

def test_ac22_zero_results_gives_no_results_and_consumes_no_number():
    tb = Toolbox(retriever=FakeRetriever([]))
    a, client = ask([
        resp(tool_use("s1", "search_knowledge", {"query": "nothing"})),
        resp(tool_use("g1", "get_course", {"course_id": "CSE 332"})),
        resp(text("Found [1].")),
    ], toolbox=tb)
    tr = client.calls[1]["messages"][2]["content"][0]
    assert tr["content"] == "No results."
    assert tr["is_error"] is False
    assert a.tool_calls[0].ok is True
    assert a.tool_calls[0].content == {"results": []}
    assert [s.n for s in a.sources] == [1]
    assert a.sources[0].kind == "tool"
    assert a.status == "answered"
    tr2 = client.calls[2]["messages"][4]["content"][0]
    assert tr2["content"].startswith("[1] Course catalog: CSE 332 (")


def test_ac22_only_empty_search_then_citation_is_uncited():
    a, _ = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})),
                resp(text("Something [1]."))], toolbox=Toolbox(retriever=FakeRetriever([])))
    assert a.sources == []
    assert_refusal(a, "uncited")


# ------------------------------------------------------------------ AC-23

def test_ac23_ten_digit_citation_is_ignored():
    a, _ = ask(get_course_script("A [1234567890] and B [1]."))
    assert a.status == "answered"
    assert [s.n for s in a.citations] == [1]


def test_ac23_only_ten_digit_citation_is_uncited():
    a, _ = ask(get_course_script("A [1234567890]."))
    assert_refusal(a, "uncited")


def test_ac23_nine_digit_citation_is_parsed_but_out_of_range():
    a, _ = ask(get_course_script("A [123456789]."))
    assert_refusal(a, "uncited")
    b, _ = ask(get_course_script("A [123456789] [1]."))
    assert [s.n for s in b.citations] == [1]


def test_ac23_ten_digits_with_leading_zeros_is_ignored_even_though_it_equals_1():
    a, _ = ask(get_course_script("A [0000000001]."))
    assert len(a.sources) == 1
    assert_refusal(a, "uncited")


def test_ac23_nine_digits_with_leading_zeros_is_a_valid_citation_of_source_1():
    a, _ = ask(get_course_script("A [000000001]."))
    assert a.status == "answered"
    assert a.answer == "A [000000001]."
    assert [s.n for s in a.citations] == [1]


def test_ac23_duplicate_citation_listed_once_in_first_appearance_order():
    a, _ = ask([resp(tool_use("s1", "search_knowledge", {"query": "x"})),
                resp(text("B [2] then A [1] again B [2] and A [1]."))],
               toolbox=Toolbox(retriever=FakeRetriever(two_chunks())))
    assert [s.n for s in a.citations] == [2, 1]
    assert len(a.citations) == 2


def test_ac23_answer_text_is_kept_verbatim_stripped():
    a, _ = ask(get_course_script("  CSE 332 [1] [1].  \n"))
    assert a.answer == "CSE 332 [1] [1]."
    assert a.raw == "  CSE 332 [1] [1].  \n"


# ------------------------------------------------------------------ AC-24 / AC-14 inputs

def test_ac24_exactly_1000_chars_is_accepted():
    q = "x" * 1000
    a, client = ask([resp(text("REFUSE no"))], question=q)
    assert len(client.calls) == 1
    assert client.calls[0]["messages"][0] == {"role": "user", "content": q}
    assert a.question == q


def test_ac24_surrounding_whitespace_is_stripped_before_the_first_call():
    a, client = ask([resp(text("REFUSE no"))], question="  \n What is CSE 332?\t ")
    assert client.calls[0]["messages"][0] == {"role": "user", "content": "What is CSE 332?"}


def test_ac24_1000_chars_plus_padding_is_accepted():
    q = "x" * 1000
    a, client = ask([resp(text("REFUSE no"))], question="   " + q + "\n")
    assert client.calls[0]["messages"][0]["content"] == q


@pytest.mark.parametrize("bad", ["", "   ", "\n\t ", "x" * 1001, "  " + "x" * 1001 + "  ",
                                 None, 5, 1.5, ["q"], b"question", {"q": 1}, True])
def test_ac14_invalid_question_raises_value_error_with_no_api_call(bad):
    agent, client = make_agent([resp(text("REFUSE no"))])
    with pytest.raises(ValueError):
        agent.ask(bad)
    assert client.calls == []


# ------------------------------------------------------------------ AC-25

def test_ac25_thinking_blocks_ignored_in_final_text():
    a, _ = ask([resp(tool_use("t1", "get_course", {"course_id": "cse332"})),
                resp(thinking("REFUSE hidden [9]"), redacted_thinking(),
                     text("CSE 332 needs CSE 311 [1]."))])
    assert a.status == "answered"
    assert a.answer == "CSE 332 needs CSE 311 [1]."
    assert a.raw == "CSE 332 needs CSE 311 [1]."


def test_ac25_thinking_only_final_response_is_uncited():
    a, _ = ask([resp(thinking("Answer [1]"))])
    assert_refusal(a, "uncited")
    assert a.raw in ("", None) or a.raw.strip() == ""


def test_ac25_thinking_blocks_not_echoed_in_assistant_message():
    r1 = resp(thinking("secret thoughts"), text("Looking."),
              redacted_thinking(),
              tool_use("t1", "get_course", {"course_id": "CSE 332"}))
    a, client = ask([r1, resp(text("Yes [1]."))])
    assert client.calls[1]["messages"][1]["content"] == [
        {"type": "text", "text": "Looking."},
        {"type": "tool_use", "id": "t1", "name": "get_course", "input": {"course_id": "CSE 332"}}]
    assert a.status == "answered"


def test_ac25_thinking_plus_tool_use_with_no_text_is_still_a_tool_round():
    r1 = resp(thinking("hm"), tool_use("t1", "get_course", {"course_id": "CSE 332"}))
    a, client = ask([r1, resp(text("Yes [1]."))])
    assert client.calls[1]["messages"][1]["content"] == [
        {"type": "tool_use", "id": "t1", "name": "get_course", "input": {"course_id": "CSE 332"}}]


# ------------------------------------------------------------------ AC-26 and reply prefix rules

def test_ac26_lowercase_refuse_without_citation_is_uncited_not_llm():
    a, _ = ask([resp(text("refuse: I cannot help"))])
    assert_refusal(a, "uncited")


def test_ac26_lowercase_refuse_with_citation_is_an_answer():
    a, _ = ask(get_course_script("refuse to guess, but see [1]."))
    assert a.status == "answered"
    assert a.answer == "refuse to guess, but see [1]."


def test_ac26_lowercase_ask_is_not_a_clarify():
    a, _ = ask([resp(text("ask: which quarter?"))])
    assert_refusal(a, "uncited")


@pytest.mark.parametrize("reply", ["  REFUSE personal", "\n\tREFUSE: no", "REFUSE", "REFUSE [1]"])
def test_ac26_refuse_with_leading_whitespace_is_llm_refusal(reply):
    a, _ = ask(get_course_script_with(reply))
    assert_refusal(a, "llm")
    assert a.raw == reply


def get_course_script_with(final):
    return [resp(tool_use("t1", "get_course", {"course_id": "cse332"})), resp(text(final))]


def test_ac26_refuse_after_tool_calls_keeps_sources_and_tool_calls():
    a, _ = ask(get_course_script_with("REFUSE personal records"))
    assert_refusal(a, "llm")
    assert len(a.sources) == 1 and len(a.tool_calls) == 1


def test_refuse_wins_over_ask_and_citations():
    a, _ = ask(get_course_script_with("REFUSE ASK: what [1]"))
    assert_refusal(a, "llm")


def test_refuse_must_be_at_the_start():
    a, _ = ask(get_course_script_with("Sorry. REFUSE [1]"))
    assert a.status == "answered"  # the citation rule applies


# ------------------------------------------------------------------ AC-27 whole-word prefixes

def one_source(final):
    """One get_course round (source [1]) followed by the final text."""
    a, _ = ask(get_course_script_with(final))
    assert len(a.sources) == 1
    return a


@pytest.mark.parametrize("reply", ["ASK Which quarter?", "ASK: Which quarter?"])
def test_ac27_ask_as_a_whole_word_is_clarify(reply):
    for a in (ask([resp(text(reply))])[0], one_source(reply)):
        assert a.status == "clarify"
        assert a.answer == "Which quarter?"
        assert a.refusal_reason is None
        assert a.citations == []
        assert a.raw == reply


@pytest.mark.parametrize("reply", ["REFUSE", "REFUSE: x", "REFUSE x"])
def test_ac27_refuse_as_a_whole_word_is_llm_refusal(reply):
    for a in (ask([resp(text(reply))])[0], one_source(reply)):
        assert_refusal(a, "llm")
        assert a.raw == reply


@pytest.mark.parametrize("reply", ["REFUSE.", "REFUSE-x", "REFUSE,[1]", "REFUSE\nx"])
def test_ac27_refuse_followed_by_a_non_word_character_is_llm_refusal(reply):
    assert_refusal(one_source(reply), "llm")


def test_ac27_ask_followed_by_a_newline_is_clarify():
    a = one_source("ASK\nWhich quarter?")
    assert a.status == "clarify"
    assert a.answer == "Which quarter?"


LONGER_WORDS = [
    "ASKING your adviser helps [1].",
    "REFUSED petitions can be resubmitted [1].",
    # digit, underscore and non-ASCII letter directly after the prefix
    "ASK2 is a section code [1].",
    "ASK_ME is a label [1].",
    "ASK\u00e9 is a word [1].",
    "REFUSE2 is a code [1].",
    "REFUSE_X is a label [1].",
    "REFUSE\u00e9 is a word [1].",
]


@pytest.mark.parametrize("reply", LONGER_WORDS)
def test_ac27_longer_word_with_valid_citation_is_answered_with_full_text(reply):
    a = one_source(reply)
    assert a.status == "answered"
    assert a.refusal_reason is None
    assert a.answer == reply
    assert a.raw == reply
    assert [s.n for s in a.citations] == [1]


@pytest.mark.parametrize("reply", LONGER_WORDS)
def test_ac27_longer_word_without_valid_citation_is_uncited(reply):
    for variant in (reply.replace(" [1]", ""), reply.replace("[1]", "[7]")):
        assert_refusal(one_source(variant), "uncited")
    a, _ = ask([resp(text(reply))])  # no sources, so [1] is not valid
    assert_refusal(a, "uncited")


@pytest.mark.parametrize("reply", ["ASKING", "REFUSED", "ASK2", "ASK_", "REFUSE_X", "REFUSE9"])
def test_ac27_bare_longer_word_is_uncited(reply):
    a, _ = ask([resp(text(reply))])
    assert_refusal(a, "uncited")


# ------------------------------------------------------------------ AC-28 text joining

def test_ac28_text_blocks_are_joined_with_nothing_in_between():
    a, _ = ask([resp(tool_use("t1", "get_course", {"course_id": "CSE 332"})),
                resp(text("CSE 332 requires "), text("CSE 311 [1]."))])
    assert a.status == "answered"
    assert a.answer == "CSE 332 requires CSE 311 [1]."
    assert a.raw == "CSE 332 requires CSE 311 [1]."
    assert [s.n for s in a.citations] == [1]


def test_ac28_join_adds_no_separator_even_mid_word_or_mid_citation():
    a, _ = ask([resp(tool_use("t1", "get_course", {"course_id": "CSE 332"})),
                resp(text("Data Struc"), thinking("x"), text("tures ["), text("1]."))])
    assert a.answer == "Data Structures [1]."
    assert a.raw == "Data Structures [1]."


@pytest.mark.parametrize("blocks,status,answer", [
    (("REF", "USE personal"), "refused", None),
    (("AS", "K: Which quarter?"), "clarify", "Which quarter?"),
    (("ASK", "ING helps [1]."), "answered", "ASKING helps [1]."),
])
def test_ac28_prefix_rules_apply_to_the_joined_text(blocks, status, answer):
    a, _ = ask([resp(tool_use("t1", "get_course", {"course_id": "CSE 332"})),
                resp(*[text(b) for b in blocks])])
    assert a.status == status
    assert a.raw == "".join(blocks)
    if answer is None:
        assert_refusal(a, "llm")
    else:
        assert a.answer == answer


@pytest.mark.parametrize("final,status,reason,answer", [
    ("CSE 332 requires CSE 311 [1].", "answered", None, "CSE 332 requires CSE 311 [1]."),
    ("ASK: Which quarter?", "clarify", None, "Which quarter?"),
    ("REFUSE personal", "refused", "llm", REFUSAL_MESSAGE),
    ("CSE 332 is great.", "refused", "uncited", REFUSAL_MESSAGE),
], ids=["answered", "clarify", "llm_refusal", "uncited"])
def test_text_from_a_tool_round_is_not_part_of_the_final_reply(final, status, reason, answer):
    a, _ = ask([resp(text("Let me look [1]."),
                     tool_use("t1", "get_course", {"course_id": "CSE 332"})),
                resp(text(final))])
    assert a.raw == final
    assert a.status == status
    assert a.refusal_reason == reason
    assert a.answer == answer


# ------------------------------------------------------------------ AC-16

def test_ac16_create_error_raises_llm_error_with_cause():
    boom = RuntimeError("boom")
    agent, client = make_agent(client=ScriptedClient(exc=boom))
    with pytest.raises(LLMError) as ei:
        agent.ask(Q)
    assert ei.value.__cause__ is boom


def test_ac16_error_on_a_later_call_also_raises_llm_error():
    boom = ValueError("late")
    client = ScriptedClient([resp(tool_use("t1", "get_course", {"course_id": "CSE 332"}))],
                            exc=boom, exc_on=1)
    agent, _ = make_agent(client=client)
    with pytest.raises(LLMError) as ei:
        agent.ask(Q)
    assert ei.value.__cause__ is boom
    assert len(client.calls) == 2


def test_ac16_llm_error_for_arbitrary_exception_types():
    for exc in (KeyError("k"), TimeoutError("t"), Exception("e")):
        agent, _ = make_agent(client=ScriptedClient(exc=exc))
        with pytest.raises(LLMError) as ei:
            agent.ask(Q)
        assert ei.value.__cause__ is exc


# ------------------------------------------------------------------ misc invariants

def test_inputs_are_not_mutated_by_the_agent():
    tb = real_toolbox()
    schemas_before = tb.schemas()
    a, client = ask(get_course_script(), toolbox=tb)
    assert tb.schemas() == schemas_before


def test_two_questions_on_one_agent_are_independent():
    agent, client = make_agent([resp(tool_use("t1", "get_course", {"course_id": "CSE 332"})),
                                resp(text("A [1].")),
                                resp(tool_use("t2", "get_course", {"course_id": "CSE 311"})),
                                resp(text("B [1]."))])
    a1 = agent.ask("first?")
    a2 = agent.ask("second?")
    assert a1.citations[0].id == "get_course:CSE 332"
    assert a2.citations[0].id == "get_course:CSE 311"  # numbering restarts at 1
    assert a2.citations[0].n == 1
    assert client.calls[2]["messages"] == [{"role": "user", "content": "second?"}]
    assert len(a2.tool_calls) == 1
