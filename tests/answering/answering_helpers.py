"""Shared helpers for tests/answering (spec: specs/rag-backend.md).

Lives in a uniquely named module so it never clashes with other folders'
conftest.py files. No network, no real LLM, no real embedding model.
"""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

from advisor.knowledge.chunks import Chunk

ROOT = Path(__file__).resolve().parents[2]
REAL_MANIFEST = ROOT / "data" / "knowledge" / "chunks.jsonl"
ANSWER_KEY = ROOT / "eval" / "questions.jsonl"

SRC = "https://example.edu/page"

# Same small catalog idea as tests/api (MINI), copied so this folder is self-contained.
MINI_DATA = {
    "courses": {
        "CSE 142": {"title": "Intro I", "credits": 4, "prereqs": [], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
        "CSE 143": {"title": "Intro II", "credits": 5, "prereqs": [["CSE 142"]], "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True},
        "MATH 124": {"title": "Calc I", "credits": 5, "prereqs": [], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "MATH 125": {"title": "Calc II", "credits": 5, "prereqs": [["MATH 124"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 311": {"title": "Found I", "credits": 4, "prereqs": [["CSE 143"], ["MATH 125"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 332": {"title": "Data Abs", "credits": 4, "prereqs": [["CSE 311"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 344": {"title": "Data Mgmt", "credits": 4, "prereqs": [["CSE 143"]], "offered": ["AU", "WI", "SP"], "offered_verified": True},
        "CSE 421": {"title": "Algos", "credits": 3, "prereqs": [["CSE 332"]], "offered": ["AU"], "offered_verified": False},
    },
    "degree": {
        "name": "Mini CS",
        "requirements": [
            {"type": "all_of", "courses": ["CSE 311", "CSE 332"]},
            {"type": "n_of", "n": 1, "courses": ["CSE 421", "CSE 344"]},
        ],
    },
}


def write_catalog(tmp_path, name="mini.json"):
    p = Path(tmp_path) / name
    p.write_text(json.dumps(copy.deepcopy(MINI_DATA)), encoding="utf-8")
    return p


def mk(id, text="some text", title=None, source=SRC, type="prose",
       degrees=("cs",), course_id=None):
    return Chunk(id=id, text=text, title=title or f"Title {id}", source=source,
                 type=type, degrees=tuple(degrees), course_id=course_id)


def mk_retrieved(chunk, score=0.5, bm25_rank=None, semantic_rank=None):
    from advisor.knowledge.retriever import Retrieved
    return Retrieved(chunk=chunk, score=score, bm25_rank=bm25_rank,
                     semantic_rank=semantic_rank)


def three_retrieved():
    """Three retrieved items with distinct titles/sources/texts."""
    chunks = [
        mk("one", text="CSE 122 text.", title="CSE 122 card",
           source="https://example.edu/a", type="course_card", course_id="CSE 122"),
        mk("two", text="MATH 126 is required.", title="Requirement two",
           source="https://example.edu/b", type="requirement"),
        mk("three", text="Admissions text\nwith two lines.", title="Admissions three",
           source="https://example.edu/c", type="prose"),
    ]
    return [mk_retrieved(c, score=1.0 / (i + 1), bm25_rank=i + 1, semantic_rank=None)
            for i, c in enumerate(chunks)]


def expected_user_message(question, retrieved):
    blocks = "\n\n".join(f"[{i}] {r.chunk.title} ({r.chunk.source})\n{r.chunk.text}"
                         for i, r in enumerate(retrieved, 1))
    return "Question: " + question + "\n\nSources:\n" + blocks


def sources_block(retrieved):
    return "\n\n".join(f"[{i}] {r.chunk.title} ({r.chunk.source})\n{r.chunk.text}"
                       for i, r in enumerate(retrieved, 1))


# ---------------------------------------------------------------- fakes

class FakeRetriever:
    """retrieve(q) returns a fixed list (or per-question list) and records calls."""

    def __init__(self, items=None, by_question=None):
        self.items = list(items) if items is not None else []
        self.by_question = by_question or {}
        self.calls = []

    def retrieve(self, question):
        self.calls.append(question)
        if question in self.by_question:
            return list(self.by_question[question])
        return list(self.items)


class FakeLLM:
    """Callable llm(system, user) -> str. Records every call."""

    def __init__(self, reply="", fn=None):
        self.reply = reply
        self.fn = fn
        self.calls = []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if self.fn is not None:
            return self.fn(system, user)
        return self.reply


class FakeJudge:
    """Judge callable. replies: dict {prompt_constant: reply or list of replies}."""

    def __init__(self, faith="", rel="", faith_prompt=None, rel_prompt=None):
        self.faith = faith
        self.rel = rel
        self.faith_prompt = faith_prompt
        self.rel_prompt = rel_prompt
        self.calls = []
        self._fi = 0
        self._ri = 0

    def __call__(self, system, user):
        self.calls.append((system, user))
        if system == self.faith_prompt:
            r = self.faith
            if isinstance(r, (list, tuple)):
                r = r[min(self._fi, len(r) - 1)]
                self._fi += 1
            return r
        r = self.rel
        if isinstance(r, (list, tuple)):
            r = r[min(self._ri, len(r) - 1)]
            self._ri += 1
        return r


class FakeStore:
    """Duck-typed store: all_chunks(degree) and semantic_search(query, k, degree)."""

    def __init__(self, chunks, semantic_ids=()):
        self.chunks = list(chunks)
        self.semantic_ids = list(semantic_ids)
        self.all_calls = []
        self.sem_calls = []

    def all_chunks(self, degree=None):
        self.all_calls.append(degree)
        return list(self.chunks)

    def semantic_search(self, query, k, degree=None):
        self.sem_calls.append((query, k, degree))
        ids = self.semantic_ids[:k]
        return [(i, 1.0 - 0.01 * n) for n, i in enumerate(ids)]


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def other_block(kind="tool_use"):
    return SimpleNamespace(type=kind, id="x", name="n", input={})


class FakeAnthropicClient:
    """Mimics anthropic.Anthropic: client.messages.create(**kw) -> object with .content."""

    def __init__(self, blocks=None, exc=None):
        self.blocks = blocks if blocks is not None else [text_block("hello")]
        self.exc = exc
        self.calls = []
        outer = self

        class _Messages:
            def create(self_inner, **kw):
                outer.calls.append(kw)
                if outer.exc is not None:
                    raise outer.exc
                return SimpleNamespace(content=list(outer.blocks))

        self.messages = _Messages()


def patch_everywhere(monkeypatch, name, fake):
    """Replace public name `name` (ChunkStore / AnthropicLLM) wherever the code might look it up."""
    import importlib
    for modname in ("advisor.knowledge", "advisor.knowledge.store", "advisor.knowledge.llm",
                    "advisor.knowledge.retriever", "advisor.knowledge.answer",
                    "advisor.knowledge.evaluate", "advisor.api"):
        mod = importlib.import_module(modname)
        if hasattr(mod, name):
            monkeypatch.setattr(mod, name, fake)


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out
