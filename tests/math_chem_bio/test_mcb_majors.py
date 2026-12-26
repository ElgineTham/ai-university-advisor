"""AC-21 and the real-major side of AC-14 of specs/math-chem-bio.md: the seven majors, with a fake
Claude client. No live API call: tests/conftest.py blocks the network."""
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
from ep_helpers import CARD_SENTENCE, LANGUAGE_NOTE, draft_note
from mc_helpers import areas_of, lines, spy_tools, use_claude
from mcb_helpers import (ADMISSION_PATHS, ALL_PATHS, END, FOREIGN, MAJORS, NEW, SHORT, START,
                         all_courses, degree_file, used_ids)
from mcb_helpers import ep
from orch_helpers import FakeStream

PATHS = ep.PATHS_BY_MAJOR
PAIRS = list(itertools.permutations(MAJORS, 2))
PLAN = {"start": START, "graduate_by": END, "max_credits": 18, "total_credits_earned": None}
ADMISSION = {"biology": "other", "chemistry": "other", "cs": None, "econ": "other",
             "hcde": "engineering", "math": "standard", "physics": "standard"}
MARKS = {
    "biology": r"Biology B\.S\.|UW Biology |applying to Biology,|a Biology academic",
    "chemistry": r"Chemistry B\.S\.|UW Chemistry |applying to Chemistry,|a Chemistry academic",
    "cs": r"Allen School|UW CS |applying to CS,",
    "econ": r"Economics B\.A\.|UW Economics |applying to Economics,|an Economics academic",
    "hcde": r"HCDE",
    "math": r"Mathematics B\.A\.|UW Mathematics |applying to Mathematics,|a Mathematics academic",
    "physics": r"Physics B\.S\.|UW Physics |applying to Physics,|a Physics academic",
}


def plan_input(major):
    return dict(PLAN, admission=ADMISSION[major]) if ADMISSION[major] else dict(PLAN)


def major_of(system):
    system = system if isinstance(system, str) else json.dumps(system)
    found = [m for m, pattern in MARKS.items() if re.search(pattern, system)]
    assert len(found) == 1, ("a system prompt that doesn't name exactly one major", found, system)
    return found[0]


class SevenClaude:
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
    return Toolbox(catalog_path=PATHS[major])


def majors_body():
    return {m["id"]: m for m in app().get("/majors").json()["majors"]}


# ---------------------------------------------------------------- GET /majors

@pytest.mark.smoke
def test_ac21_majors_in_order():
    assert [m["id"] for m in app().get("/majors").json()["majors"]] == MAJORS


def test_ac21_the_default_app_loads_all_seven(monkeypatch):
    import advisor.api as api

    monkeypatch.delenv("ADVISOR_CATALOG", raising=False)
    try:
        client = TestClient(importlib.reload(api).app)
        assert [m["id"] for m in client.get("/majors").json()["majors"]] == MAJORS
        assert client.get("/health").json()["majors"] == MAJORS
    finally:
        importlib.reload(api)


@pytest.mark.parametrize("major", NEW)
def test_ac14_majors_entry_of_a_new_major(major):
    entry = majors_body()[major]
    degree = degree_file(major)["degree"]
    points = [{"id": p["id"], "question": p["question"], "default": p["default"],
               "options": [{"course": o["course"], "label": o["label"]} for o in p["options"]]}
              for p in degree["starting_points"]]
    sequences = []
    if major == "biology":
        (req,) = [r for r in degree["requirements"] if r.get("question")]
        sequences = [{"id": "chemistry", "question": req["question"],
                      "choices": [{"id": c["id"], "label": c["label"]} for c in req["choices"]]}]
    assert entry == {
        "id": major, "short": SHORT[major], "title": SHORT[major], "draft": True,
        "examples": degree["examples"], "advising": degree["advising"],
        "starting_points": points,
        "admission": {"question": degree["admission"]["question"],
                      "default": degree["admission"]["default"],
                      "options": [{"id": p["id"], "label": p["label"]}
                                  for p in degree["admission"]["paths"]]},
        "areas": areas_of(PATHS[major]), "foreign_language": FOREIGN[major],
        "sequences": sequences,
    }
    if major == "biology":
        assert [c["id"] for c in sequences[0]["choices"]] == ["full", "middle", "short"]
    assert len(points) == (1 if major == "math" else 2)


@pytest.mark.parametrize("major", [m for m in MAJORS if m != "biology"])
def test_ac14_majors_without_a_question_have_an_empty_sequences_list(major):
    assert majors_body()[major]["sequences"] == []


# ---------------------------------------------------------------- AC-14: /plan and make_plan

BODY = {"start": START, "graduate_by": END, "max_credits": 18}


def sequences_field(choice, option_id, assumed):
    req = next(r for r in degree_file("biology")["degree"]["requirements"]
               if r.get("question"))
    label = next(o["label"] for o in req["options"] if o["id"] == option_id)
    return [{"id": "chemistry", "choice": choice, "option": option_id, "label": label,
             "assumed": assumed}]


@pytest.mark.parametrize("given,completed,choice,option_id,assumed", [
    ({}, [], "full", "full-regular", True),
    ({"sequences": None}, [], "full", "full-regular", True),
    ({"sequences": {}}, [], "full", "full-regular", True),
    ({"sequences": {"chemistry": "full"}}, [], "full", "full-regular", False),
    ({"sequences": {"chemistry": "middle"}}, [], "middle", "middle-regular", False),
    ({"sequences": {"chemistry": "short"}}, [], "short", "short", False),
    # section 1, rule 2: 143 is in the first choice, so the shorter sets stay closed
    ({}, ["CHEM 143"], "full", "full-accelerated", True),
    ({}, ["CHEM 223"], "middle", "middle-regular", True),
    ({}, ["CHEM 120"], "short", "short", True),
    ({"sequences": {"chemistry": "middle"}}, ["CHEM 145"], "middle", "middle-honors", False),
], ids=["omitted", "null", "empty", "full", "middle", "short", "done-143", "done-223",
        "done-120", "middle-with-145"])
def test_ac14_biology_plan_and_tool_report_the_sequence(given, completed, choice, option_id,
                                                         assumed):
    want = sequences_field(choice, option_id, assumed)
    r = app().post("/plan", json=dict(BODY, major="biology", completed=completed, **given))
    assert r.status_code == 200, r.text
    assert r.json()["sequences"] == want
    res = boxes("biology").run("make_plan", dict(plan_input("biology"),
                                                 completed=completed, **given)
                               if completed else dict(plan_input("biology"), **given))
    assert res.ok is True, res.content
    assert res.content["sequences"] == want


def test_ac14_biology_an_infeasible_plan_still_reports_the_sequence():
    r = app().post("/plan", json=dict(BODY, major="biology", graduate_by="AU2027",
                                      sequences={"chemistry": "middle"}))
    assert r.status_code == 200 and r.json()["feasible"] is False, r.text
    assert r.json()["sequences"] == sequences_field("middle", "middle-regular", False)
    res = boxes("biology").run("make_plan", dict(plan_input("biology"), graduate_by="AU2027"))
    assert res.content["feasible"] is False, res.content
    assert res.content["sequences"] == sequences_field("full", "full-regular", True)


@pytest.mark.parametrize("major", [m for m in MAJORS if m != "biology"])
def test_ac14_other_majors_bodies_have_no_sequences(major):
    body = dict(BODY, major=major)
    if ADMISSION[major]:
        body["admission"] = ADMISSION[major]
    for extra in ({}, {"graduate_by": "AU2027"}):
        r = app().post("/plan", json=dict(body, **extra))
        assert r.status_code == 200, r.text
        assert "sequences" not in r.json(), r.json().keys()
    res = boxes(major).run("make_plan", plan_input(major))
    assert res.ok is True and "sequences" not in res.content, res.content


@pytest.mark.parametrize("major,sequences", [
    ("biology", {"nope": "full"}),
    ("biology", {"physics": "algebra"}),
    ("biology", {"chemistry": "nope"}),
    ("biology", {"chemistry": "full-regular"}),
    ("biology", {"chemistry": 1}),
    ("biology", ["short"]),
    ("biology", "short"),
    ("chemistry", {"general": "accelerated"}),
    ("chemistry", {"chemistry": "short"}),
    ("math", {"calculus": "honors"}),
    ("cs", {"mathematics": "honors"}),
    ("physics", {"chemistry": "short"}),
])
def test_ac14_bad_sequences_are_refused(major, sequences):
    r = app().post("/plan", json=dict(BODY, major=major, sequences=sequences))
    assert r.status_code == 422 and r.json()["error"] == "invalid_input", r.text
    res = boxes(major).run("make_plan", dict(plan_input(major), sequences=sequences))
    assert res.ok is False and res.content["error"] == "invalid_input", res.content
    assert "plan" not in res.content


@pytest.mark.parametrize("sequences", [{}, None], ids=["empty", "null"])
@pytest.mark.parametrize("major", MAJORS)
def test_ac14_empty_or_null_sequences_are_accepted_for_every_major(major, sequences):
    body = dict(BODY, major=major, sequences=sequences)
    if ADMISSION[major]:
        body["admission"] = ADMISSION[major]
    r = app().post("/plan", json=body)
    assert r.status_code == 200 and r.json()["feasible"] is True, r.text
    without = {k: v for k, v in body.items() if k != "sequences"}
    assert r.json() == app().post("/plan", json=without).json()


def silent_notes(choice):
    content = make_plan("biology", sequences={"chemistry": choice},
                        starting_points={"math": "MATH 124", "chemistry": "CHEM 142"})
    assert "starting_points" in content, content.keys()
    return [n for n in content["notes"]
            if re.search(r"(?i)(not|n't|never) (\w+ )?(mention|say)", n)
            and re.search(r"(?i)starting|chemistry", n)]


def test_settled_chat_is_told_not_to_mention_an_unneeded_starting_question():
    """"`starting_points` in the answers stays as it is, also when the starting question isn't
    needed. The chat tool then adds a note not to mention it." AMBIGUITY: the note's words aren't
    given; it is recognized as one saying not to mention something about the start or chemistry."""
    assert silent_notes("short"), "biology short needs no chemistry starting course"
    assert not silent_notes("full"), silent_notes("full")


@pytest.mark.parametrize("major", MAJORS)
def test_ac14_the_tool_has_the_field_only_with_a_question(major):
    (schema,) = [t for t in boxes(major).schemas() if t["name"] == "make_plan"]
    assert ("sequences" in schema["input_schema"]["properties"]) is (major == "biology")


# ---------------------------------------------------------------- AC-21: refusals

def others_text(major):
    rest = [SHORT[m] for m in MAJORS if m != major]
    return (f"This chat is about {SHORT[major]}. I can also help with "
            f"{', '.join(rest[:-1])} or {rest[-1]}: choose it at the top of the page.")


def test_ac21_there_are_42_pairs_and_the_text_is_this():
    assert len(PAIRS) == 42
    assert others_text("math") == (
        "This chat is about Mathematics. I can also help with Biology, Chemistry, CS, Economics, "
        "HCDE or Physics: choose it at the top of the page.")


SMOKE_REFUSALS = {("math", "biology"), ("biology", "chemistry"), ("chemistry", "math")}


@pytest.mark.parametrize("url", ["/ask", "/ask/stream"])
@pytest.mark.parametrize("major,other", [
    pytest.param(*p, marks=pytest.mark.smoke) if p in SMOKE_REFUSALS else p for p in PAIRS
], ids=[f"{a}-asks-{b}" for a, b in PAIRS])
def test_ac21_another_majors_plan_is_refused_without_plan_or_search(monkeypatch, major, other, url):
    claude = SevenClaude(route="OTHERMAJOR")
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


# ---------------------------------------------------------------- AC-21: nothing mixes

def make_plan(major, **inp):
    res = boxes(major).run("make_plan", dict(plan_input(major), **inp))
    assert res.ok is True, res.content
    return res.content


@pytest.mark.smoke
@pytest.mark.parametrize("major", MAJORS)
def test_ac21_make_plan_gives_only_its_own_majors_plan(major):
    plan = make_plan(major)["plan"]
    assert plan["degree_name"] == degree_file(major)["degree"]["name"]
    ids = {c for q in plan["quarters"] for c in q["courses"]}
    assert ids and ids <= used_ids(major), sorted(ids - used_ids(major))


@pytest.mark.parametrize("major", NEW)
@pytest.mark.parametrize("field", ["major", "degree", "catalog"])
def test_ac21_make_plan_has_no_field_to_choose_another_major(major, field):
    box = boxes(major)
    (schema,) = [t for t in box.schemas() if t["name"] == "make_plan"]
    assert field not in schema["input_schema"]["properties"]
    res = box.run("make_plan", dict(plan_input(major), **{field: "cs"}))
    assert res.ok is False and res.content["error"] == "invalid_input", res.content


def test_ac21_seven_plans_from_the_same_body():
    client, seen = app(), {}
    for major in MAJORS:
        r = client.post("/plan", json=dict(BODY, major=major))
        assert r.status_code == 200 and r.json()["feasible"] is True, (major, r.text)
        plan = r.json()["plan"]
        assert plan["degree_name"] == degree_file(major)["degree"]["name"]
        ids = {c for q in plan["quarters"] for c in q["courses"]}
        assert ids and ids <= used_ids(major), (major, sorted(ids - used_ids(major)))
        seen[major] = frozenset(ids)
    assert len(set(seen.values())) == 7


@pytest.mark.parametrize("major,extra", [
    ("math", {"starting_points": {"chemistry": "CHEM 110"}}),
    ("econ", {"starting_points": {"chemistry": "CHEM 110"}}),
    ("math", {"admission": "other"}),
    ("chemistry", {"admission": "early"}),
    ("biology", {"admission": "standard"}),
    ("biology", {"starting_points": {"math": "CHEM 110"}}),
])
def test_ac21_another_majors_options_are_refused(major, extra):
    r = app().post("/plan", json=dict(BODY, major=major, **extra))
    assert r.status_code == 422 and r.json()["error"] == "invalid_input", r.text


@pytest.mark.parametrize("major", NEW)
def test_ac23_language_and_draft_notes_in_the_chat(major):
    for admission in ADMISSION_PATHS[major]:
        notes = make_plan(major, admission=admission)["notes"]
        assert notes.count(LANGUAGE_NOTE) == 1, notes
        assert notes.count(draft_note(SHORT[major])) == 1, notes
        others = [n for m, n in SHORT.items() if m not in (major, "cs")]
        assert not [o for o in others if draft_note(o) in notes], notes


@pytest.mark.parametrize("major", NEW)
def test_contract_new_majors_ask_for_the_admission_path(major):
    res = boxes(major).run("make_plan", dict(PLAN, admission=None))
    assert res.ok is True, res.content
    assert set(res.content) == {"ask_student"}
    ask = res.content["ask_student"]
    admission = degree_file(major)["degree"]["admission"]
    assert ask.startswith(admission["question"]), ask
    for path in admission["paths"]:
        assert path["label"] in ask, ask


def test_ac21_course_notes_name_the_major_that_owns_a_restricted_course():
    """Every course with `majors_only`, looked up from every major that may not take it."""
    courses = all_courses()
    restricted = {c: v["majors_only"] for c, v in courses.items() if v.get("majors_only")}
    assert "ECON 382" in restricted
    bad = []
    for major in MAJORS:
        box = boxes(major)
        for cid, owners in restricted.items():
            res = box.run("get_course", {"course_id": cid})
            if not res.ok:
                continue
            note = res.content.get("majors_note")
            if major in owners:
                continue
            named = [SHORT.get(o, o) for o in owners]
            if not note or not all(n in note for n in named):
                bad.append((major, cid, note))
    assert not bad, bad[:10]
    res = boxes("chemistry").run("get_course", {"course_id": "ECON 382"})
    assert res.content["majors_note"] == "Only students admitted to Economics can take this course."


FORBIDDEN = [r"\bCS\b", r"Computer Science", r"Allen School", r"HCDE", r"Human Centered",
             r"(?i)programming", r"\bCSE 1[24]\d\b", r"Economics", r"Physics B\.S\."]


def sent_for(monkeypatch, major, calls=None, route=None):
    calls = calls or [("get_course", {"course_id": "MATH 124"})]
    claude = SevenClaude(route=route, calls={major: calls})
    use_claude(monkeypatch, claude)
    r = app().post("/ask", json={"question": "q", "major": major})
    assert r.status_code == 200, r.text
    return claude, r.json()


@pytest.mark.parametrize("major", NEW)
def test_ac21_prompts_and_tools_name_no_other_major(monkeypatch, major):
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


def plans_seen(claude):
    out = {}
    for kw in claude.of("gather"):
        last = kw["messages"][-1]["content"]
        if isinstance(last, str):
            continue
        block = next(b for b in last if b["tool_use_id"] == "t0")["content"]
        body = block if block.startswith("{") else block.split("\n", 1)[1]
        out[major_of(kw["system"])] = json.loads(body)["plan"]["degree_name"]
    return out


AT_ONCE = [("biology", "chemistry"), ("math", "physics"), ("chemistry", "cs"),
           ("biology", "hcde"), ("math", "econ"), ("biology", "math")]


@pytest.mark.parametrize("pair", AT_ONCE, ids=["-".join(p) for p in AT_ONCE])
def test_ac21_two_majors_at_once_do_not_mix(monkeypatch, index, pair):
    barrier = threading.Barrier(2, timeout=30)
    claude = SevenClaude()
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
