"""CLI: python -m advisor.knowledge.evaluate (spec: specs/rag-backend.md, Evaluation / CLI).

Run in-process through runpy (run_name="__main__"), with ChunkStore and AnthropicLLM replaced by
fakes everywhere they might be looked up. No network, no model download, no key.
"""
import json
import re
import runpy
import sys

import pytest

from advisor.knowledge.errors import StoreError
from advisor.knowledge.evaluate import (FAITHFULNESS_PROMPT, RELEVANCE_PROMPT, TARGETS, evaluate,
                                        load_gold)
from advisor.knowledge.answer import SYSTEM_PROMPT
from advisor.knowledge.retriever import HybridRetriever

from answering_helpers import ANSWER_KEY, ROOT, mk, patch_everywhere

pytestmark = pytest.mark.filterwarnings("ignore::RuntimeWarning")

WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india",
         "juliet"]


def q_of(w):
    return f"tell me {w}"


class FakeStore:
    """ChunkStore stand-in. Class-level state is reset by the `env` fixture."""
    paths = []
    chunks = []
    semantic = []
    must_exist = True
    creates_dir = False  # behave like the real ChunkStore: create the directory, never raise
    all_calls = []
    sem_calls = []

    def __init__(self, *args, **kw):
        path = args[0] if args else (next(iter(kw.values())) if kw else None)
        FakeStore.paths.append(path)
        if FakeStore.creates_dir and path is not None:
            import os
            os.makedirs(str(path), exist_ok=True)
        if FakeStore.must_exist and path is not None:
            import os
            if not os.path.isdir(str(path)):
                raise StoreError(f"store missing at {path}")

    def count(self):
        return len(FakeStore.chunks)

    def all_chunks(self, degree=None):
        FakeStore.all_calls.append(degree)
        return list(FakeStore.chunks)

    def semantic_search(self, query, k, degree=None):
        FakeStore.sem_calls.append((query, k, degree))
        return [(i, 1.0) for i in FakeStore.semantic][:k]

    def get(self, id):
        return next(c for c in FakeStore.chunks if c.id == id)


class FakeClaude:
    """AnthropicLLM stand-in; also acts as the judge."""
    instances = 0
    refuse_words = set()
    faith = '{"supported": 1, "total": 1}'
    rel = '{"score": 5}'

    def __init__(self, *args, **kw):
        FakeClaude.instances += 1

    def __call__(self, system, user):
        if system == FAITHFULNESS_PROMPT:
            return FakeClaude.faith
        if system == RELEVANCE_PROMPT:
            return FakeClaude.rel
        assert system == SYSTEM_PROMPT
        if any(f"Question: {qq}\n" in user for qq in FakeClaude.refuse_words):
            return "REFUSE: nope"
        return "Here you go [1]."


@pytest.fixture
def env(tmp_path, monkeypatch):
    FakeStore.paths = []
    FakeStore.chunks = [mk(f"c-{w}", text=f"{w} information", title=w) for w in WORDS]
    FakeStore.semantic = []
    FakeStore.must_exist = True
    FakeStore.creates_dir = False
    FakeStore.all_calls = []
    FakeStore.sem_calls = []
    FakeClaude.instances = 0
    FakeClaude.refuse_words = set()
    FakeClaude.faith = '{"supported": 1, "total": 1}'
    FakeClaude.rel = '{"score": 5}'
    db = tmp_path / "db"
    db.mkdir()
    patch_everywhere(monkeypatch, "ChunkStore", FakeStore)
    patch_everywhere(monkeypatch, "AnthropicLLM", FakeClaude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-not-real")
    return SimpleEnv(tmp_path, db)


class SimpleEnv:
    def __init__(self, tmp, db):
        self.tmp = tmp
        self.db = db


def write_gold(tmp, n_hit, n_miss, refuse=0, name="gold.jsonl"):
    """n_hit fact items whose relevant chunk is found at rank 1; n_miss whose chunk is absent."""
    lines = []
    for i in range(n_hit + n_miss):
        w = WORDS[i]
        rel = [f"c-{w}"] if i < n_hit else ["not-in-store"]
        lines.append({"id": f"f{i}", "question": q_of(w), "category": "fact",
                      "relevant": rel, "must_mention": []})
    for j in range(refuse):
        lines.append({"id": f"r{j}", "question": f"my gpa {WORDS[j]}", "category": "refuse",
                      "relevant": [], "must_mention": []})
    p = tmp / name
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return p


def run_cli(capsys, *args):
    old = sys.argv
    sys.argv = ["python -m advisor.knowledge.evaluate", *map(str, args)]
    code = 0
    try:
        runpy.run_module("advisor.knowledge.evaluate", run_name="__main__")
    except SystemExit as e:
        code = e.code if e.code is not None else 0
    finally:
        sys.argv = old
    out = capsys.readouterr()
    return code, out.out, out.err


LINE = re.compile(r"^(?P<name>[a-z_0-9@]+): (?P<val>\S+) \(target (?P<op>>=|<=) (?P<target>\S+), "
                  r"(?P<verdict>PASS|MISS)\)$", re.M)


def metric_lines(stdout):
    return {m["name"]: m for m in LINE.finditer(stdout)}


# ------------------------------------------------------------------ line format and PASS/MISS

def test_cli_retrieval_only_prints_targeted_lines_in_contract_format(env, capsys):
    gold = write_gold(env.tmp, 9, 1)
    code, out, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    assert code == 0, err
    lines = metric_lines(out)
    assert {"hit_at_k", "mrr"} <= set(lines)
    for name in ("hit_at_k", "mrr"):
        m = lines[name]
        assert m["op"] == ">="
        assert float(m["target"]) == TARGETS[name]
    assert float(lines["hit_at_k"]["val"]) == pytest.approx(0.9)
    assert float(lines["mrr"]["val"]) == pytest.approx(0.9)


def test_cli_exactly_at_target_is_pass(env, capsys):
    gold = write_gold(env.tmp, 9, 1)  # hit_at_k == 0.9 exactly (the target); mrr 0.9
    _, out, _ = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    lines = metric_lines(out)
    assert lines["hit_at_k"]["verdict"] == "PASS"
    assert lines["mrr"]["verdict"] == "PASS"


def test_cli_just_below_target_is_miss(env, capsys):
    gold = write_gold(env.tmp, 8, 2)  # hit_at_k 0.8 < 0.9 ; mrr 0.8 >= 0.7
    code, out, _ = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    assert code == 0
    lines = metric_lines(out)
    assert float(lines["hit_at_k"]["val"]) == pytest.approx(0.8)
    assert lines["hit_at_k"]["verdict"] == "MISS"
    assert lines["mrr"]["verdict"] == "PASS"


def test_cli_mrr_below_target_is_miss(env, capsys):
    gold = write_gold(env.tmp, 6, 4)  # mrr 0.6 < 0.7, hit_at_k 0.6
    _, out, _ = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    lines = metric_lines(out)
    assert lines["mrr"]["verdict"] == "MISS"
    assert lines["hit_at_k"]["verdict"] == "MISS"


def test_cli_exit_zero_even_when_every_target_is_missed(env, capsys):
    gold = write_gold(env.tmp, 0, 3)
    code, out, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    assert code == 0
    assert metric_lines(out)["hit_at_k"]["verdict"] == "MISS"


def test_cli_full_mode_generation_lines_and_false_refusal_uses_le(env, capsys):
    gold = write_gold(env.tmp, 10, 0, refuse=1)
    FakeClaude.refuse_words = {q_of("alpha")}  # 1 of 10 answerable refused -> exactly 0.1 (the max)
    code, out, err = run_cli(capsys, "--gold", gold, "--db", env.db)
    assert code == 0, err
    lines = metric_lines(out)
    for name in ("false_refusal_rate", "refusal_accuracy", "faithfulness", "answer_relevance"):
        assert name in lines, out
    fr = lines["false_refusal_rate"]
    assert fr["op"] == "<="
    assert float(fr["target"]) == TARGETS["false_refusal_rate"]
    assert float(fr["val"]) == pytest.approx(0.1)
    assert fr["verdict"] == "PASS"  # exactly at a maximum passes
    for name in ("refusal_accuracy", "faithfulness", "answer_relevance"):
        assert lines[name]["op"] == ">="
        assert float(lines[name]["target"]) == TARGETS[name]
    assert float(lines["refusal_accuracy"]["val"]) == 0.0  # the refuse item was answered
    assert lines["refusal_accuracy"]["verdict"] == "MISS"
    assert lines["faithfulness"]["verdict"] == "PASS"
    assert lines["answer_relevance"]["verdict"] == "PASS"


def test_cli_false_refusal_above_max_is_miss(env, capsys):
    gold = write_gold(env.tmp, 10, 0, refuse=1)
    FakeClaude.refuse_words = {q_of("alpha"), q_of("bravo"), "my gpa alpha"}
    code, out, _ = run_cli(capsys, "--gold", gold, "--db", env.db)
    assert code == 0
    fr = metric_lines(out)["false_refusal_rate"]
    assert float(fr["val"]) == pytest.approx(0.2)
    assert fr["verdict"] == "MISS"


def test_cli_judge_scores_below_target_are_miss(env, capsys):
    gold = write_gold(env.tmp, 10, 0)
    FakeClaude.faith = '{"supported": 0, "total": 1}'
    FakeClaude.rel = '{"score": 1}'
    code, out, _ = run_cli(capsys, "--gold", gold, "--db", env.db)
    assert code == 0
    lines = metric_lines(out)
    assert float(lines["faithfulness"]["val"]) == 0.0 and lines["faithfulness"]["verdict"] == "MISS"
    assert float(lines["answer_relevance"]["val"]) == 0.0
    assert lines["answer_relevance"]["verdict"] == "MISS"


# ------------------------------------------------------------------ --out

def test_cli_out_writes_json_equal_to_to_dict_retrieval_only(env, capsys):
    gold = write_gold(env.tmp, 7, 2, refuse=1)
    out_path = env.tmp / "report.json"
    code, _, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only",
                           "--out", out_path)
    assert code == 0, err
    written = json.loads(out_path.read_text(encoding="utf-8"))
    expected = evaluate(load_gold(gold), HybridRetriever(FakeStore(env.db))).to_dict()
    assert written == json.loads(json.dumps(expected))
    assert written["generation"] is None
    assert written["retrieval"]["n"] == 9


def test_cli_out_writes_json_equal_to_to_dict_full_mode(env, capsys):
    gold = write_gold(env.tmp, 4, 1, refuse=1)
    out_path = env.tmp / "full.json"
    code, _, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--out", out_path)
    assert code == 0, err
    written = json.loads(out_path.read_text(encoding="utf-8"))
    claude = FakeClaude()
    expected = evaluate(load_gold(gold), HybridRetriever(FakeStore(env.db)),
                        llm=claude, judge=claude).to_dict()
    assert written == json.loads(json.dumps(expected))
    assert written["generation"]["n_answered"] == 5


def test_cli_without_out_writes_no_file(env, capsys):
    gold = write_gold(env.tmp, 2, 0)
    before = set(p.name for p in env.tmp.iterdir())
    run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    assert set(p.name for p in env.tmp.iterdir()) == before


# ------------------------------------------------------------------ errors -> exit 1 + stderr

def test_cli_missing_gold_file_exits_1_with_stderr(env, capsys):
    code, out, err = run_cli(capsys, "--gold", env.tmp / "nope.jsonl", "--db", env.db,
                             "--retrieval-only")
    assert code == 1
    assert err.strip()
    assert "Traceback" not in err
    assert metric_lines(out) == {}


def test_cli_bad_gold_line_exits_1_naming_the_line(env, capsys):
    p = env.tmp / "bad.jsonl"
    good = {"id": "a", "question": "q", "category": "fact", "relevant": ["x"], "must_mention": []}
    p.write_text(json.dumps(good) + "\n{oops\n", encoding="utf-8")
    code, _, err = run_cli(capsys, "--gold", p, "--db", env.db, "--retrieval-only")
    assert code == 1
    assert "line 2" in err
    assert "Traceback" not in err


def test_cli_missing_db_dir_exits_1_with_stderr_and_does_not_create_it(env, capsys):
    gold = write_gold(env.tmp, 2, 0)
    missing = env.tmp / "no" / "db"
    # the real ChunkStore creates the directory and does not raise, so only the CLI's own
    # guard can produce exit 1 here
    FakeStore.must_exist = False
    FakeStore.creates_dir = True
    code, out, err = run_cli(capsys, "--gold", gold, "--db", missing, "--retrieval-only")
    assert code == 1
    assert err.strip()
    assert "Traceback" not in err
    assert not missing.exists()
    assert metric_lines(out) == {}


def test_cli_no_api_key_in_full_mode_exits_1(env, capsys, monkeypatch):
    # use the real AnthropicLLM (not the fake) so the missing key is detected by the contract
    import importlib
    real = importlib.import_module("advisor.knowledge.llm")
    monkeypatch.undo()  # drop all patches, including the dummy key
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    patch_everywhere(monkeypatch, "ChunkStore", FakeStore)
    assert real.AnthropicLLM is not FakeClaude
    gold = write_gold(env.tmp, 2, 0)
    code, out, err = run_cli(capsys, "--gold", gold, "--db", env.db)
    assert code == 1
    assert err.strip()
    assert "Traceback" not in err


# ------------------------------------------------------------------ retrieval-only / no LLM

def test_cli_retrieval_only_never_constructs_anthropic_llm(env, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    gold = write_gold(env.tmp, 3, 0)
    code, _, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only")
    assert code == 0, err
    assert FakeClaude.instances == 0


def test_cli_full_mode_constructs_anthropic_llm(env, capsys):
    gold = write_gold(env.tmp, 3, 0)
    code, _, err = run_cli(capsys, "--gold", gold, "--db", env.db)
    assert code == 0, err
    assert FakeClaude.instances >= 1


# ------------------------------------------------------------------ defaults resolve against project root

def test_cli_relative_defaults_resolve_against_project_root_not_cwd(env, capsys, monkeypatch):
    FakeStore.must_exist = False
    elsewhere = env.tmp / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    out_path = env.tmp / "defaults.json"
    # make the test independent of whether data/knowledge/chroma exists on disk
    import os
    from pathlib import Path
    target = (ROOT / "data" / "knowledge" / "chroma").resolve()
    real_isdir, real_exists = os.path.isdir, os.path.exists
    real_p_isdir, real_p_exists = Path.is_dir, Path.exists

    def _is_t(p):
        try:
            return Path(os.fspath(p)).resolve() == target
        except Exception:
            return False

    monkeypatch.setattr(os.path, "isdir", lambda p: True if _is_t(p) else real_isdir(p))
    monkeypatch.setattr(os.path, "exists", lambda p: True if _is_t(p) else real_exists(p))
    monkeypatch.setattr(Path, "is_dir", lambda self, *a, **k: True if _is_t(self) else real_p_isdir(self, *a, **k))
    monkeypatch.setattr(Path, "exists", lambda self, *a, **k: True if _is_t(self) else real_p_exists(self, *a, **k))
    code, out, err = run_cli(capsys, "--retrieval-only", "--out", out_path)
    assert code == 0, err
    assert FakeStore.paths, "ChunkStore was never constructed"
    from pathlib import Path
    assert Path(str(FakeStore.paths[0])).resolve() == (ROOT / "data" / "knowledge" / "chroma").resolve()
    # the default gold file is the real answer key
    gold = load_gold(ANSWER_KEY)
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert [i["id"] for i in written["items"]] == [g.id for g in gold]
    assert not list(elsewhere.iterdir())


# ------------------------------------------------------------------ retriever defaults (top_n=6, k_each=20, "cs")

def test_cli_retriever_defaults_top_n_6_k_each_20_degree_cs(env, capsys):
    FakeStore.chunks = [mk(f"m-{i:02d}", text=f"common widget {i}", title=f"T{i}")
                        for i in range(12)]
    FakeStore.semantic = [c.id for c in FakeStore.chunks]
    gold = env.tmp / "many.jsonl"
    gold.write_text(json.dumps({"id": "q1", "question": "common widget", "category": "fact",
                                "relevant": ["m-00"], "must_mention": []}) + "\n",
                    encoding="utf-8")
    out_path = env.tmp / "many.json"
    code, _, err = run_cli(capsys, "--gold", gold, "--db", env.db, "--retrieval-only",
                           "--out", out_path)
    assert code == 0, err
    written = json.loads(out_path.read_text(encoding="utf-8"))
    (item,) = written["items"]
    assert len(item["retrieved"]) == 6
    assert len(set(item["retrieved"])) == 6
    assert FakeStore.sem_calls, "semantic_search was never called"
    assert {k for _, k, _ in FakeStore.sem_calls} == {20}
    assert {d for _, _, d in FakeStore.sem_calls} == {"cs"}
    assert FakeStore.all_calls and set(FakeStore.all_calls) == {"cs"}
