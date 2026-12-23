"""The evaluation command runs the orchestrator (specs/orchestrator.md, section 4, AC-11)."""
import json
import runpy
import sys

import anthropic
import pytest

from advisor.knowledge.evaluate import FAITHFULNESS_PROMPT
from advisor.knowledge.llm import DEFAULT_MODEL

from agent_helpers import resp, text, write_jsonl
from orch_helpers import Claude, FakeStream, course, done_gathering, patch_anthropic

pytestmark = pytest.mark.filterwarnings("ignore::RuntimeWarning")


def test_ac11_cli_routes_gathers_and_writes_and_the_judge_keeps_its_model(tmp_path, capsys,
                                                                          monkeypatch):
    def judge(kw):
        judged.append(kw)
        return resp(text('{"supported": 1, "total": 1}' if kw["system"] == FAITHFULNESS_PROMPT
                         else '{"score": 5}'))

    judged = []
    claude = Claude(gather=[resp(course()), done_gathering(), judge, judge],
                    write=FakeStream(["CSE 332 needs CSE 311 [1]."]))
    fake = patch_anthropic(monkeypatch, claude)
    monkeypatch.setattr(anthropic, "Anthropic", fake.Anthropic)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    monkeypatch.setenv("ADVISOR_ORCHESTRATOR_MODEL", "env-orch")
    gold = write_jsonl(tmp_path / "g.jsonl", [
        {"id": "f1", "question": "What is CSE 332?", "category": "fact", "relevant": ["c1"],
         "must_mention": ["CSE 311"]}])
    tools = write_jsonl(tmp_path / "t.jsonl", [
        {"id": "t1", "question": "tool question?", "category": "fact", "relevant": [],
         "must_mention": ["x"], "expected_call": {"name": "get_course",
                                                  "input": {"course_id": "CSE 332"}},
         "answer_must_mention": ["CSE 311"]}])
    out = tmp_path / "r.json"
    monkeypatch.setattr(sys, "argv", ["evaluate", "--gold", str(gold), "--tool-gold", str(tools),
                                      "--limit", "1", "--out", str(out)])
    try:
        runpy.run_module("advisor.agent.evaluate", run_name="__main__")
    except SystemExit as e:
        assert e.code in (None, 0), capsys.readouterr().err
    assert claude.kinds()[:4] == ["route", "gather", "gather", "write"]
    assert claude.calls("route")[0]["messages"] == [
        {"role": "user", "content": "What is CSE 332?"}]
    assert claude.calls("route")[0]["model"] == "env-orch"
    assert len(judged) == 2
    assert {kw["model"] for kw in judged} == {DEFAULT_MODEL}
    (item,) = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert item["status"] == "answered" and item["tools_called"] == ["get_course"]
