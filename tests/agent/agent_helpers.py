"""Shared helpers for tests/agent (spec: specs/advisor-agent.md).

Fakes only: a scripted Anthropic client, a fake retriever, scripted `ask` answers and judges.
Never touches the network, a real key or an embedding model.
"""
import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from advisor.knowledge.chunks import Chunk

ROOT = Path(__file__).resolve().parents[2]
GOLD_FILE = ROOT / "eval" / "questions.jsonl"
TOOL_GOLD_FILE = ROOT / "eval" / "tool_questions.jsonl"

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


def write_mini_catalog(tmp_path, name="mini.json"):
    p = Path(tmp_path) / name
    p.write_text(json.dumps(copy.deepcopy(MINI_DATA)), encoding="utf-8")
    return p


# ---------------------------------------------------------------- response blocks

def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def thinking(t="hidden reasoning"):
    """A non-text block that still carries a .text attribute (must be ignored)."""
    return SimpleNamespace(type="thinking", thinking=t, text=t, signature="sig")


def redacted_thinking():
    return SimpleNamespace(type="redacted_thinking", data="xxx")


def resp(*blocks):
    return SimpleNamespace(content=list(blocks),
                           stop_reason="tool_use" if any(b.type == "tool_use" for b in blocks)
                           else "end_turn")


# ---------------------------------------------------------------- scripted Anthropic client

class ScriptedClient:
    """client.messages.create(**kw). Records a deep copy of kw at call time (the agent may
    mutate its messages list afterwards). responses: list consumed in order; with repeat=True
    the last one repeats forever. fn(kw, n) overrides, where n is the 0-based call number."""

    def __init__(self, responses=(), repeat=False, fn=None, exc=None, exc_on=None):
        self.responses = list(responses)
        self.repeat = repeat
        self.fn = fn
        self.exc = exc
        self.exc_on = exc_on  # None: raise on every call; int: only on that 0-based call
        self.calls = []
        outer = self

        class _Messages:
            def create(self_inner, **kw):
                n = len(outer.calls)
                outer.calls.append(copy.deepcopy(kw))
                if outer.exc is not None and (outer.exc_on is None or outer.exc_on == n):
                    raise outer.exc
                if outer.fn is not None:
                    return outer.fn(kw, n)
                if n < len(outer.responses):
                    return outer.responses[n]
                if outer.repeat and outer.responses:
                    return outer.responses[-1]
                raise AssertionError(f"unscripted API call #{n + 1}")

        self.messages = _Messages()


# ---------------------------------------------------------------- toolbox helpers

class FakeRetriever:
    def __init__(self, items=(), exc=None):
        self.items = list(items)
        self.exc = exc
        self.calls = []

    def retrieve(self, query):
        self.calls.append(query)
        if self.exc is not None:
            raise self.exc
        return list(self.items)


def mk_chunk(id, text="some text", title=None, source="https://example.edu/page",
             type="prose", course_id=None):
    return Chunk(id=id, text=text, title=title or f"Title {id}", source=source, type=type,
                 degrees=("cs",), course_id=course_id)


def mk_retrieved(chunk, score=0.5, bm25_rank=1, semantic_rank=None):
    from advisor.knowledge.retriever import Retrieved
    return Retrieved(chunk=chunk, score=score, bm25_rank=bm25_rank, semantic_rank=semantic_rank)


def two_chunks():
    return [
        mk_retrieved(mk_chunk("adm-1", text="Admission is competitive.\nSecond line é.",
                              title="Admissions", source="https://example.edu/adm")),
        mk_retrieved(mk_chunk("req-2", text="CSE 311 is required.", title="Requirements",
                              source="https://example.edu/req", type="requirement"), 0.4, None, 2),
    ]


class SpyToolbox:
    """Duck-typed toolbox that wraps a real one and records every run()."""

    def __init__(self, inner):
        self.inner = inner
        self.runs = []

    def schemas(self):
        return self.inner.schemas()

    def run(self, name, input):
        self.runs.append((name, copy.deepcopy(input)))
        return self.inner.run(name, input)


def real_toolbox(**kw):
    from advisor.tools import Toolbox
    return Toolbox(**kw)


def make_agent(responses=None, toolbox=None, client=None, **kw):
    from advisor.agent import Agent
    if client is None:
        client = ScriptedClient(responses or [])
    if toolbox is None:
        toolbox = real_toolbox()
    return Agent(toolbox, client=client, **kw), client


def ask(responses, question="What is CSE 332?", toolbox=None, **kw):
    agent, client = make_agent(responses, toolbox=toolbox, **kw)
    return agent.ask(question), client


def jd(content):
    return json.dumps(content, ensure_ascii=False)


# ---------------------------------------------------------------- fake anthropic.Anthropic

def install_fake_anthropic(monkeypatch, responses=(), repeat=False, fn=None, exc=None):
    """Patch anthropic.Anthropic and every loaded advisor module that exposes an `Anthropic`
    name. Returns a holder with .instances (constructions) and .clients (ScriptedClient list)."""
    import importlib
    import anthropic
    for m in ("advisor.agent", "advisor.api", "advisor.knowledge.llm"):
        importlib.import_module(m)
    holder = SimpleNamespace(instances=[], clients=[], kwargs=[])

    class FakeAnthropic:
        def __init__(self, *a, **kw):
            holder.instances.append(self)
            holder.kwargs.append((a, kw))
            c = ScriptedClient(responses, repeat=repeat, fn=fn, exc=exc)
            holder.clients.append(c)
            self.messages = c.messages

    monkeypatch.setattr(anthropic, "Anthropic", FakeAnthropic)
    for name, mod in list(sys.modules.items()):
        if name.startswith("advisor") and mod is not None and hasattr(mod, "Anthropic"):
            monkeypatch.setattr(mod, "Anthropic", FakeAnthropic)
    holder.calls = lambda: [kw for c in holder.clients for kw in c.calls]
    return holder


def patch_name_everywhere(monkeypatch, name, fake, modules=()):
    """Replace attribute `name` in every loaded advisor module that has it, plus `modules`."""
    import importlib
    for m in modules:
        importlib.import_module(m)
    for modname, mod in list(sys.modules.items()):
        if modname.startswith("advisor") and mod is not None and hasattr(mod, name):
            monkeypatch.setattr(mod, name, fake)


# ---------------------------------------------------------------- AgentAnswer builders

def mk_source(n, kind, id, title, source, text_=None):
    from advisor.agent import Source
    return Source(n=n, kind=kind, id=id, title=title, source=source,
                  text=text_ if text_ is not None else f"[{n}] {title} ({source})\nbody {n}")


def mk_call(name, input, ok=True, content=None):
    from advisor.agent import ToolCall
    return ToolCall(name=name, input=input, ok=ok, content=content if content is not None else {})


def mk_answer(question, answer="answer", status="answered", refusal_reason=None,
              citations=(), sources=(), tool_calls=(), raw="raw"):
    from advisor.agent import AgentAnswer
    return AgentAnswer(question=question, answer=answer, status=status,
                       refusal_reason=refusal_reason, citations=list(citations),
                       sources=list(sources), tool_calls=list(tool_calls), raw=raw)


class ScriptedAsk:
    """ask(question) -> AgentAnswer, from a dict keyed by question. Records the order."""

    def __init__(self, answers):
        self.answers = dict(answers)
        self.questions = []

    def __call__(self, q):
        self.questions.append(q)
        return self.answers[q]


class RecordingJudge:
    """judge(system, user) -> reply. replies is {prompt_constant: list-of-replies-in-order}."""

    def __init__(self, faith, rel, faith_prompt, rel_prompt):
        self.faith = list(faith)
        self.rel = list(rel)
        self.faith_prompt = faith_prompt
        self.rel_prompt = rel_prompt
        self.calls = []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if system == self.faith_prompt:
            return self.faith.pop(0)
        if system == self.rel_prompt:
            return self.rel.pop(0)
        raise AssertionError("judge called with an unknown prompt")


def write_jsonl(path, items):
    Path(path).write_text("\n".join(json.dumps(i) for i in items) + "\n", encoding="utf-8")
    return Path(path)
