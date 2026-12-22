"""specs/chat-page.md: the evaluation treats `chat` as neither refused nor answered."""
import json

from advisor.agent import AgentAnswer
from advisor.agent.evaluate import evaluate_agent, load_tool_gold
from advisor.knowledge.evaluate import load_gold
from advisor.tools import Toolbox


def chat(q):
    return AgentAnswer(question=q, answer="Hello alpha.", status="chat", refusal_reason=None,
                       citations=[], sources=[], tool_calls=[], raw="CHAT: Hello alpha.")


def test_contract_eval_chat_is_neither_refused_nor_answered(tmp_path):
    gold = tmp_path / "g.jsonl"
    gold.write_text("".join(json.dumps(r) + "\n" for r in [
        {"id": "f1", "question": "fact?", "category": "fact", "relevant": ["c"],
         "must_mention": ["alpha"]},
        {"id": "r1", "question": "refuse?", "category": "refuse", "relevant": [],
         "must_mention": []}]), encoding="utf-8")
    tool = tmp_path / "t.jsonl"
    tool.write_text(json.dumps(
        {"id": "t1", "question": "tool?", "category": "fact", "relevant": [],
         "must_mention": ["x"], "answer_must_mention": ["alpha"],
         "expected_call": {"name": "get_course", "input": {"course_id": "CSE 332"}}}) + "\n",
        encoding="utf-8")
    judged = []

    def judge(system, prompt):
        judged.append(prompt)
        return '{"score": 5}'

    d = evaluate_agent(load_gold(gold), load_tool_gold(tool), chat, Toolbox(), judge).to_dict()
    g = d["generation"]
    assert g["refusal_accuracy"] == 0.0
    assert g["false_refusal_rate"] == 0.0
    assert g["n_answered"] == 0
    assert g["clarify_rate"] == 0.0
    assert judged == []
    assert [i["status"] for i in d["items"]] == ["chat"] * 3
    assert all(i["must_mention_coverage"] is None for i in d["items"])
