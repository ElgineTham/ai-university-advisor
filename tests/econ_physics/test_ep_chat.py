"""AC-12 to AC-15, AC-17, AC-19 and AC-23 of specs/econ-physics.md on the four real majors, with a
fake Claude client. No live API call: tests/conftest.py blocks the network."""
import copy
import importlib
import itertools
import json
import re
import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from advisor.tools import Toolbox

from agent_helpers import FakeRetriever, resp, text, tool_use, two_chunks
from ep_helpers import (ADMISSION_PATHS, ALL_PATHS, FOREIGN, LANGUAGE_NOTE, MAJORS, NEW,
                        PATHS_BY_MAJOR, SHORT, degree_file, draft_note, used_ids)
from mc_helpers import areas_of, lines, spy_tools, use_claude
from orch_helpers import FakeStream

PAIRS = list(itertools.permutations(MAJORS, 2))
PLAN = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18, "total_credits_earned": None}
ADMISSION = {"cs": None, "econ": "other", "hcde": "engineering", "physics": "standard"}
# how a prompt names its own major
MARKS = {
    "cs": r"Allen School|UW CS |applying to CS,",
    "econ": r"Economics B\.A\.|UW Economics |applying to Economics,|an Economics academic",
    "hcde": r"HCDE",
    "physics": r"Physics B\.S\.|UW Physics |applying to Physics,|a Physics academic",
}


def plan_input(major):
    return dict(PLAN, admission=ADMISSION[major]) if ADMISSION[major] else dict(PLAN)


def major_of(system):
    system = system if isinstance(system, str) else json.dumps(system)
    found = [m for m, pattern in MARKS.items() if re.search(pattern, system)]
    assert len(found) == 1, ("a system prompt that doesn't name exactly one major", found, system)
    return found[0]


class FourClaude:
    """route: the routing reply, or None to hand off. calls: {major: tool calls}."""

    def __init__(self, route=None, calls=None, gate=None):
        self.route, self.gate, self.calls = route, gate, calls
        self.log, self.lock = [], threading.Lock()
        self.messages = SimpleNamespace(create=self._create, stream=self._stream)

    def tool_calls(self, major):
        if self.calls is not None:
            return self.calls[major]
        return [("make_plan", plan_input(major)),
                ("search_knowledge", {"query": "admission requirements advising"})]

    def _record(self, kind, kw):
        with self.lock:
            self.log.append((kind, copy.deepcopy(kw)))

    def _create(self, **kw):
        if [t.get("name") for t in kw.get("tools", [])] == ["hand_off"]:
            self._record("route", kw)
            if self.route is not None:
                return resp(text(self.route))
            return resp(tool_use("h1", "hand_off", {"agent": "advisor"}))
        self._record("gather", kw)
        if isinstance(kw["messages"][-1]["content"], str):
            if self.gate:
                self.gate()
            calls = self.tool_calls(major_of(kw["system"]))
            return resp(*[tool_use(f"t{i}", n, copy.deepcopy(a)) for i, (n, a) in enumerate(calls)])
        return resp(text("DONE"))

    def _stream(self, **kw):
        self._record("write", kw)
        return FakeStream([f"Reply for {major_of(kw['system'])} [1]."])

    def of(self, kind):
        return [kw for k, kw in self.log if k == kind]


@pytest.fixture(autouse=True)
def _degree_files():
    missing = [p.name for p in ALL_PATHS if not p.is_file()]
    assert not missing, f"degree files that do not exist yet: {missing}"


@pytest.fixture
def index(monkeypatch):
    """Search without a model or an index: the retriever finds two fixed chunks."""
    retriever = FakeRetriever(two_chunks())
    real = Toolbox.__init__

    def init(self, *a, **kw):
        kw.setdefault("retriever", retriever)
        real(self, *a, **kw)

    monkeypatch.setattr(Toolbox, "__init__", init)


def app(paths=ALL_PATHS):
    from advisor.api import create_app

    return TestClient(create_app(paths))


def boxes(major):
    return Toolbox(catalog_path=PATHS_BY_MAJOR[major])


# ---------------------------------------------------------------- AC-12 and /majors

@pytest.mark.smoke
def test_ac12_majors_in_order():
    body = app().get("/majors").json()
    assert [m["id"] for m in body["majors"]] == MAJORS


def test_ac12_the_default_app_loads_all_seven(monkeypatch):
    import advisor.api as api

    monkeypatch.delenv("ADVISOR_CATALOG", raising=False)
    try:
        client = TestClient(importlib.reload(api).app)
        # specs/math-chem-bio.md: seven majors
        seven = ["biology", "chemistry", "cs", "econ", "hcde", "math", "physics"]
        assert [m["id"] for m in client.get("/majors").json()["majors"]] == seven
        assert client.get("/health").json()["majors"] == seven
    finally:
        importlib.reload(api)


@pytest.mark.parametrize("major", MAJORS)
def test_ac23_majors_foreign_language(major):
    entries = {m["id"]: m for m in app().get("/majors").json()["majors"]}
    assert "foreign_language" in entries[major]
    assert entries[major]["foreign_language"] == FOREIGN[major]


@pytest.mark.parametrize("major", NEW)
def test_ac12_majors_entry_of_a_new_major(major):
    entry = {m["id"]: m for m in app().get("/majors").json()["majors"]}[major]
    degree = degree_file(major)["degree"]
    assert entry == {
        "id": major, "short": SHORT[major], "title": SHORT[major], "draft": True,
        "examples": degree["examples"], "advising": degree["advising"],
        "starting_points": [{"id": "math", "question": "Where are you starting in math?",
                             "default": "MATH 124",
                             "options": [{"course": "MATH 120", "label": "Precalculus"},
                                         {"course": "MATH 124", "label": "Calculus"}]}],
        "admission": {"question": degree["admission"]["question"],
                      "default": degree["admission"]["default"],
                      "options": [{"id": p["id"], "label": p["label"]}
                                  for p in degree["admission"]["paths"]]},
        "areas": areas_of(PATHS_BY_MAJOR[major]), "foreign_language": 15,
        "sequences": [],  # specs/math-chem-bio.md, section 2
    }


# ---------------------------------------------------------------- AC-13

def others_text(major):
    rest = [SHORT[m] for m in MAJORS if m != major]
    return (f"This chat is about {SHORT[major]}. I can also help with "
            f"{', '.join(rest[:-1])} or {rest[-1]}: choose it at the top of the page.")


@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
@pytest.mark.parametrize("major,other", [
    pytest.param(*p, marks=pytest.mark.smoke) if p == ("econ", "cs") else p for p in PAIRS
], ids=[f"{a}-asks-{b}" for a, b in PAIRS])
def test_ac13_another_majors_plan_is_refused_without_plan_or_search(monkeypatch, major, other, url):
    claude = FourClaude(route="OTHERMAJOR")
    use_claude(monkeypatch, claude)
    runs = spy_tools(monkeypatch)
    r = app().post(url, json={"question": f"Make me a {SHORT[other]} degree plan", "major": major})
    assert r.status_code == 200, r.text
    if url == "/ask":
        body = r.json()
    else:
        (line,) = lines(r)
        assert line["type"] == "done"
        body = line["result"]
    assert (body["status"], body["refusal_reason"], body["answer"]) == (
        "refused", "other_major", others_text(major))
    assert body["tool_calls"] == [] and body["retrieved"] == [] and body["citations"] == []
    assert [k for k, _ in claude.log] == ["route"] and runs == []
    assert major_of(claude.of("route")[0]["system"]) == major


def test_ac13_the_text_for_economics_is_exactly_this():
    assert others_text("econ") == ("This chat is about Economics. I can also help with CS, HCDE "
                                   "or Physics: choose it at the top of the page.")


# ---------------------------------------------------------------- AC-14 and AC-23 (chat)

def make_plan(major, **inp):
    res = boxes(major).run("make_plan", dict(plan_input(major), **inp))
    assert res.ok is True, res.content
    return res.content


@pytest.mark.smoke
@pytest.mark.parametrize("major", MAJORS)
def test_ac14_make_plan_gives_only_its_own_majors_plan(major):
    plan = make_plan(major)["plan"]
    assert plan["degree_name"] == degree_file(major)["degree"]["name"]
    ids = {c for q in plan["quarters"] for c in q["courses"]}
    assert ids and ids <= used_ids(major), sorted(ids - used_ids(major))


@pytest.mark.parametrize("major,other", PAIRS, ids=[f"{a}-to-{b}" for a, b in PAIRS])
def test_ac14_make_plan_has_no_field_to_choose_another_major(major, other):
    box = boxes(major)
    (schema,) = [t for t in box.schemas() if t["name"] == "make_plan"]
    assert not set(schema["input_schema"]["properties"]) & {"major", "degree", "catalog", "program"}
    for field in ("major", "degree", "catalog"):
        res = box.run("make_plan", dict(plan_input(major), **{field: other}))
        assert res.ok is False and res.content["error"] == "invalid_input", res.content
        assert "plan" not in res.content


@pytest.mark.parametrize("major", NEW)
def test_ac14_new_majors_ask_for_the_admission_path(major):
    res = boxes(major).run("make_plan", dict(PLAN, admission=None))
    assert res.ok is True, res.content
    assert set(res.content) == {"ask_student"}
    ask = res.content["ask_student"]
    admission = degree_file(major)["degree"]["admission"]
    assert ask.startswith(admission["question"]), ask
    for path in admission["paths"]:
        assert path["label"] in ask, ask


@pytest.mark.parametrize("major", MAJORS)
def test_ac23_language_and_draft_notes_in_the_chat(major):
    for admission in ADMISSION_PATHS.get(major, [ADMISSION[major]]):
        content = make_plan(major, **({"admission": admission} if admission else {}))
        notes = content["notes"]
        assert notes.count(LANGUAGE_NOTE) == (0 if major == "hcde" else 1), notes
        assert notes.count(draft_note(SHORT[major])) == (0 if major == "cs" else 1), notes


@pytest.mark.parametrize("major", NEW)
def test_ac23_notes_when_the_plan_does_not_fit(major):
    content = make_plan(major, graduate_by="AU2027")
    assert content["feasible"] is False
    with_plan = any(o.get("plan") for o in content.get("options", []))
    assert content["notes"].count(LANGUAGE_NOTE) == int(with_plan), content["notes"]


def test_contract_cs_chat_names_economics_in_the_majors_only_note():
    res = boxes("cs").run("get_course", {"course_id": "ECON 382"})
    assert res.ok is True, res.content
    assert res.content["majors_note"] == "Only students admitted to Economics can take this course."


# ---------------------------------------------------------------- AC-17

def sent_for(monkeypatch, major, calls=None, route=None):
    calls = calls or [("get_course", {"course_id": "MATH 124"})]
    claude = FourClaude(route=route, calls={major: calls})
    use_claude(monkeypatch, claude)
    r = app().post("/ask", json={"question": "q", "major": major})
    assert r.status_code == 200, r.text
    return claude, r.json()


FORBIDDEN = [r"\bCS\b", r"Computer Science", r"Allen School", r"HCDE", r"Human Centered",
             r"(?i)programming", r"\bCSE 1[24]\d\b"]


@pytest.mark.parametrize("major", NEW)
def test_ac17_prompts_and_tools_name_neither_cs_hcde_nor_programming(monkeypatch, major):
    claude, _ = sent_for(monkeypatch, major)
    assert [k for k, _ in claude.log] == ["route", "gather", "gather", "write"]
    bad = []
    for kind, kw in claude.log:
        sent = {"system": json.dumps(kw["system"]), "tools": json.dumps(kw.get("tools", []))}
        for where, value in sent.items():
            for pattern in FORBIDDEN:
                for m in re.finditer(pattern, value):
                    bad.append((kind, where, value[max(0, m.start() - 60):m.end() + 60]))
    assert not bad, bad


@pytest.mark.parametrize("major", NEW)
def test_ac17_every_tool_description_of_a_new_major(major):
    for schema in boxes(major).schemas():
        value = json.dumps(schema)
        for pattern in FORBIDDEN:
            assert not re.search(pattern, value), (schema["name"], pattern)


@pytest.mark.parametrize("major", NEW)
def test_contract_starting_rules_use_the_starting_points_question(monkeypatch, major):
    """"For other majors they use the starting point's question instead." AMBIGUITY: read as: the
    advisor prompt still has the starting_points rules and speaks of math, as the question does."""
    claude, _ = sent_for(monkeypatch, major)
    system = claude.of("gather")[0]["system"]
    assert "starting_points" in system
    assert "starting in math" in system.lower(), system


def test_contract_cs_prompts_still_speak_of_programming(monkeypatch):
    claude, _ = sent_for(monkeypatch, "cs")
    assert "how much programming" in claude.of("gather")[0]["system"]


@pytest.mark.parametrize("major", NEW)
@pytest.mark.parametrize("word,reason,message", [
    ("OFFTOPIC", "off_topic", "I can only help with UW {short} advising. Try asking about courses, "
                              "degree plans or applying to the major."),
    ("REFUSE", "llm", "I can't answer that reliably from the information I have. Please contact "
                      "{adviser}."),
])
def test_contract_fixed_texts_name_the_new_major(monkeypatch, major, word, reason, message):
    _, body = sent_for(monkeypatch, major, route=word)
    degree = degree_file(major)["degree"]
    assert (body["status"], body["refusal_reason"]) == ("refused", reason)
    assert body["answer"] == message.format(short=SHORT[major], adviser=degree["adviser"])


# ---------------------------------------------------------------- AC-19

def plans_seen(claude):
    """{major: degree_name of the plan its own conversation got}."""
    out = {}
    for kw in claude.of("gather"):
        last = kw["messages"][-1]["content"]
        if isinstance(last, str):
            continue
        block = next(b for b in last if b["tool_use_id"] == "t0")["content"]
        body = block if block.startswith("{") else block.split("\n", 1)[1]
        out[major_of(kw["system"])] = json.loads(body)["plan"]["degree_name"]
    return out


SMOKE_PAIRS = [("cs", "econ"), ("hcde", "physics")]  # a routed chat for each major
AT_ONCE = list(itertools.combinations(MAJORS, 2))


@pytest.mark.parametrize("pair", [
    pytest.param(p, marks=pytest.mark.smoke) if p in SMOKE_PAIRS else p for p in AT_ONCE
], ids=["-".join(p) for p in AT_ONCE])
def test_ac19_two_majors_at_once_do_not_mix(monkeypatch, index, pair):
    barrier = threading.Barrier(2, timeout=30)
    claude = FourClaude()
    use_claude(monkeypatch, claude)
    client = app()
    claude.gate = barrier.wait
    replies = {}

    def go(major):
        replies[major] = client.post("/ask/stream",
                                     json={"question": f"QUESTION-{major}", "major": major})

    threads = [threading.Thread(target=go, args=(m,), daemon=True) for m in pair]
    for t in threads:
        t.start()
    for t in threads:
        t.join(90)
    assert not barrier.broken, "the two requests never overlapped"
    assert set(replies) == set(pair)
    for major, r in replies.items():
        got = lines(r)
        assert got[-1]["type"] == "done", got[-1]
        assert got[-1]["result"]["answer"] == f"Reply for {major} [1]."
    for kind, kw in claude.log:
        (major,) = [m for m in pair if f"QUESTION-{m}" in repr(kw["messages"])]
        assert major_of(kw["system"]) == major, kind
        if kind == "gather":
            assert kw["tools"] == boxes(major).schemas(), major
    assert plans_seen(claude) == {m: degree_file(m)["degree"]["name"] for m in pair}
