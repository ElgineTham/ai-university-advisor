"""Shared helpers for tests/major_choice (specs/major-choice.md).

`before_*.json` and `cs_queries.json` were recorded from the version before this change. They are
never regenerated from the new code. New `advisor` names are imported inside functions, so each
test fails on its own while they don't exist."""
import copy
import importlib
import json
import threading
from pathlib import Path
from types import SimpleNamespace

from agent_helpers import resp, text, tool_use
from orch_helpers import FakeStream
from real_catalog import REAL_PATH

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CS_PATH = REAL_PATH
HCDE_PATH = REAL_PATH.parent / "hcde.json"
BOTH = [CS_PATH, HCDE_PATH]
# specs/econ-physics.md: every degree file, in the order the default app and the index load them.
# specs/math-chem-bio.md: seven, in the same (alphabetical) order.
ALL_MAJORS = [REAL_PATH.parent / "biology.json", REAL_PATH.parent / "chemistry.json", CS_PATH,
              REAL_PATH.parent / "econ.json", HCDE_PATH, REAL_PATH.parent / "math.json",
              REAL_PATH.parent / "physics.json"]
# specs/econ-physics.md section 5: make_plan's note for a major with a foreign language (CS too).
LANGUAGE_NOTE = ("Say that the degree also needs a foreign language (up to 15 credits, or none "
                 "with enough high school classes), and that the plan doesn't include it.")
DESCRIPTIONS = ROOT / "data" / "knowledge" / "course_descriptions.json"
SOURCES = ROOT / "data" / "knowledge" / "sources"

CS_CODES = ["C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"]
HCDE_CODES = ["C", "W", "A&H", "SSc", "AoI", "DIV"]
CS_NAMES = ["English Composition", "Reasoning", "Additional Writing", "Arts and Humanities",
            "Social Sciences", "Natural Sciences", "Areas of Inquiry (any of A&H, SSc, NSc)",
            "Diversity"]
AOI_NAME = "Additional Arts and Humanities or Social Sciences"
CS_EXAMPLES = [
    "I'm new to programming. Make me a plan from autumn 2026 to spring 2030.",
    "What do I need to take before CSE 332?",
    "How do I apply to the CS major?",
]
HCDE_EXAMPLES = [
    "Make me a plan from autumn 2026 to spring 2030 with 18 credits a quarter.",
    "What do I need to take before HCDE 310?",
    "How do I apply to the HCDE major?",
]
PLAN_BODY = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
PLAN_INPUT = dict(PLAN_BODY, total_credits_earned=None)
# HCDE's make_plan also requires `admission` (specs/hcde-data.md); null would only ask the student.
INPUTS = {"cs": PLAN_INPUT, "hcde": dict(PLAN_INPUT, admission="engineering")}


def recorded(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def draft_note(short):
    return (f"Say that {short} plans are a draft that no {short} adviser has checked yet, "
            "so the student should confirm the plan with an adviser.")


def other_text(short, others):
    return (f"This chat is about {short}. I can also help with {others}: "
            "choose it at the top of the page.")


def alone_text(short):
    return f"I can only help with {short} so far."


def raw(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def majors_mod():
    return importlib.import_module("advisor.majors")


MAJOR_EXTRA_FIELDS = {"area_names",  # section 3, "Gen-ed names"
                      # specs/econ-physics.md
                      "foreign_language", "starting_questions", "example_course",
                      # specs/math-chem-bio.md
                      "sequence_questions"}


def areas_of(path):
    """`areas` as GET /majors should give it, read from the degree file."""
    return [{"code": c["code"], "name": c["name"]} for c in raw(path)["gen_ed"]["categories"]
            if c["credits"] > 0]


def load_major_of(path):
    from advisor.catalog_files import read_catalog

    return majors_mod().load_major(read_catalog(path))


# ---------------------------------------------------------------- made-up catalogs

def course(prereqs=(), offered=("AU", "WI", "SP", "SU"), **extra):
    return {"title": "T", "credits": 5, "prereqs": [list(g) for g in prereqs],
            "offered": list(offered), "offered_verified": True, "gen_ed": [],
            "source": "https://www.washington.edu/x", **extra}


def mini(courses=None, required=("A 101",), **degree):
    courses = courses or {"A 101": course()}
    return {"courses": copy.deepcopy(courses),
            "degree": {"name": "Mini", "requirements": [
                {"type": "all_of", "name": "Core", "courses": list(required)}], **degree}}


def write(tmp_path, data, name="cat.json"):
    path = Path(tmp_path) / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def client(catalog=None, **kw):
    from fastapi.testclient import TestClient

    from advisor.api import create_app

    return TestClient(create_app(BOTH if catalog is None else catalog, **kw))


def lines(r):
    assert r.status_code == 200, r.text
    return [json.loads(x) for x in r.text.splitlines()]


# ---------------------------------------------------------------- a fake Claude that knows the major

def major_of(system):
    """Which major a call was made for, from its system prompt."""
    system = system if isinstance(system, str) else json.dumps(system)
    if "HCDE" in system:  # no CS prompt names HCDE: the CS constants are unchanged
        return "hcde"
    assert "CS" in system.replace("CSE", ""), ("a system prompt that names no major", system)
    return "cs"


class MajorClaude:
    """Thread-safe fake for every major's agent and orchestrator.

    route: the text of the routing reply, or None to hand off.
    calls: the tool calls of the first gathering round.
    gate: called once per question, in the first gathering round (to overlap two requests).
    """

    def __init__(self, route=None, calls=None, gate=None):
        self.route, self.gate = route, gate
        self.calls = calls if calls is not None else [
            ("make_plan", PLAN_INPUT),
            ("search_knowledge", {"query": "admission requirements advising"}),
            ("get_unlocks", {"course_id": "MATH 126"}),
        ]
        self.log = []  # (kind, kwargs)
        self.lock = threading.Lock()
        self.messages = SimpleNamespace(create=self._create, stream=self._stream)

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
            mine = INPUTS[major_of(kw["system"])]
            return resp(*[tool_use(f"t{i}", n, copy.deepcopy(mine if a is PLAN_INPUT else a))
                          for i, (n, a) in enumerate(self.calls)])
        return resp(text("DONE"))

    def _stream(self, **kw):
        self._record("write", kw)
        return FakeStream([f"Reply for {major_of(kw['system'])} [1]."])

    def of(self, kind):
        return [kw for k, kw in self.log if k == kind]

    def tool_results(self):
        """[(major, {tool name: content})] for every conversation that ran tools."""
        out = []
        for kw in self.of("gather"):
            last = kw["messages"][-1]["content"]
            if isinstance(last, str):
                continue
            # a tool source is one header line, "[n] title", then the result as JSON; a search
            # result is text, so it is left as it is
            blocks = {}
            for b in last:
                body = b["content"].split("\n", 1)[-1]
                blocks[b["tool_use_id"]] = json.loads(body) if body.startswith("{") else (
                    json.loads(b["content"]) if b["content"].startswith("{") else body)
            out.append((major_of(kw["system"]),
                        {n: blocks[f"t{i}"] for i, (n, _) in enumerate(self.calls)}))
        return out


def use_claude(monkeypatch, claude):
    """Make the default app build its agents and orchestrators on `claude`."""
    from orch_helpers import patch_anthropic

    fake = patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    return fake


def spy_tools(monkeypatch):
    """Record every Toolbox.run as (major id, name)."""
    from advisor.tools import Toolbox

    runs, real = [], Toolbox.run

    def run(self, name, input):
        runs.append((self.major.id, name))
        return real(self, name, input)

    monkeypatch.setattr(Toolbox, "run", run)
    return runs


# ---------------------------------------------------------------- index

def fake_store(monkeypatch, db, embed, name):
    """Every ChunkStore the code opens is the one at `db`, with the fake embedder."""
    importlib.import_module("advisor.tools")
    kn = importlib.import_module("advisor.knowledge")
    store = importlib.import_module("advisor.knowledge.store")
    real = store.ChunkStore

    def wrapper(path, *a, **k):
        return real(db, embed=embed, embedder_name=name)

    import sys
    for modname in list(sys.modules):
        if modname == "advisor" or modname.startswith("advisor."):
            if vars(sys.modules[modname]).get("ChunkStore") is real:
                monkeypatch.setattr(sys.modules[modname], "ChunkStore", wrapper)
    monkeypatch.setattr(kn, "ChunkStore", wrapper, raising=False)


def manifest_rows(path):
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines()]
