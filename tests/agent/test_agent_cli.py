"""CLI: python -m advisor.agent.evaluate (spec: specs/advisor-agent.md, AC-13).

Run in-process through runpy (run_name="__main__"). Orchestrator, AdvisorAgent, Toolbox and
AnthropicLLM are replaced by fakes (specs/orchestrator.md: the command evaluates Orchestrator.ask) in every loaded advisor module that exposes them (the module is re-executed by runpy, so the
fakes are installed where its imports come from). dotenv.load_dotenv is replaced by a recorder so a
real .env can never leak a key. No network, no key, no model download.
"""
import json
import os
import re
import runpy
import sys
from types import SimpleNamespace

import pytest

from advisor.agent.evaluate import AGENT_TARGETS, evaluate_agent, load_tool_gold
from advisor.knowledge.errors import LLMError
from advisor.knowledge.llm import AnthropicLLM as RealAnthropicLLM
from advisor.knowledge.evaluate import FAITHFULNESS_PROMPT, RELEVANCE_PROMPT, load_gold

from agent_helpers import (GOLD_FILE, ROOT, TOOL_GOLD_FILE, mk_answer, mk_call, mk_source,
                           patch_name_everywhere, real_toolbox, write_jsonl)

pytestmark = pytest.mark.filterwarnings("ignore::RuntimeWarning")

LINE = re.compile(r"^(?P<name>[a-z_0-9@]+): (?P<val>\S+)"
                  r"(?: \(target (?P<op><=|>=) (?P<target>\S+), (?P<verdict>PASS|MISS)\))?$", re.M)

RealToolbox = real_toolbox().__class__
REAL_ORCHESTRATOR, REAL_ADVISOR = [], []  # filled by the env fixture


class FakeAdvisor:
    """AdvisorAgent stand-in; records the toolbox it is built over."""
    instances = []
    name = "advisor"
    description = "fake"

    def __init__(self, toolbox=None, *args, **kw):
        FakeAdvisor.instances.append(self)
        self.toolbox = toolbox


class ForbiddenAgent:
    """The old single agent: the command must not use it any more."""

    def __init__(self, *a, **kw):
        raise AssertionError("the evaluation built advisor.agent.Agent")


class FakeOrchestrator:
    """Orchestrator stand-in. behavior(question) -> AgentAnswer; records constructions and
    questions."""
    instances = []
    questions = []
    behavior = None

    def __init__(self, agents=None, *args, **kw):
        FakeOrchestrator.instances.append(self)
        self.agents = agents

    def ask(self, q, history=None):
        assert history is None
        FakeOrchestrator.questions.append(q)
        return FakeOrchestrator.behavior(q)


class FakeToolbox(RealToolbox):
    instances = 0

    def __init__(self, *a, **kw):
        FakeToolbox.instances += 1
        super().__init__(*a, **kw)


class FakeJudgeLLM:
    """AnthropicLLM stand-in, also the judge: callable(system, user)."""
    instances = 0
    faith = '{"supported": 1, "total": 1}'
    rel = '{"score": 5}'
    calls = []
    exc = None  # set to make every judge call raise

    def __init__(self, *a, **kw):
        FakeJudgeLLM.instances += 1

    def __call__(self, system, user):
        FakeJudgeLLM.calls.append((system, user))
        if FakeJudgeLLM.exc is not None:
            raise FakeJudgeLLM.exc
        return FakeJudgeLLM.faith if system == FAITHFULNESS_PROMPT else FakeJudgeLLM.rel


def good_answer(q):
    """Search + hit for everything; refuse questions (containing 'gpa') are refused."""
    if "gpa" in q:
        return mk_answer(q, "refusal", "refused", "llm", [], [], [], "REFUSE")
    src_ = mk_source(1, "chunk", "c1", "T", "https://x/c1")
    return mk_answer(q, f"answer to {q} [1]", "answered", None, [src_], [src_],
                     [mk_call("search_knowledge", {"query": q}, True, {"results": []})])


def tool_answer(q, name="get_course", inp=None, cid="CSE 332"):
    src_ = mk_source(1, "tool", f"{name}:{cid}", "T", None)
    return mk_answer(q, "CSE 311 plan [1]", "answered", None, [src_], [src_],
                     [mk_call(name, inp or {"course_id": "cse332"}, True, {"id": cid})])


@pytest.fixture
def env(tmp_path, monkeypatch):
    FakeOrchestrator.instances, FakeOrchestrator.questions = [], []
    FakeOrchestrator.behavior = staticmethod(good_answer)
    FakeAdvisor.instances = []
    FakeToolbox.instances = 0
    FakeJudgeLLM.instances = 0
    FakeJudgeLLM.calls = []
    FakeJudgeLLM.exc = None
    FakeJudgeLLM.faith = '{"supported": 1, "total": 1}'
    FakeJudgeLLM.rel = '{"score": 5}'
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    dotenv_calls = []
    import dotenv
    monkeypatch.setattr(dotenv, "load_dotenv",
                        lambda *a, **kw: dotenv_calls.append((a, kw)) or False)
    import advisor.agent.evaluate  # noqa: F401  (make sure every module is loaded first)
    import advisor.tools  # noqa: F401
    import advisor.knowledge.llm  # noqa: F401
    from advisor.advisor_agent import AdvisorAgent
    from advisor.orchestrator import Orchestrator
    REAL_ORCHESTRATOR[:], REAL_ADVISOR[:] = [Orchestrator], [AdvisorAgent]
    patch_name_everywhere(monkeypatch, "Orchestrator", FakeOrchestrator, ["advisor.orchestrator"])
    patch_name_everywhere(monkeypatch, "AdvisorAgent", FakeAdvisor, ["advisor.advisor_agent"])
    patch_name_everywhere(monkeypatch, "Agent", ForbiddenAgent, ["advisor.agent"])
    patch_name_everywhere(monkeypatch, "Toolbox", FakeToolbox, ["advisor.tools"])
    patch_name_everywhere(monkeypatch, "AnthropicLLM", FakeJudgeLLM, ["advisor.knowledge.llm"])
    # a fake anthropic.Anthropic too, so nothing can reach the network even if the fakes are bypassed
    import anthropic

    def _no_net(*a, **kw):
        raise AssertionError("real anthropic.Anthropic constructed in a CLI test")

    monkeypatch.setattr(anthropic, "Anthropic", _no_net)
    return SimpleNamespace(tmp=tmp_path, dotenv=dotenv_calls)


def write_inputs(tmp, n_fact=2, n_refuse=1, n_tool=1, name=""):
    gold = [{"id": f"f{i}", "question": f"fact question {i}?", "category": "fact",
             "relevant": ["c1"], "must_mention": []} for i in range(n_fact)]
    gold += [{"id": f"r{i}", "question": f"my gpa {i}?", "category": "refuse", "relevant": [],
              "must_mention": []} for i in range(n_refuse)]
    tools = [{"id": f"t{i}", "question": f"tool question {i}?", "category": "fact", "relevant": [],
              "must_mention": ["x"],
              "expected_call": {"name": "get_course", "input": {"course_id": "CSE 332"}},
              "answer_must_mention": ["CSE 311"]} for i in range(n_tool)]
    g = write_jsonl(tmp / f"gold{name}.jsonl", gold)
    t = write_jsonl(tmp / f"tool{name}.jsonl", tools)
    return g, t


def run_cli(capsys, *args):
    old = sys.argv
    sys.argv = ["python -m advisor.agent.evaluate", *map(str, args)]
    code = 0
    try:
        runpy.run_module("advisor.agent.evaluate", run_name="__main__")
    except SystemExit as e:
        code = e.code if e.code is not None else 0
    finally:
        sys.argv = old
    out = capsys.readouterr()
    return code, out.out, out.err


def lines_of(stdout):
    return {m["name"]: m for m in LINE.finditer(stdout)}


def tool_behavior(q):
    if q.startswith("tool question"):
        return tool_answer(q)
    return good_answer(q)


# ------------------------------------------------------------------ line format and PASS/MISS

def test_ac13_prints_one_line_per_target_metric_with_op_target_and_verdict(env, capsys):
    g, t = write_inputs(env.tmp)
    FakeOrchestrator.behavior = staticmethod(tool_behavior)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t)
    assert code == 0, err
    lines = lines_of(out)
    assert FakeOrchestrator.instances, "the fake Orchestrator was never constructed"
    assert FakeToolbox.instances >= 1, "the fake Toolbox was never constructed"
    assert FakeJudgeLLM.instances >= 1, "the fake judge was never constructed"
    for name, target in AGENT_TARGETS.items():
        assert name in lines, (name, out)
        m = lines[name]
        assert m["op"] == ("<=" if name in ("false_refusal_rate", "avg_tool_calls") else ">=")
        assert float(m["target"]) == target
        assert m["verdict"] in ("PASS", "MISS")
    # all-correct scenario: every target is met
    assert float(lines["tool_choice_accuracy"]["val"]) == 1.0
    assert float(lines["argument_accuracy"]["val"]) == 1.0
    assert float(lines["search_hit_rate"]["val"]) == 1.0
    assert float(lines["refusal_accuracy"]["val"]) == 1.0
    assert float(lines["false_refusal_rate"]["val"]) == 0.0
    assert float(lines["faithfulness"]["val"]) == 1.0
    assert float(lines["answer_relevance"]["val"]) == 1.0
    assert float(lines["avg_tool_calls"]["val"]) == 0.75  # 3 calls over 4 items
    assert all(lines[n]["verdict"] == "PASS" for n in AGENT_TARGETS)


def test_ac13_non_target_metrics_are_printed_without_a_verdict(env, capsys):
    g, t = write_inputs(env.tmp)
    _, out, _ = run_cli(capsys, "--gold", g, "--tool-gold", t)
    lines = lines_of(out)
    for name in ("clarify_rate", "must_mention_coverage", "step_limit_hits", "refuse_without_tools"):
        assert name in lines, (name, out)
        assert lines[name]["verdict"] is None and lines[name]["op"] is None


def test_ac13_exactly_at_a_maximum_target_is_pass_and_just_above_is_miss(env, capsys):
    # false_refusal_rate counts fact and tool items: 1 refusal in 10 = 0.1 (the max) -> PASS
    g, t = write_inputs(env.tmp, n_fact=9, n_refuse=0, n_tool=1)

    def behavior(q):
        if q == "fact question 0?":
            return mk_answer(q, "refusal", "refused", "llm", [], [], [], "REFUSE")
        return tool_behavior(q)

    FakeOrchestrator.behavior = staticmethod(behavior)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert code == 0, err
    m = lines_of(out)["false_refusal_rate"]
    assert float(m["val"]) == pytest.approx(0.1)
    assert m["op"] == "<=" and m["verdict"] == "PASS"

    def behavior2(q):
        if q in ("fact question 0?", "fact question 1?"):
            return mk_answer(q, "refusal", "refused", "llm", [], [], [], "REFUSE")
        return tool_behavior(q)

    FakeOrchestrator.behavior = staticmethod(behavior2)
    FakeOrchestrator.questions = []
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    m = lines_of(out)["false_refusal_rate"]
    assert float(m["val"]) == pytest.approx(0.2)
    assert m["verdict"] == "MISS"


def test_ac13_exactly_at_a_minimum_target_is_pass(env, capsys):
    # refusal_accuracy target 0.90: 9 of 10 refuse items refused -> exactly 0.9 -> PASS
    g, t = write_inputs(env.tmp, n_fact=1, n_refuse=10, n_tool=1)

    def behavior(q):
        if q == "my gpa 0?":
            return mk_answer(q, "answered", "answered", None, [], [], [])
        return tool_behavior(q)

    FakeOrchestrator.behavior = staticmethod(behavior)
    _, out, _ = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    m = lines_of(out)["refusal_accuracy"]
    assert float(m["val"]) == pytest.approx(0.9)
    assert m["op"] == ">=" and m["verdict"] == "PASS"

    def behavior2(q):
        if q in ("my gpa 0?", "my gpa 1?"):
            return mk_answer(q, "answered", "answered", None, [], [], [])
        return tool_behavior(q)

    FakeOrchestrator.behavior = staticmethod(behavior2)
    _, out, _ = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    m = lines_of(out)["refusal_accuracy"]
    assert float(m["val"]) == pytest.approx(0.8)
    assert m["verdict"] == "MISS"


def test_ac13_avg_tool_calls_is_a_maximum(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=1, n_refuse=0, n_tool=1)

    def many(q):
        a = good_answer(q)
        calls = [mk_call("search_knowledge", {"query": q}) for _ in range(4)]
        return mk_answer(q, a.answer, a.status, a.refusal_reason, a.citations, a.sources, calls)

    FakeOrchestrator.behavior = staticmethod(many)
    code, out, _ = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert code == 0
    m = lines_of(out)["avg_tool_calls"]
    assert float(m["val"]) == 4.0
    assert m["op"] == "<=" and m["verdict"] == "MISS"


def test_ac13_exit_zero_even_when_every_target_is_missed(env, capsys):
    g, t = write_inputs(env.tmp)

    def bad(q):
        return mk_answer(q, "refusal", "refused", "uncited", [], [], [], "x")

    FakeOrchestrator.behavior = staticmethod(bad)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t)
    assert code == 0, err
    lines = lines_of(out)
    assert lines["false_refusal_rate"]["verdict"] == "MISS"
    assert lines["tool_choice_accuracy"]["verdict"] == "MISS"


# ------------------------------------------------------------------ --limit

def test_ac13_limit_two_asks_exactly_two_questions_in_order(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=2, n_refuse=1, n_tool=2)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "2", "--no-judge")
    assert code == 0, err
    assert FakeOrchestrator.questions == ["fact question 0?", "fact question 1?"]


def test_ac13_limit_spans_into_tool_gold_in_combined_order(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=2, n_refuse=1, n_tool=2)
    code, _, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "4", "--no-judge")
    assert code == 0, err
    assert FakeOrchestrator.questions == ["fact question 0?", "fact question 1?", "my gpa 0?",
                                   "tool question 0?"]


def test_ac13_limit_one_and_limit_larger_than_total(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=2, n_refuse=0, n_tool=1)
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "1", "--no-judge")
    assert FakeOrchestrator.questions == ["fact question 0?"]
    FakeOrchestrator.questions = []
    code, _, _ = run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "99", "--no-judge")
    assert code == 0
    assert len(FakeOrchestrator.questions) == 3


def test_ac13_no_limit_asks_everything(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=2, n_refuse=1, n_tool=2)
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert len(FakeOrchestrator.questions) == 5


@pytest.mark.parametrize("bad", ["0", "-1", "x", "1.5"])
def test_ac13_invalid_limit_is_rejected_without_asking(env, capsys, bad):
    g, t = write_inputs(env.tmp)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", bad, "--no-judge")
    assert code not in (0, None)
    assert FakeOrchestrator.questions == []


# ------------------------------------------------------------------ --no-judge

def test_ac13_no_judge_never_builds_the_judge(env, capsys):
    g, t = write_inputs(env.tmp)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert code == 0, err
    assert FakeOrchestrator.instances, "the fake Orchestrator was never constructed"
    assert FakeJudgeLLM.instances == 0
    assert FakeJudgeLLM.calls == []


def test_ac13_without_no_judge_the_judge_is_built_and_called(env, capsys):
    g, t = write_inputs(env.tmp, n_fact=1, n_refuse=0, n_tool=1)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "1")
    assert code == 0, err
    assert FakeJudgeLLM.instances >= 1
    assert [c[0] for c in FakeJudgeLLM.calls] == [FAITHFULNESS_PROMPT, RELEVANCE_PROMPT]


def test_ac13_judge_scores_below_target_are_miss(env, capsys):
    g, t = write_inputs(env.tmp)
    FakeJudgeLLM.faith = '{"supported": 0, "total": 1}'
    FakeJudgeLLM.rel = '{"score": 1}'
    code, out, _ = run_cli(capsys, "--gold", g, "--tool-gold", t)
    assert code == 0
    lines = lines_of(out)
    assert float(lines["faithfulness"]["val"]) == 0.0 and lines["faithfulness"]["verdict"] == "MISS"
    assert float(lines["answer_relevance"]["val"]) == 0.0
    assert lines["answer_relevance"]["verdict"] == "MISS"


def test_orchestrator_ac11_runs_one_orchestrator_with_the_advisor_over_the_toolbox(env, capsys):
    g, t = write_inputs(env.tmp)
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert len(FakeOrchestrator.instances) == 1
    assert len(FakeAdvisor.instances) == 1
    assert list(FakeOrchestrator.instances[0].agents) == FakeAdvisor.instances
    assert isinstance(FakeAdvisor.instances[0].toolbox, FakeToolbox)


# ------------------------------------------------------------------ --out

def test_ac13_out_writes_the_report_json(env, capsys):
    g, t = write_inputs(env.tmp)
    out_path = env.tmp / "report.json"
    code, _, err = run_cli(capsys, "--gold", g, "--tool-gold", t, "--out", out_path)
    assert code == 0, err
    written = json.loads(out_path.read_text(encoding="utf-8"))
    judge = FakeJudgeLLM()
    expected = evaluate_agent(load_gold(g), load_tool_gold(t),
                              lambda q: good_answer(q), real_toolbox(), judge).to_dict()
    assert written == json.loads(json.dumps(expected))
    assert [i["id"] for i in written["items"]] == ["f0", "f1", "r0", "t0"]
    assert written["tools"]["n"] == 3


def test_ac13_out_with_limit_and_no_judge(env, capsys):
    g, t = write_inputs(env.tmp)
    out_path = env.tmp / "report2.json"
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--limit", "2", "--no-judge",
            "--out", out_path)
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert [i["id"] for i in written["items"]] == ["f0", "f1"]
    assert written["generation"]["faithfulness"] is None


def test_ac13_without_out_writes_no_file(env, capsys):
    g, t = write_inputs(env.tmp)
    before = {p.name for p in env.tmp.iterdir()}
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert {p.name for p in env.tmp.iterdir()} == before


# ------------------------------------------------------------------ errors -> exit 1 + stderr

def assert_clean_failure(code, out, err):
    assert code == 1
    assert err.strip()
    assert "Traceback" not in err
    assert lines_of(out) == {}


def test_ac13_missing_gold_file_exits_1(env, capsys):
    _, t = write_inputs(env.tmp)
    code, out, err = run_cli(capsys, "--gold", env.tmp / "nope.jsonl", "--tool-gold", t,
                             "--no-judge")
    assert_clean_failure(code, out, err)
    assert FakeOrchestrator.questions == []


def test_ac13_missing_tool_gold_file_exits_1(env, capsys):
    g, _ = write_inputs(env.tmp)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", env.tmp / "nope.jsonl",
                             "--no-judge")
    assert_clean_failure(code, out, err)


def test_ac13_bad_tool_gold_line_exits_1_naming_the_line(env, capsys):
    g, _ = write_inputs(env.tmp)
    bad = env.tmp / "bad.jsonl"
    bad.write_text('{"id": "a"}\n', encoding="utf-8")
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", bad, "--no-judge")
    assert code == 1
    assert "line 1" in err
    assert "Traceback" not in err


def test_ac13_id_shared_between_files_exits_1(env, capsys):
    g, t = write_inputs(env.tmp)
    rows = [json.loads(x) for x in t.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows[0]["id"] = "f0"
    t2 = write_jsonl(env.tmp / "dup.jsonl", rows)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t2, "--no-judge")
    assert_clean_failure(code, out, err)


@pytest.mark.parametrize("extra", [[], ["--no-judge"]])
def test_ac13_no_api_key_exits_1_with_stderr(env, capsys, monkeypatch, extra):
    # use the real Orchestrator / AdvisorAgent / AnthropicLLM: undo the fakes for those only
    from advisor.advisor_agent import AdvisorAgent  # the fakes, at this point
    from advisor.orchestrator import Orchestrator
    assert (Orchestrator, AdvisorAgent) == (FakeOrchestrator, FakeAdvisor)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for modname, mod in list(sys.modules.items()):
        if modname.startswith("advisor") and mod is not None:
            if getattr(mod, "Orchestrator", None) is FakeOrchestrator:
                monkeypatch.setattr(mod, "Orchestrator", REAL_ORCHESTRATOR[0])
            if getattr(mod, "AdvisorAgent", None) is FakeAdvisor:
                monkeypatch.setattr(mod, "AdvisorAgent", REAL_ADVISOR[0])
            if getattr(mod, "AnthropicLLM", None) is FakeJudgeLLM:
                monkeypatch.setattr(mod, "AnthropicLLM", RealAnthropicLLM)
    g, t = write_inputs(env.tmp)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, *extra)
    assert code == 1
    assert err.strip()
    assert "Traceback" not in err
    assert lines_of(out) == {}


@pytest.mark.parametrize("fail_on", ["fact question 0?", "tool question 0?"],
                         ids=["first_item", "last_item"])
@pytest.mark.parametrize("extra", [[], ["--no-judge"]], ids=["judge", "no_judge"])
def test_ac13_llm_error_from_ask_exits_1(env, capsys, fail_on, extra):
    g, t = write_inputs(env.tmp)

    def behavior(q):
        if q == fail_on:
            raise LLMError("agent-api-down")
        return tool_behavior(q)

    FakeOrchestrator.behavior = staticmethod(behavior)
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t, *extra)
    assert fail_on in FakeOrchestrator.questions
    assert_clean_failure(code, out, err)
    assert "agent-api-down" in err


def test_ac13_llm_error_from_judge_exits_1(env, capsys):
    g, t = write_inputs(env.tmp)
    FakeOrchestrator.behavior = staticmethod(tool_behavior)
    FakeJudgeLLM.exc = LLMError("judge-api-down")
    code, out, err = run_cli(capsys, "--gold", g, "--tool-gold", t)
    assert FakeJudgeLLM.calls, "the judge was never called"
    assert_clean_failure(code, out, err)
    assert "judge-api-down" in err


# ------------------------------------------------------------------ defaults and .env

def test_ac13_relative_paths_resolve_against_project_root_not_cwd(env, capsys, monkeypatch):
    elsewhere = env.tmp / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    out_path = env.tmp / "defaults.json"
    code, out, err = run_cli(capsys, "--no-judge", "--out", out_path)
    assert code == 0, err
    gold = load_gold(GOLD_FILE)
    tgold = load_tool_gold(TOOL_GOLD_FILE)
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert [i["id"] for i in written["items"]] == [g.id for g in gold] + [
        (x["id"] if isinstance(x, dict) else x.id) for x in tgold]
    assert len(FakeOrchestrator.questions) == len(gold) + len(tgold)
    assert FakeOrchestrator.questions[0] == gold[0].question
    assert not list(elsewhere.iterdir())


def test_ac13_explicit_relative_paths_resolve_against_project_root(env, capsys, monkeypatch):
    elsewhere = env.tmp / "elsewhere2"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    code, _, err = run_cli(capsys, "--gold", "eval/questions.jsonl",
                           "--tool-gold", "eval/tool_questions.jsonl", "--limit", "1",
                           "--no-judge")
    assert code == 0, err
    assert FakeOrchestrator.questions == [load_gold(GOLD_FILE)[0].question]


def test_ac13_relative_out_and_inputs_from_another_cwd_resolve_against_root(env, capsys,
                                                                           monkeypatch):
    g, t = write_inputs(env.tmp)
    out_path = env.tmp / "r.json"
    rel_g, rel_t, rel_out = (os.path.relpath(p, ROOT) for p in (g, t, out_path))
    assert not os.path.isabs(rel_out)
    # cwd is nested deeper than the leading ".."s, so a path wrongly resolved against the cwd
    # still lands inside tmp_path
    depth = rel_out.split(os.sep).count("..") + 1
    cwd = env.tmp.joinpath("cwd", *["d"] * depth)
    cwd.mkdir(parents=True)
    monkeypatch.chdir(cwd)
    code, _, err = run_cli(capsys, "--gold", rel_g, "--tool-gold", rel_t, "--no-judge",
                           "--out", rel_out)
    assert code == 0, err
    assert out_path.is_file(), "--out was not resolved against the project root"
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert [i["id"] for i in written["items"]] == ["f0", "f1", "r0", "t0"]
    assert [p for p in (env.tmp / "cwd").rglob("*") if p.is_file()] == []


def test_ac13_loads_dotenv_without_override(env, capsys):
    g, t = write_inputs(env.tmp)
    run_cli(capsys, "--gold", g, "--tool-gold", t, "--no-judge")
    assert env.dotenv, "load_dotenv was never called"
    assert all(kw.get("override") is False for _, kw in env.dotenv)
    first_args, first_kw = env.dotenv[0]
    path = first_args[0] if first_args else first_kw.get("dotenv_path")
    if path is not None:
        from pathlib import Path
        assert Path(str(path)) == ROOT / ".env"
