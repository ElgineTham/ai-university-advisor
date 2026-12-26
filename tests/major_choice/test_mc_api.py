"""Section 2: /majors, the `major` field, /health (AC-1, 2, 3, 15, 18, 19)."""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

from advisor.agent import AgentAnswer
from advisor.planner import load_catalog

from chat_helpers import bot, user
from hcde_helpers import all_courses
from mc_helpers import (AOI_NAME, BOTH, CS_CODES, CS_EXAMPLES, CS_NAMES, CS_PATH, HCDE_CODES,
                        HCDE_EXAMPLES, HCDE_PATH, PLAN_BODY, MajorClaude, areas_of, client,
                        course, lines, mini, raw, use_claude, write)
from sc_helpers import REAL_STARTING_POINTS

KEYS = {"id", "short", "title", "draft", "examples", "advising", "starting_points", "admission",
        "areas"}


def majors(c):
    r = c.get("/majors")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"majors"}
    return r.json()["majors"]


def public(point):
    return {"id": point["id"], "question": point["question"], "default": point["default"],
            "options": [{"course": o["course"], "label": o["label"]} for o in point["options"]]}


# ---------------------------------------------------------------- AC-1

def test_ac1_majors_cs_then_hcde_exactly():
    cs, hcde = majors(client())
    admission = raw(HCDE_PATH)["degree"]["admission"]
    assert cs == {
        "id": "cs", "short": "CS", "title": "Computer Science", "draft": False,
        "examples": CS_EXAMPLES,
        "advising": {"label": "Contact Allen School advising",
                     "url": "https://www.cs.washington.edu/academics/undergraduate/advising/"},
        "starting_points": [public(REAL_STARTING_POINTS[0])],
        "admission": None,
        "areas": [{"code": c, "name": n} for c, n in zip(CS_CODES, CS_NAMES)],
        "foreign_language": 15,
        "sequences": [],  # specs/math-chem-bio.md, section 2
    }
    assert hcde == {
        "id": "hcde", "short": "HCDE", "title": "Human Centered Design & Engineering",
        "draft": True, "examples": HCDE_EXAMPLES,
        "advising": {"label": "Contact HCDE advising",
                     "url": "https://www.hcde.washington.edu/advising"},
        "starting_points": [],
        "admission": {"question": admission["question"], "default": admission["default"],
                      "options": [{"id": p["id"], "label": p["label"]}
                                  for p in admission["paths"]]},
        "areas": areas_of(HCDE_PATH),
        "foreign_language": None,
        "sequences": [],
    }
    assert [a["code"] for a in hcde["areas"]] == HCDE_CODES
    names = {a["code"]: a["name"] for a in hcde["areas"]}
    assert (names["W"], names["AoI"]) == ("Writing", AOI_NAME)
    assert [o["id"] for o in hcde["admission"]["options"]] == ["admitted", "engineering", "other"]
    assert set(cs) == set(hcde) == KEYS | {"foreign_language", "sequences"}


def test_ac1_load_order_is_the_list_order():
    assert [m["id"] for m in majors(client([HCDE_PATH, CS_PATH]))] == ["hcde", "cs"]


def test_ac1_areas_are_the_categories_with_credits_in_data_order(tmp_path):
    data = mini()
    data["gen_ed"] = {"slot_credits": 5, "total_credits": 5, "categories": [
        {"code": "DIV", "name": "Diversity", "credits": 5},
        {"code": "RSN", "name": "Reasoning", "credits": 0},
        {"code": "NSc", "name": "Natural Sciences", "credits": 1}]}
    (only,) = majors(client(write(tmp_path, data)))
    assert only["areas"] == [{"code": "DIV", "name": "Diversity"},
                             {"code": "NSc", "name": "Natural Sciences"}]
    assert (only["id"], only["short"], only["draft"], only["admission"],
            only["starting_points"]) == ("cs", "CS", False, None, [])


@pytest.mark.parametrize("path,mid", [(CS_PATH, "cs"), (HCDE_PATH, "hcde")])
def test_contract_one_path_gives_one_major(path, mid):
    assert [m["id"] for m in majors(client(path))] == [mid]


@pytest.fixture
def reloaded(monkeypatch):
    import advisor.api as api

    def load(env=None):
        if env is None:
            monkeypatch.delenv("ADVISOR_CATALOG", raising=False)
        else:
            monkeypatch.setenv("ADVISOR_CATALOG", str(env))
        return TestClient(importlib.reload(api).app)

    yield load
    monkeypatch.undo()
    importlib.reload(api)


def test_contract_default_app_loads_every_degree_file(reloaded):
    c = reloaded()
    # specs/math-chem-bio.md: seven majors
    seven = ["biology", "chemistry", "cs", "econ", "hcde", "math", "physics"]
    assert [m["id"] for m in majors(c)] == seven
    assert c.get("/health").json()["majors"] == seven


@pytest.mark.parametrize("path,mid", [(CS_PATH, "cs"), (HCDE_PATH, "hcde")])
def test_contract_advisor_catalog_env_limits_to_one_file(reloaded, path, mid):
    c = reloaded(path)
    assert [m["id"] for m in majors(c)] == [mid]
    assert c.get("/health").json()["majors"] == [mid]


# ---------------------------------------------------------------- health and courses

@pytest.mark.parametrize("paths,ids", [(BOTH, ["cs", "hcde"]), ([HCDE_PATH, CS_PATH], ["hcde", "cs"]),
                                       (CS_PATH, ["cs"]), (HCDE_PATH, ["hcde"])],
                         ids=["both", "reversed", "cs", "hcde"])
def test_contract_health_is_exact(paths, ids):
    first = paths[0] if isinstance(paths, list) else paths
    assert client(paths).get("/health").json() == {
        "status": "ok", "degree_name": raw(first)["degree"]["name"],
        "course_count": len(all_courses()), "majors": ids}


def test_contract_courses_need_no_major_and_do_not_change():
    both, one = client(), client(CS_PATH)
    assert both.get("/courses").json() == one.get("/courses").json()
    for cid in ("MATH%20126", "CSE%20143", "HCDE%20310"):
        a, b = both.get(f"/courses/{cid}"), one.get(f"/courses/{cid}")
        assert a.status_code == b.status_code == 200
        assert a.json() == b.json()


# ---------------------------------------------------------------- AC-18

@pytest.mark.parametrize("paths", [BOTH, CS_PATH, HCDE_PATH], ids=["both", "cs", "hcde"])
def test_ac18_starting_points_is_gone(paths):
    c = client(paths)
    assert c.get("/starting-points").status_code == 404
    assert c.get("/starting-points?major=cs").status_code == 404


# ---------------------------------------------------------------- AC-2

def plan(c, **body):
    r = c.post("/plan", json=dict(PLAN_BODY, **body))
    assert r.status_code == 200, r.text
    return r.json()


def planned(body):
    return [x for q in body["plan"]["quarters"] for x in q["courses"]]


@pytest.mark.smoke
def test_ac2_the_same_body_gives_each_degrees_plan():
    both = client()
    cs, hcde = plan(both, major="cs"), plan(both, major="hcde")
    assert cs == plan(client(CS_PATH))
    assert hcde == plan(client(HCDE_PATH))
    assert cs["feasible"] and hcde["feasible"]
    assert cs["plan"]["degree_name"] == load_catalog(CS_PATH).degree_name
    assert hcde["plan"]["degree_name"] == load_catalog(HCDE_PATH).degree_name
    assert cs["plan"]["degree_name"] != hcde["plan"]["degree_name"]
    assert "CSE 332" in planned(cs) and not [x for x in planned(cs) if x.startswith("HCDE")]
    assert "HCDE 302" in planned(hcde) and "CSE 332" not in planned(hcde)
    # asking for one major leaves the other as it was
    assert plan(both, major="cs") == cs


def test_ac2_one_majors_options_are_refused_by_the_other():
    c = client()
    r = c.post("/plan", json=dict(PLAN_BODY, major="hcde",
                                  starting_points={"programming": "CSE 123"}))
    assert r.status_code == 422 and r.json()["error"] == "invalid_input", r.text
    r = c.post("/plan", json=dict(PLAN_BODY, major="cs", admission="engineering"))
    assert r.status_code == 422 and r.json()["error"] == "invalid_input", r.text


# ---------------------------------------------------------------- AC-3 (injected callables)

def answer(q, who):
    return AgentAnswer(question=q, answer=f"from {who}", status="chat", refusal_reason=None,
                       citations=[], sources=[], tool_calls=[], raw=None)


class Recorder:
    def __init__(self, who):
        self.who, self.calls = who, []

    def ask(self, *args):
        self.calls.append(args)
        return answer(args[0], self.who)

    def stream(self, *args):
        self.calls.append(args)
        return iter([{"type": "done", "answer": answer(args[0], self.who)}])


def recorded_app(paths=None):
    ask = {m: Recorder(m) for m in ("cs", "hcde")}
    stream = {m: Recorder(m) for m in ("cs", "hcde")}
    c = client(paths, answerer={m: r.ask for m, r in ask.items()},
               streamer={m: r.stream for m, r in stream.items()})
    return c, ask, stream


HISTORY = [user("hi"), bot("Hello.")]


@pytest.mark.parametrize("mid,other", [("cs", "hcde"), ("hcde", "cs")])
@pytest.mark.parametrize("history", [None, HISTORY], ids=["alone", "history"])
def test_ac3_dicts_reach_only_the_chosen_major(mid, other, history):
    c, ask, stream = recorded_app()
    body = {"question": "q", "major": mid}
    args = ("q",)
    if history:
        body["history"], args = history, ("q", history)
    r = c.post("/ask", json=body)
    assert r.status_code == 200 and r.json()["answer"] == f"from {mid}", r.text
    got = lines(c.post("/ask/stream", json=body))
    assert [x["result"]["answer"] for x in got] == [f"from {mid}"]
    assert ask[mid].calls == [args] and stream[mid].calls == [args]
    assert ask[other].calls == [] and stream[other].calls == []


def test_contract_a_single_callable_serves_every_major():
    ask, stream = Recorder("one"), Recorder("two")
    c = client(answerer=ask.ask, streamer=stream.stream)
    for mid in ("cs", "hcde"):
        assert c.post("/ask", json={"question": mid, "major": mid}).json()["answer"] == "from one"
        assert lines(c.post("/ask/stream", json={"question": mid, "major": mid}))
    assert ask.calls == [("cs",), ("hcde",)] == stream.calls


# ---------------------------------------------------------------- AC-15

def body_for(url, extra):
    return dict(PLAN_BODY if url == "/plan" else {"question": "q"}, **extra)


URLS = ["/plan", "/ask", "/ask/stream"]


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("extra", [{}, {"major": None}], ids=["missing", "null"])
def test_ac15_two_majors_need_one(url, extra):
    c, ask, stream = recorded_app()
    r = c.post(url, json=body_for(url, extra))
    assert r.status_code == 422, r.text
    assert r.json() == {"error": "invalid_input", "message": "major is required"}
    assert all(x.calls == [] for d in (ask, stream) for x in d.values())


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("bad", ["xyz", "", "CS", " cs", "Computer Science", "cs.json"])
def test_ac15_unknown_major_exact_message(url, bad):
    c, ask, stream = recorded_app()
    r = c.post(url, json=body_for(url, {"major": bad}))
    assert r.status_code == 422, r.text
    assert r.json() == {"error": "invalid_input", "message": f"unknown major: {bad!r}"}
    assert all(x.calls == [] for d in (ask, stream) for x in d.values())


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("bad", [5, 0, True, False, ["cs"], {"id": "cs"}], ids=repr)
def test_ac15_a_major_that_is_not_a_string(url, bad):
    c, ask, stream = recorded_app()
    r = c.post(url, json=body_for(url, {"major": bad}))
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "invalid_input"
    assert r.json()["message"].startswith("unknown major: "), r.json()
    assert all(x.calls == [] for d in (ask, stream) for x in d.values())


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("extra", [{}, {"major": "xyz"}], ids=["missing", "unknown"])
def test_ac15_the_default_app_calls_no_claude(url, extra, monkeypatch):
    claude = MajorClaude()
    fake = use_claude(monkeypatch, claude)
    assert client().post(url, json=body_for(url, extra)).status_code == 422
    assert claude.log == [] and fake.built == []


# ---------------------------------------------------------------- AC-19

@pytest.mark.parametrize("path,mid,other", [(CS_PATH, "cs", "hcde"), (HCDE_PATH, "hcde", "cs")])
def test_ac19_one_catalog_needs_no_major_and_accepts_its_id(path, mid, other):
    ask, stream = Recorder("a"), Recorder("s")
    c = client(path, answerer=ask.ask, streamer=stream.stream)
    bodies = [{}, {"major": None}, {"major": mid}]
    plans = [plan(c, **extra) for extra in bodies]
    assert plans[0] == plans[1] == plans[2]
    for extra in bodies:
        assert c.post("/ask", json=dict(question="q", **extra)).status_code == 200
        assert c.post("/ask/stream", json=dict(question="q", **extra)).status_code == 200
    assert len(ask.calls) == len(stream.calls) == 3
    for url in URLS:
        r = c.post(url, json=body_for(url, {"major": other}))
        assert r.status_code == 422
        assert r.json()["message"] == f"unknown major: {other!r}"


def test_ac19_a_one_entry_dict_works(tmp_path):
    path = write(tmp_path, mini(id="zz", short="ZZ"))
    ask = Recorder("zz")
    c = client(path, answerer={"zz": ask.ask})
    for body in ({"question": "q"}, {"question": "q", "major": "zz"}):
        assert c.post("/ask", json=body).json()["answer"] == "from zz"
    assert c.post("/ask", json={"question": "q", "major": "cs"}).status_code == 422
