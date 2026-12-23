"""Shared helpers for tests/tools (spec: specs/advisor-tools.md). No network, no real model."""
import importlib
import json
import sys
from pathlib import Path

from advisor.knowledge.chunks import Chunk

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "data" / "uw_cs_bs.json"
DESCRIPTIONS = ROOT / "data" / "knowledge" / "course_descriptions.json"
TOOL_KEY = ROOT / "eval" / "tool_questions.jsonl"

TOOL_NAMES = ("get_course", "get_unlocks", "make_plan", "search_knowledge")


def load_catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))["courses"]


def load_descriptions():
    return json.loads(DESCRIPTIONS.read_text(encoding="utf-8"))


def expected_unlocks(courses, cid):
    """Independent computation: direct unlocks, sorted by id."""
    return sorted(c for c, v in courses.items()
                  if any(cid in g for g in v["prereqs"]))


def mk(id, text="some text", title=None, source="https://example.edu/page",
       type="prose", course_id=None):
    return Chunk(id=id, text=text, title=title or f"Title {id}", source=source,
                 type=type, degrees=("cs",), course_id=course_id)


def mk_retrieved(chunk, score=0.5, bm25_rank=None, semantic_rank=None):
    from advisor.knowledge.retriever import Retrieved
    return Retrieved(chunk=chunk, score=score, bm25_rank=bm25_rank,
                     semantic_rank=semantic_rank)


def two_retrieved():
    return [
        mk_retrieved(mk("a1", text="Admission is competitive.\nSecond line.",
                        title="Admissions", source="https://example.edu/adm"),
                     score=0.9, bm25_rank=1),
        mk_retrieved(mk("r2", text="CSE 311 is required.", title="Requirements",
                        source="https://example.edu/req", type="requirement"),
                     score=0.4, semantic_rank=2),
    ]


class FakeRetriever:
    def __init__(self, items=None, exc=None):
        self.items = list(items) if items is not None else []
        self.exc = exc
        self.calls = []

    def retrieve(self, query):
        self.calls.append(query)
        if self.exc is not None:
            raise self.exc
        return list(self.items)


def kw_embed(texts):
    out = []
    for t in texts:
        low = t.lower()
        if "logic" in low:
            out.append([1.0, 0.0, 0.0])
        elif "apply" in low or "admission" in low:
            out.append([0.0, 1.0, 0.0])
        else:
            out.append([0.0, 0.0, 1.0])
    return out


def make_store(path, fill=True):
    from advisor.knowledge.store import ChunkStore
    s = ChunkStore(path, embed=kw_embed, embedder_name="fake-v1")
    if fill:
        fill_store(s)
    return s


def fill_store(s):
    s.add([mk("c311", text="CSE 311 logic proofs", title="CSE 311 card",
              type="course_card", course_id="CSE 311"),
           mk("adm", text="Admission apply deadline", title="Admissions")])


def patch_chunkstore(monkeypatch, redirect=None):
    """Wrap ChunkStore so the default retriever uses the fake embedder.

    Returns a list recording every construction (the path asked for), so tests can prove
    the fake was used. With `redirect`, the real store is opened at that path instead of the
    requested one, so a test can observe the default path without touching it.
    """
    importlib.import_module("advisor.tools")  # the package must be imported first
    from advisor.knowledge.store import ChunkStore as Real
    created = []

    def wrapper(path, *args, **kwargs):
        created.append(path)
        return Real(redirect if redirect is not None else path, embed=kw_embed, embedder_name="fake-v1")

    names = ["advisor.knowledge", "advisor.knowledge.store"]
    names += [m for m in list(sys.modules) if m == "advisor.tools" or m.startswith("advisor.tools.")]
    for modname in names:
        mod = importlib.import_module(modname)
        if "ChunkStore" in vars(mod):
            monkeypatch.setattr(mod, "ChunkStore", wrapper)
    kn = importlib.import_module("advisor.knowledge")
    if "ChunkStore" not in vars(kn):
        monkeypatch.setattr(kn, "ChunkStore", wrapper, raising=False)
    return created


def call(tb, name, inp):
    """Run a tool, enforcing the ToolResult invariants that hold for every call (AC-13)."""
    from advisor.tools import ToolResult
    if name == "make_plan" and isinstance(inp, dict) and "total_credits_earned" not in inp:
        # The tool requires the key (specs/total-credits.md); these tests aren't about it.
        inp = dict(inp, total_credits_earned=None)
    before = repr(inp)
    res = tb.run(name, inp)
    assert repr(inp) == before, "input was mutated"
    assert isinstance(res, ToolResult)
    assert isinstance(res.ok, bool)
    assert isinstance(res.content, dict)
    json.dumps(res.content, allow_nan=False)
    if not res.ok:
        assert set(res.content) == {"error", "message"}
        assert isinstance(res.content["message"], str) and res.content["message"]
    return res


def expect_err(res, code):
    assert res.ok is False, res.content
    assert res.content["error"] == code, res.content
    assert set(res.content) == {"error", "message"}
    assert isinstance(res.content["message"], str) and res.content["message"]


MINI_COURSES = {
    "CSE 142": {"title": "Intro I", "credits": 4, "prereqs": [], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
    "CSE 143": {"title": "Intro II", "credits": 5, "prereqs": [["CSE 142"]], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
    "CSE 311": {"title": "Found I", "credits": 4, "prereqs": [["CSE 143"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
}


def mini_data(extra=None):
    import copy
    courses = copy.deepcopy(MINI_COURSES)
    courses.update(copy.deepcopy(extra or {}))
    return {"courses": courses,
            "degree": {"name": "Mini CS",
                       "requirements": [{"type": "all_of", "courses": ["CSE 311"]}]}}


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj), encoding="utf-8")
    return Path(path)


def without_facts(content):
    """A successful make_plan result minus `facts`, `notes` and `options`, which /plan does not
    have (specs/plan-facts.md, specs/credit-logic-in-code.md)."""
    assert "facts" in content and "notes" in content, content
    assert ("options" in content) is (content["feasible"] is False), content
    return {k: v for k, v in content.items() if k not in ("facts", "notes", "options")}


def api_client(catalog=CATALOG):
    from fastapi.testclient import TestClient
    from advisor.api import create_app
    return TestClient(create_app(catalog))
