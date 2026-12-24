"""Section 3: prompts per major, OTHERMAJOR, and the boundary between the two real majors
(AC-3, 4, 5, 14)."""
import inspect
import json
import threading

import pytest

from advisor.agent import AGENT_SYSTEM_PROMPT, OFF_TOPIC_MESSAGE
from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.planner import load_catalog
from advisor.tools import Toolbox

from agent_helpers import FakeRetriever, resp, text, tool_use, two_chunks
from mc_helpers import (CS_PATH, HCDE_PATH, INPUTS, MajorClaude, alone_text, client, lines, load_major_of,
                        major_of, mini, other_text, recorded, spy_tools, use_claude, write)
from orch_helpers import Claude, FakeAgent, FakeStream, orch_mod, prompt

BEFORE = recorded("before_prompts.json")

RULE3 = ("(3) Unrelated to UW {s} advising, and not about another UW major: reply with the single "
         "word OFFTOPIC. Judge follow-ups by the earlier messages.")
RULE4 = ("(4) Asks for a degree plan, the requirements or the admission rules of a different "
         "major: reply with the single word OTHERMAJOR. Comparing majors, applying to {s}, and "
         "courses of any department are not this.")


def squash(s):
    return " ".join(s.split())


def expected_cs_route():
    old = squash(BEFORE["ROUTE_PROMPT"])
    head, rest = old.split("(3) ", 1)
    _, rest = rest.split("(4) ", 1)
    assert rest.count("(5) ") == 1
    rest = rest.replace("(5) ", "(6) ")
    return f"{head}{RULE3.format(s='CS')} {RULE4.format(s='CS')} (5) {rest}"


# ---------------------------------------------------------------- AC-14

@pytest.mark.parametrize("name,value", [
    ("AGENT_SYSTEM_PROMPT", lambda: AGENT_SYSTEM_PROMPT),
    ("OFF_TOPIC_MESSAGE", lambda: OFF_TOPIC_MESSAGE),
    ("REFUSAL_MESSAGE", lambda: REFUSAL_MESSAGE),
    ("ADVISOR_PROMPT", lambda: prompt("ADVISOR_PROMPT")),
    ("WRITE_PROMPT", lambda: prompt("WRITE_PROMPT")),
])
def test_ac14_constant_is_todays_text(name, value):
    assert value() == BEFORE[name]


def test_ac14_route_prompt_changes_only_in_the_two_places():
    assert squash(prompt("ROUTE_PROMPT")) == expected_cs_route()


def test_ac14_cs_tool_schemas_are_unchanged():
    assert Toolbox(catalog_path=CS_PATH).schemas() == recorded("before_cs_schemas.json")
    assert Toolbox().schemas() == recorded("before_cs_schemas.json")


# ---------------------------------------------------------------- AC-4, on what is really sent

def sent_for(monkeypatch, mid, route=None, paths=None):
    claude = MajorClaude(route=route, calls=[("get_course", {"course_id": "MATH 124"})])
    use_claude(monkeypatch, claude)
    r = client(paths).post("/ask", json={"question": "q", "major": mid})
    assert r.status_code == 200, r.text
    return claude, r.json()


def test_ac4_cs_sends_todays_prompts_and_tools(monkeypatch):
    claude, _ = sent_for(monkeypatch, "cs")
    assert [k for k, _ in claude.log] == ["route", "gather", "gather", "write"]
    assert squash(claude.of("route")[0]["system"]) == expected_cs_route()
    for kw in claude.of("gather"):
        assert kw["system"] == BEFORE["ADVISOR_PROMPT"]
        assert kw["tools"] == recorded("before_cs_schemas.json")
    assert claude.of("write")[0]["system"] == BEFORE["WRITE_PROMPT"]


def test_ac4_hcde_prompts_and_schemas_name_only_hcde(monkeypatch):
    claude, _ = sent_for(monkeypatch, "hcde")
    assert [k for k, _ in claude.log] == ["route", "gather", "gather", "write"]
    for kind, kw in claude.log:
        for part in (kw["system"], json.dumps(kw.get("tools", []))):
            assert "CS B.S." not in part and "Allen School" not in part, (kind, part)
            for starting in ("starting_points", "assumed: true", "how much programming",
                             "starting course"):
                assert starting not in part, (kind, starting)
        assert "HCDE" in kw["system"], kind
    for kw in claude.of("gather"):
        assert "HCDE" in json.dumps(kw["tools"])
        assert kw["tools"] == Toolbox(catalog_path=HCDE_PATH).schemas()
    (plan,) = [t for t in claude.of("gather")[0]["tools"] if t["name"] == "make_plan"]
    assert "HCDE" in plan["description"]
    assert "starting_points" not in plan["input_schema"]["properties"]


def test_ac4_hcde_route_prompt_is_the_cs_one_with_hcde(monkeypatch):
    claude, _ = sent_for(monkeypatch, "hcde")
    want = expected_cs_route().replace("CS B.S.", "HCDE B.S.").replace("UW CS ", "UW HCDE ") \
        .replace("applying to CS,", "applying to HCDE,")
    assert squash(claude.of("route")[0]["system"]) == want


def test_ac4_hcde_advisor_prompt_drops_only_the_two_starting_rules(monkeypatch):
    """AMBIGUITY: the spec fills `audience` into the advisor prompt and names no other change,
    but the CS prompt also says "UW CS advising" in its off-topic rule. Both readings are
    accepted here; test_ac4_hcde_advisor_is_not_told_to_reject_non_cs is the strict one."""
    claude, _ = sent_for(monkeypatch, "hcde")
    lines_ = [ln for ln in BEFORE["ADVISOR_PROMPT"].split("\n")
              if not ln.startswith(("- When the student says how much programming",
                                    "- Do not reply with ASK only because"))]
    assert len(lines_) == len(BEFORE["ADVISOR_PROMPT"].split("\n")) - 2
    want = "\n".join(lines_).replace("Allen School CS B.S.", "HCDE B.S.")
    # AC-4, "nothing about starting courses": the follow-up rule also names the starting course.
    assert want.count("starting course, ") == 1
    want = want.replace("starting course, ", "")
    # Section 3 "Gen-ed names": a category with `accepts` keeps its degree-file name.
    assert want.count("Areas of Inquiry (AoI)") == 1
    want = want.replace("Areas of Inquiry (AoI)",
                        "Additional Arts and Humanities or Social Sciences (AoI)")
    got = claude.of("gather")[0]["system"].replace("UW HCDE advising", "UW CS advising")
    assert got == want


def test_ac4_hcde_advisor_is_not_told_to_reject_non_cs(monkeypatch):
    """AMBIGUITY (see above): an HCDE agent must not treat "unrelated to UW CS advising" as off
    topic."""
    claude, _ = sent_for(monkeypatch, "hcde")
    for kind, kw in claude.log:
        assert "UW CS" not in kw["system"], kind


@pytest.mark.parametrize("raw,status,reason,message", [
    ("OFFTOPIC", "refused", "off_topic",
     "I can only help with UW HCDE advising. Try asking about courses, degree plans or "
     "applying to the major."),
    ("REFUSE", "refused", "llm",
     "I can't answer that reliably from the information I have. Please contact an HCDE academic "
     "adviser."),
])
def test_ac4_hcde_fixed_texts(monkeypatch, raw, status, reason, message):
    _, body = sent_for(monkeypatch, "hcde", route=raw)
    assert (body["status"], body["refusal_reason"], body["answer"]) == (status, reason, message)


@pytest.mark.parametrize("raw,message", [("OFFTOPIC", BEFORE["OFF_TOPIC_MESSAGE"]),
                                         ("REFUSE", BEFORE["REFUSAL_MESSAGE"])])
def test_ac14_cs_fixed_texts(monkeypatch, raw, message):
    _, body = sent_for(monkeypatch, "cs", route=raw)
    assert body["answer"] == message


# ---------------------------------------------------------------- AC-5, Orchestrator

def test_contract_orchestrator_new_parameters():
    params = inspect.signature(orch_mod().Orchestrator).parameters
    assert params["major"].default is None
    assert params["other_majors"].default in ([], (), None)


def ask(**kw):
    claude = Claude(route=resp(text("OTHERMAJOR")))
    agent = FakeAgent("advisor")
    a = orch_mod().Orchestrator([agent], client=claude, **kw).ask("plan the other one")
    assert claude.kinds() == ["route"] and agent.calls == []
    assert (a.status, a.refusal_reason) == ("refused", "other_major")
    assert a.citations == [] and a.sources == [] and a.tool_calls == []
    return a.answer


def test_ac5_orchestrator_one_two_and_no_other_majors():
    assert ask(other_majors=["HCDE"]) == other_text("CS", "HCDE")
    # AMBIGUITY: "joined by commas and 'or'". With two names only "or" is needed.
    assert ask(other_majors=["HCDE", "ME"]) == other_text("CS", "HCDE or ME")
    assert ask(other_majors=[]) == alone_text("CS")
    assert ask() == alone_text("CS")


def test_ac5_orchestrator_three_others():
    """AMBIGUITY: no comma before "or" assumed."""
    assert ask(other_majors=["HCDE", "ME", "ECE"]) == other_text("CS", "HCDE, ME or ECE")


def test_ac5_orchestrator_uses_its_major():
    major = load_major_of(HCDE_PATH)
    assert ask(major=major, other_majors=["CS"]) == other_text("HCDE", "CS")
    assert ask(major=major) == alone_text("HCDE")


# ---------------------------------------------------------------- AC-5 and the boundary, in the app

OTHER = {"cs": other_text("CS", "HCDE"), "hcde": other_text("HCDE", "CS")}


@pytest.mark.parametrize("mid", ["cs", "hcde"])
@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
@pytest.mark.parametrize("raw", ["OTHERMAJOR", "  OTHERMAJOR: the other one"])
def test_ac5_othermajor_is_one_call_and_no_tool(monkeypatch, mid, url, raw):
    claude = MajorClaude(route=raw)
    use_claude(monkeypatch, claude)
    runs = spy_tools(monkeypatch)
    question = {"cs": "Make me an HCDE plan", "hcde": "Make me a CS plan"}[mid]
    r = client().post(url, json={"question": question, "major": mid})
    if url == "/ask":
        assert r.status_code == 200, r.text
        body = r.json()
    else:
        (line,) = lines(r)
        assert line["type"] == "done"
        body = line["result"]
    assert (body["status"], body["refusal_reason"], body["answer"]) == (
        "refused", "other_major", OTHER[mid])
    assert body["refused"] is True
    assert body["citations"] == [] and body["retrieved"] == [] and body["tool_calls"] == []
    assert [k for k, _ in claude.log] == ["route"]
    assert major_of(claude.of("route")[0]["system"]) == mid
    assert runs == []


def test_ac5_app_with_two_others(monkeypatch, tmp_path):
    third = write(tmp_path, mini(id="me", short="ME", audience="ME B.S."), "me.json")
    claude, body = sent_for(monkeypatch, "cs", route="OTHERMAJOR",
                            paths=[CS_PATH, HCDE_PATH, third])
    assert body["answer"] == other_text("CS", "HCDE or ME")
    assert len(claude.log) == 1


@pytest.mark.parametrize("path,mid,short", [(CS_PATH, "cs", "CS"), (HCDE_PATH, "hcde", "HCDE")])
def test_ac5_app_with_one_major(monkeypatch, path, mid, short):
    claude, body = sent_for(monkeypatch, mid, route="OTHERMAJOR", paths=path)
    assert body["answer"] == alone_text(short)
    assert len(claude.log) == 1


# ---------------------------------------------------------------- AC-3, real agents and tools

@pytest.fixture
def index(monkeypatch):
    """Search without a model or an index: the retriever finds two fixed chunks."""
    retriever = FakeRetriever(two_chunks())
    real = Toolbox.__init__

    def init(self, *a, **kw):
        kw.setdefault("retriever", retriever)
        real(self, *a, **kw)

    monkeypatch.setattr(Toolbox, "__init__", init)


def degree(mid):
    return load_catalog({"cs": CS_PATH, "hcde": HCDE_PATH}[mid]).degree_name


def check_conversations(claude, expected_majors):
    """Every call that carries a major's question was made with that major's prompt and tools,
    and every tool ran on that major."""
    seen = {m: [] for m in ("cs", "hcde")}
    for kind, kw in claude.log:
        said = repr(kw["messages"])
        (mid,) = [m for m in ("cs", "hcde") if f"QUESTION-{m}" in said]
        assert major_of(kw["system"]) == mid, (kind, mid)
        if kind == "gather":
            assert kw["tools"] == Toolbox(
                catalog_path={"cs": CS_PATH, "hcde": HCDE_PATH}[mid]).schemas()
        seen[mid].append(kind)
    for mid in seen:
        want = ["route", "gather", "gather", "write"] if mid in expected_majors else []
        assert seen[mid] == want, mid

    results = claude.tool_results()
    assert sorted(m for m, _ in results) == sorted(expected_majors)
    for mid, got in results:
        assert got["make_plan"]["plan"]["degree_name"] == degree(mid)
        assert got["get_unlocks"] == Toolbox(
            catalog_path={"cs": CS_PATH, "hcde": HCDE_PATH}[mid]).run(
                "get_unlocks", {"course_id": "MATH 126"}).content
    for kw in claude.of("write"):
        mid = major_of(kw["system"])
        assert degree({"cs": "hcde", "hcde": "cs"}[mid]) not in repr(kw["messages"])


@pytest.mark.parametrize("mid", ["cs", "hcde"])
@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
def test_ac3_default_app_reaches_only_the_chosen_agent(monkeypatch, index, mid, url):
    claude = MajorClaude()
    fake = use_claude(monkeypatch, claude)
    runs = spy_tools(monkeypatch)
    c = client()
    assert fake.built == []
    r = c.post(url, json={"question": f"QUESTION-{mid}", "major": mid})
    assert r.status_code == 200, r.text
    assert f"Reply for {mid}" in r.text
    assert {m for m, _ in runs} == {mid}
    check_conversations(claude, [mid])


def test_ac3_switching_back_and_forth_stays_separate(monkeypatch, index):
    claude = MajorClaude()
    use_claude(monkeypatch, claude)
    c = client()
    for mid in ("cs", "hcde", "cs", "hcde"):
        claude.log.clear()
        r = c.post("/ask", json={"question": f"QUESTION-{mid}", "major": mid})
        assert r.json()["answer"] == f"Reply for {mid} [1].", r.text
        check_conversations(claude, [mid])


@pytest.mark.parametrize("warm", [False, True], ids=["first_use", "already_built"])
def test_ac3_two_concurrent_streams_do_not_mix(monkeypatch, index, warm):
    barrier = threading.Barrier(2, timeout=20)
    claude = MajorClaude()
    use_claude(monkeypatch, claude)
    c = client()
    if warm:
        for mid in ("cs", "hcde"):
            c.post("/ask", json={"question": f"QUESTION-{mid}", "major": mid})
        claude.log.clear()
    claude.gate = barrier.wait  # both are inside their first gathering round at once
    replies = {}

    def go(mid):
        replies[mid] = c.post("/ask/stream", json={"question": f"QUESTION-{mid}", "major": mid})

    threads = [threading.Thread(target=go, args=(m,), daemon=True) for m in ("cs", "hcde")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not barrier.broken, "the two streams never overlapped"
    assert set(replies) == {"cs", "hcde"}
    for mid, r in replies.items():
        got = lines(r)
        assert got[-1]["type"] == "done", got[-1]
        assert got[-1]["result"]["answer"] == f"Reply for {mid} [1]."
        assert "".join(x["text"] for x in got if x["type"] == "delta") == f"Reply for {mid} [1]."
    check_conversations(claude, ["cs", "hcde"])


@pytest.mark.parametrize("mid,other", [("cs", "hcde"), ("hcde", "cs")])
@pytest.mark.parametrize("field", ["major", "degree", "catalog"])
def test_ac3_claude_cannot_choose_another_major(monkeypatch, index, mid, other, field):
    bad = dict(INPUTS[mid], **{field: other})
    claude = MajorClaude(calls=[("make_plan", bad)])
    use_claude(monkeypatch, claude)
    r = client().post("/ask", json={"question": "q", "major": mid})
    assert r.status_code == 200, r.text
    ((_, got),) = claude.tool_results()
    assert got["make_plan"]["error"] == "invalid_input"
    assert "plan" not in got["make_plan"]
    assert r.json()["tool_calls"] == [{"name": "make_plan", "input": bad, "ok": False}]


# ---------------------------------------------------------------- AC-4, the other ways to a fixed text

REFUSAL = {
    "cs": "I can't answer that reliably from the information I have. Please contact an Allen "
          "School academic adviser.",
    "hcde": "I can't answer that reliably from the information I have. Please contact an HCDE "
            "academic adviser.",
}
OFF_TOPIC = {
    "cs": BEFORE["OFF_TOPIC_MESSAGE"],
    "hcde": "I can only help with UW HCDE advising. Try asking about courses, degree plans or "
            "applying to the major.",
}


class NeverDoneClaude(MajorClaude):
    """Asks for one more tool in every gathering round."""

    def _create(self, **kw):
        if [t.get("name") for t in kw.get("tools", [])] == ["hand_off"]:
            return super()._create(**kw)
        self._record("gather", kw)
        n = len(self.of("gather"))
        assert n < 100, "the agent has no step limit"
        return resp(tool_use(f"s{n}", "get_course", {"course_id": "MATH 124"}))


class FinalWordClaude(MajorClaude):
    """Hands off and gathers as usual; the writing call replies with `word`."""

    def __init__(self, word):
        super().__init__(calls=[("get_course", {"course_id": "MATH 124"})])
        self.word = word

    def _stream(self, **kw):
        self._record("write", kw)
        return FakeStream([self.word])


def result_of(monkeypatch, claude, url, mid):
    """(the result, the streamed text) of one question to the default app."""
    use_claude(monkeypatch, claude)
    r = client().post(url, json={"question": "q", "major": mid})
    assert r.status_code == 200, r.text
    if url == "/ask":
        return r.json(), ""
    got = lines(r)
    assert got[-1]["type"] == "done", got[-1]
    return got[-1]["result"], "".join(x["text"] for x in got if x["type"] == "delta")


@pytest.mark.parametrize("mid", ["cs", "hcde"])
@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
def test_ac4_step_limit_text_names_the_majors_adviser(monkeypatch, mid, url):
    claude = NeverDoneClaude()
    body, streamed = result_of(monkeypatch, claude, url, mid)
    assert len(claude.of("gather")) > 1
    assert (body["status"], body["refusal_reason"], body["answer"]) == (
        "refused", "step_limit", REFUSAL[mid])
    assert streamed in ("", REFUSAL[mid])


@pytest.mark.parametrize("mid", ["cs", "hcde"])
@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
@pytest.mark.parametrize("word,reason,texts", [("REFUSE", "llm", REFUSAL),
                                               ("OFFTOPIC", "off_topic", OFF_TOPIC)])
def test_ac4_fixed_text_when_the_writing_call_declines(monkeypatch, mid, url, word, reason, texts):
    claude = FinalWordClaude(word)
    body, streamed = result_of(monkeypatch, claude, url, mid)
    assert [k for k, _ in claude.log] == ["route", "gather", "gather", "write"]
    assert (body["status"], body["refusal_reason"], body["answer"]) == ("refused", reason,
                                                                        texts[mid])
    assert streamed in ("", texts[mid])  # never the bare word, never another major's text


@pytest.mark.parametrize("mid,short", [("cs", "CS"), ("hcde", "HCDE")])
def test_ac4_tools_of_every_call_name_the_chosen_major(monkeypatch, mid, short):
    claude, _ = sent_for(monkeypatch, mid)
    assert [k for k, _ in claude.log] == ["route", "gather", "gather", "write"]
    (hand_off,) = claude.of("route")[0]["tools"]
    assert hand_off["name"] == "hand_off"
    assert f"UW {short} advising" in hand_off["description"]
    if mid == "hcde":
        for kind, kw in claude.log:
            sent = json.dumps(kw.get("tools", []))
            for cs_only in ("UW CS ", "CS B.S.", "Allen School"):
                assert cs_only not in sent, (kind, cs_only)
