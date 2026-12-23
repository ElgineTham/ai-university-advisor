"""Agent evaluation: tool choice, arguments, retrieval, refusals, answers."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from advisor.advisor_agent import AdvisorAgent
from advisor.knowledge.errors import EvalError, KnowledgeError
from advisor.knowledge.evaluate import (
    FAITHFULNESS_PROMPT,
    RELEVANCE_PROMPT,
    _faith_score,
    _rel_score,
    load_gold,
)
from advisor.knowledge.llm import AnthropicLLM
from advisor.orchestrator import Orchestrator
from advisor.tools import Toolbox

AGENT_TARGETS = {
    "tool_choice_accuracy": 0.90, "argument_accuracy": 0.90,
    "search_hit_rate": 0.85, "refusal_accuracy": 0.90,
    "false_refusal_rate": 0.10, "faithfulness": 0.90,
    "answer_relevance": 0.80, "avg_tool_calls": 3.0,
}
_MAX_TARGETS = ("false_refusal_rate", "avg_tool_calls")
_TOOL_KEYS = {"id", "question", "category", "relevant", "must_mention",
               "expected_call", "answer_must_mention"}
_EXPECTED_TOOLS = ("get_course", "get_unlocks", "make_plan")


@dataclass(frozen=True)
class ToolGoldItem:
    id: str
    question: str
    category: str
    relevant: tuple
    must_mention: tuple
    expected_call: dict
    answer_must_mention: tuple


def load_tool_gold(path) -> list[ToolGoldItem]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [ln[:-1] if ln.endswith("\r") else ln for ln in f.read().split("\n")]
    except (OSError, UnicodeDecodeError) as e:
        raise EvalError(f"cannot read answer key {path}: {e}") from e
    items: list[ToolGoldItem] = []
    ids = set()
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue

        def bad(msg, n=n):
            return EvalError(f"line {n}: {msg}")

        try:
            obj = json.loads(line)
        except (ValueError, RecursionError) as e:
            raise bad(f"invalid JSON: {e}") from e
        if not isinstance(obj, dict):
            raise bad("item must be a JSON object")
        missing = sorted(_TOOL_KEYS - set(obj))
        extra = sorted(set(obj) - _TOOL_KEYS)
        if missing:
            raise bad(f"missing key(s): {', '.join(missing)}")
        if extra:
            raise bad(f"unexpected key(s): {', '.join(extra)}")
        for k in ("id", "question"):
            if not isinstance(obj[k], str) or not obj[k].strip():
                raise bad(f"{k} must be a non-empty string")
        if obj["id"] in ids:
            raise bad(f"duplicate id: {obj['id']}")
        if obj["category"] != "fact":
            raise bad(f"bad category: {obj['category']!r}")
        for k in ("relevant", "must_mention", "answer_must_mention"):
            v = obj[k]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise bad(f"{k} must be a list of strings")
        if any(not x for x in obj["must_mention"]):
            raise bad("must_mention entries must be non-empty")
        if not obj["answer_must_mention"]:
            raise bad("answer_must_mention must not be empty")
        if any(not x for x in obj["answer_must_mention"]):
            raise bad("answer_must_mention entries must be non-empty")
        ec = obj["expected_call"]
        if not isinstance(ec, dict) or set(ec) != {"name", "input"}:
            raise bad("expected_call must be an object with keys name and input")
        if not isinstance(ec["name"], str) or ec["name"] not in _EXPECTED_TOOLS:
            raise bad(f"bad expected_call name: {ec['name']!r}")
        if not isinstance(ec["input"], dict):
            raise bad("expected_call input must be an object")
        ids.add(obj["id"])
        items.append(ToolGoldItem(
            obj["id"], obj["question"], obj["category"], tuple(obj["relevant"]),
            tuple(obj["must_mention"]), ec, tuple(obj["answer_must_mention"])))
    if not items:
        raise EvalError("answer key has no items")
    return items


@dataclass
class AgentEvalReport:
    tools: dict
    retrieval: dict
    generation: dict
    items: list

    def to_dict(self) -> dict:
        return {"tools": dict(self.tools), "retrieval": dict(self.retrieval),
                "generation": dict(self.generation),
                "items": [dict(i) for i in self.items]}


def _rate(vals):
    return round(sum(vals) / len(vals), 4) if vals else None


def _norm_q(v):
    return v.strip().upper() if isinstance(v, str) else v


def _course_set(v):
    """Normalized set of course ids, or None if v is not a list of str."""
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        return None
    return {_compact_id(x) for x in v}


def _compact_id(v: str) -> str:
    return "".join(v.split()).replace("-", "").upper()


def _starting_choices(v, defaults: dict):
    """Choices with defaults filled in, or None if v is malformed."""
    if v is None:
        v = {}
    if not isinstance(v, dict) or not all(
            isinstance(k, str) and isinstance(x, str) for k, x in v.items()):
        return None
    return {k: _compact_id(x) for k, x in {**defaults, **v}.items()}


def _args_match(item, call, toolbox) -> bool:
    ec = item.expected_call
    if not call.ok:
        return False
    if ec["name"] in ("get_course", "get_unlocks"):
        exp = toolbox.run(ec["name"], ec["input"])
        if not exp.ok:
            return False
        return call.content.get("id") == exp.content.get("id")
    inp = call.input
    if not isinstance(inp, dict):
        return False
    for k in ("start", "graduate_by"):
        if _norm_q(inp.get(k)) != _norm_q(ec["input"].get(k)):
            return False
    for k, v in ec["input"].items():
        if k in ("start", "graduate_by"):
            continue
        if k == "starting_points":
            points = getattr(toolbox, "starting_points", None)
            defaults = ({p["id"]: p["default"] for p in points()}
                        if callable(points) else {})
            want = _starting_choices(v, defaults)
            if want is None or want != _starting_choices(inp.get(k), defaults):
                return False
            continue
        if k not in inp:
            return False
        if k == "completed":
            got = _course_set(inp[k])
            if got is None or got != _course_set(v):
                return False
        elif inp[k] != v:
            return False
    return True


def evaluate_agent(gold: Sequence, tool_gold: Sequence, ask, toolbox,
                   judge=None) -> AgentEvalReport:
    seen = set()
    for g in list(gold) + list(tool_gold):
        if g.id in seen:
            raise EvalError(f"duplicate id across answer keys: {g.id}")
        seen.add(g.id)
    entries = ([(g, "questions") for g in gold]
               + [(g, "tool_questions") for g in tool_gold])
    choice, args, hits, ntools = [], [], [], []
    step_hits = 0
    refuse_no_tools, refuse_ok, false_ref, clarify = [], [], [], []
    coverage, faith, rel = [], [], []
    n_answered = 0
    judge_errors = 0
    items = []
    for g, src_file in entries:
        is_tool = src_file == "tool_questions"
        is_refuse = (not is_tool) and g.category == "refuse"
        ans = ask(g.question)
        names = [c.name for c in ans.tool_calls]
        ntools.append(len(names))
        if ans.refusal_reason == "step_limit":
            step_hits += 1
        item = {"id": g.id, "source_file": src_file, "status": ans.status,
                "refusal_reason": ans.refusal_reason, "tools_called": names,
                "tool_choice_correct": None, "arguments_correct": None,
                "search_hit": None, "must_mention_coverage": None,
                "faithfulness": None, "answer_relevance": None}
        clarify.append(ans.status == "clarify")
        if is_refuse:
            refuse_no_tools.append(not names)
            refuse_ok.append(ans.status == "refused")
        else:
            false_ref.append(ans.status == "refused")
            expected = g.expected_call["name"] if is_tool else "search_knowledge"
            ok = expected in names
            item["tool_choice_correct"] = ok
            choice.append(ok)
            if is_tool and ok:
                a = any(_args_match(g, c, toolbox)
                        for c in ans.tool_calls if c.name == expected)
                item["arguments_correct"] = a
                args.append(a)
            if not is_tool and ok:
                h = any(s.kind == "chunk" and s.id in g.relevant
                        for s in ans.sources)
                item["search_hit"] = h
                hits.append(h)
            if ans.status == "answered":
                n_answered += 1
                phrases = g.answer_must_mention if is_tool else g.must_mention
                if phrases:
                    low = ans.answer.lower()
                    c = sum(1 for p in phrases if p.lower() in low) / len(phrases)
                    coverage.append(c)
                    item["must_mention_coverage"] = c
                if judge is not None:
                    src = "\n\n".join(s.text for s in ans.sources)
                    msg = (f"Question: {g.question}\n\nSources:\n{src}\n\n"
                           f"Answer:\n{ans.answer}")
                    f = _faith_score(judge(FAITHFULNESS_PROMPT, msg))
                    if f is None:
                        judge_errors += 1
                    else:
                        faith.append(f)
                        item["faithfulness"] = f
                    msg2 = f"Question: {g.question}\n\nAnswer:\n{ans.answer}"
                    r = _rel_score(judge(RELEVANCE_PROMPT, msg2))
                    if r is None:
                        judge_errors += 1
                    else:
                        rel.append(r)
                        item["answer_relevance"] = r
        items.append(item)
    tools = {
        "n": len(choice),
        "tool_choice_accuracy": _rate([1.0 if x else 0.0 for x in choice]),
        "argument_accuracy": _rate([1.0 if x else 0.0 for x in args]),
        "avg_tool_calls": _rate(ntools),
        "step_limit_hits": step_hits,
        "refuse_without_tools": _rate([1.0 if x else 0.0 for x in refuse_no_tools]),
    }
    retrieval = {"n": len(hits),
                 "search_hit_rate": _rate([1.0 if x else 0.0 for x in hits])}
    generation = {
        "refusal_accuracy": _rate([1.0 if x else 0.0 for x in refuse_ok]),
        "false_refusal_rate": _rate([1.0 if x else 0.0 for x in false_ref]),
        "clarify_rate": _rate([1.0 if x else 0.0 for x in clarify]),
        "n_answered": n_answered,
        "must_mention_coverage": _rate(coverage),
        "faithfulness": _rate(faith),
        "answer_relevance": _rate(rel),
        "judge_errors": judge_errors,
    }
    return AgentEvalReport(tools, retrieval, generation, items)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _format(name, value) -> str:
    if name not in AGENT_TARGETS:
        return f"{name}: {value}"
    target = AGENT_TARGETS[name]
    op = "<=" if name in _MAX_TARGETS else ">="
    if value is None:
        ok = False
    else:
        ok = value <= target if op == "<=" else value >= target
    return f"{name}: {value} (target {op} {target}, {'PASS' if ok else 'MISS'})"


def _limit(v):
    try:
        n = int(v)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer >= 1")
    if n < 1:
        raise argparse.ArgumentTypeError("must be an integer >= 1")
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m advisor.agent.evaluate",
                                 description="Evaluate the advisor agent.")
    ap.add_argument("--gold", default="eval/questions.jsonl")
    ap.add_argument("--tool-gold", default="eval/tool_questions.jsonl")
    ap.add_argument("--limit", type=_limit, default=None)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    root = _project_root()
    try:
        from dotenv import load_dotenv

        load_dotenv(root / ".env", override=False)

        def resolve(p):
            p = Path(p)
            return p if p.is_absolute() else root / p

        gold = load_gold(resolve(args.gold))
        tool_gold = load_tool_gold(resolve(args.tool_gold))
        if args.limit is not None:
            gold = gold[:args.limit]
            tool_gold = tool_gold[:max(0, args.limit - len(gold))]
        toolbox = Toolbox()
        agent = Orchestrator([AdvisorAgent(toolbox)])
        judge = None if args.no_judge else AnthropicLLM()
        report = evaluate_agent(gold, tool_gold, agent.ask, toolbox, judge)
    except KnowledgeError as e:
        print(str(e), file=sys.stderr)
        return 1
    d = report.to_dict()
    for section in ("tools", "retrieval", "generation"):
        for name, v in d[section].items():
            print(_format(name, v))
    if args.out:
        resolve(args.out).write_text(json.dumps(d, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
