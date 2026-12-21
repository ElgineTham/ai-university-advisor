"""Evaluation harness: retrieval and generation metrics, plus a CLI."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .answer import answer_question, build_sources
from .errors import EvalError, KnowledgeError

TARGETS = {
    "hit_at_k": 0.90, "mrr": 0.70, "faithfulness": 0.90,
    "answer_relevance": 0.80, "refusal_accuracy": 0.90,
    "false_refusal_rate": 0.10,
}

FAITHFULNESS_PROMPT = """You are grading an answer for faithfulness to its sources.
You get a question, numbered sources, and an answer. Split the answer into its factual claims. Count how many claims are directly supported by the sources.
Reply with exactly one JSON object and nothing else: {"supported": <int>, "total": <int>} where total is the number of claims and 0 <= supported <= total."""

RELEVANCE_PROMPT = """You are grading how well an answer addresses a question.
Score from 1 (does not address the question) to 5 (fully and directly answers it).
Reply with exactly one JSON object and nothing else: {"score": <int>} where score is an integer from 1 to 5."""

_CATEGORIES = ("fact", "prose", "refuse")
_KEYS = {"id", "question", "category", "relevant", "must_mention"}


@dataclass(frozen=True)
class GoldItem:
    id: str
    question: str
    category: str
    relevant: tuple
    must_mention: tuple


def load_gold(path) -> list[GoldItem]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [ln[:-1] if ln.endswith("\r") else ln for ln in f.read().split("\n")]
    except (OSError, UnicodeDecodeError) as e:
        raise EvalError(f"cannot read answer key {path}: {e}") from e
    items: list[GoldItem] = []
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
        missing = sorted(_KEYS - set(obj))
        extra = sorted(set(obj) - _KEYS)
        if missing:
            raise bad(f"missing key(s): {', '.join(missing)}")
        if extra:
            raise bad(f"unexpected key(s): {', '.join(extra)}")
        for k in ("id", "question"):
            if not isinstance(obj[k], str) or not obj[k].strip():
                raise bad(f"{k} must be a non-empty string")
        if obj["id"] in ids:
            raise bad(f"duplicate id: {obj['id']}")
        if obj["category"] not in _CATEGORIES:
            raise bad(f"bad category: {obj['category']!r}")
        for k in ("relevant", "must_mention"):
            v = obj[k]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise bad(f"{k} must be a list of strings")
        if any(not x for x in obj["must_mention"]):
            raise bad("must_mention entries must be non-empty")
        if obj["category"] == "refuse":
            if obj["relevant"]:
                raise bad("refuse items must have empty relevant")
            if obj["must_mention"]:
                raise bad("refuse items must have empty must_mention")
        elif not obj["relevant"]:
            raise bad("fact and prose items need non-empty relevant")
        ids.add(obj["id"])
        items.append(GoldItem(obj["id"], obj["question"], obj["category"],
                              tuple(obj["relevant"]), tuple(obj["must_mention"])))
    if not items:
        raise EvalError("answer key has no items")
    return items


@dataclass
class EvalReport:
    retrieval: dict
    generation: dict | None
    items: list

    def to_dict(self) -> dict:
        return {
            "retrieval": dict(self.retrieval),
            "generation": None if self.generation is None else dict(self.generation),
            "items": [dict(i) for i in self.items],
        }


def _mean(vals):
    return round(sum(vals) / len(vals), 4) if vals else None


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _json_obj(reply):
    try:
        a, b = reply.index("{"), reply.rindex("}")
        obj = json.loads(reply[a:b + 1])
    except (ValueError, AttributeError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None


def _faith_score(reply):
    o = _json_obj(reply)
    if o is None:
        return None
    s, t = o.get("supported"), o.get("total")
    if not (_is_int(s) and _is_int(t)) or not 0 <= s <= t:
        return None
    return 1.0 if t == 0 else s / t


def _rel_score(reply):
    o = _json_obj(reply)
    if o is None:
        return None
    s = o.get("score")
    if not _is_int(s) or not 1 <= s <= 5:
        return None
    return (s - 1) / 4


def evaluate(gold: Sequence[GoldItem], retriever, llm=None, judge=None, k: int = 6) -> EvalReport:
    if not _is_int(k) or k < 1:
        raise ValueError("k must be an int >= 1")
    h1, hk, rec, mrr = [], [], [], []
    refuse_flags, answerable_refused = [], []
    n_answered = 0
    coverage, faith, rel = [], [], []
    judge_errors = 0
    items = []
    for g in gold:
        ans = None
        if llm is None:
            ret = retriever.retrieve(g.question)
        else:
            ans = answer_question(g.question, retriever, llm)
            ret = ans.retrieved
        ids = [r.chunk.id for r in ret][:k]
        first = None
        for pos, i in enumerate(ids, 1):
            if i in g.relevant:
                first = pos
                break
        item = {"id": g.id, "category": g.category, "retrieved": ids,
                "first_relevant_rank": first,
                "refused": None if ans is None else ans.refused,
                "faithfulness": None, "answer_relevance": None,
                "must_mention_coverage": None}
        answerable = g.category != "refuse"
        if answerable:
            h1.append(1.0 if ids and ids[0] in g.relevant else 0.0)
            hk.append(1.0 if first is not None else 0.0)
            rec.append(len(set(g.relevant) & set(ids)) / len(set(g.relevant)))
            mrr.append(1.0 / first if first else 0.0)
        if ans is not None:
            if not answerable:
                refuse_flags.append(ans.refused)
            else:
                answerable_refused.append(ans.refused)
                if not ans.refused:
                    n_answered += 1
                    if g.must_mention:
                        low = ans.answer.lower()
                        c = sum(1 for p in g.must_mention if p.lower() in low) / len(g.must_mention)
                        coverage.append(c)
                        item["must_mention_coverage"] = c
                    if judge is not None:
                        src = build_sources([r.chunk for r in ret])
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
    retrieval = {"k": k, "n": len(h1), "hit_at_1": _mean(h1), "hit_at_k": _mean(hk),
                 "recall_at_k": _mean(rec), "mrr": _mean(mrr)}
    generation = None
    if llm is not None:
        generation = {
            "refusal_accuracy": _mean([1.0 if r else 0.0 for r in refuse_flags]),
            "false_refusal_rate": _mean([1.0 if r else 0.0 for r in answerable_refused]),
            "n_answered": n_answered,
            "must_mention_coverage": _mean(coverage),
            "faithfulness": _mean(faith),
            "answer_relevance": _mean(rel),
            "judge_errors": judge_errors,
        }
    return EvalReport(retrieval, generation, items)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _format(name, value) -> str:
    if name not in TARGETS:
        return f"{name}: {value}"
    target = TARGETS[name]
    op = "<=" if name == "false_refusal_rate" else ">="
    if value is None:
        ok = False
    else:
        ok = value <= target if op == "<=" else value >= target
    return f"{name}: {value} (target {op} {target}, {'PASS' if ok else 'MISS'})"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m advisor.knowledge.evaluate",
                                 description="Evaluate retrieval and answer quality.")
    ap.add_argument("--gold", default="eval/questions.jsonl")
    ap.add_argument("--db", default="data/knowledge/chroma")
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    root = _project_root()
    try:
        from dotenv import load_dotenv

        load_dotenv(root / ".env", override=False)
        from .errors import StoreError
        from .llm import AnthropicLLM
        from .retriever import HybridRetriever
        from .store import ChunkStore

        gold_path = Path(args.gold)
        if not gold_path.is_absolute():
            gold_path = root / gold_path
        db = Path(args.db)
        if not db.is_absolute():
            db = root / db
        gold = load_gold(gold_path)
        if not db.is_dir():
            raise StoreError(f"knowledge base not found: {db}")
        store = ChunkStore(db)
        retriever = HybridRetriever(store)
        llm = judge = None
        if not args.retrieval_only:
            llm = judge = AnthropicLLM()
        report = evaluate(gold, retriever, llm, judge)
    except KnowledgeError as e:
        print(str(e), file=sys.stderr)
        return 1
    d = report.to_dict()
    for name, v in d["retrieval"].items():
        print(_format(name, v))
    if d["generation"] is not None:
        for name, v in d["generation"].items():
            print(_format(name, v))
    if args.out:
        Path(args.out).write_text(json.dumps(d, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
