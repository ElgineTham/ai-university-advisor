"""Round-2 gap tests (spec: specs/rag-backend.md). Each test names its AC."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.knowledge.answer import SYSTEM_PROMPT, answer_question
from advisor.knowledge.bm25 import BM25Index
from advisor.knowledge.errors import EvalError
from advisor.knowledge.evaluate import (FAITHFULNESS_PROMPT, RELEVANCE_PROMPT, GoldItem,
                                        evaluate, load_gold)
from advisor.knowledge.fusion import rrf
from advisor.knowledge.llm import AnthropicLLM
from advisor.knowledge.retriever import HybridRetriever

from answering_helpers import (FakeAnthropicClient, FakeJudge, FakeLLM, FakeRetriever, FakeStore,
                               mk, mk_retrieved, patch_everywhere, text_block, three_retrieved,
                               write_catalog)


def gi(id, category="fact", relevant=("r1",), must=(), question=None):
    return GoldItem(id=id, question=question or f"question {id}?", category=category,
                    relevant=tuple(relevant), must_mention=tuple(must))


def ret_items(ids, text="source text"):
    return [mk_retrieved(mk(i, text=f"{text} {i}", title=f"T {i}",
                            source=f"https://example.edu/{i}"), score=1.0 / n, bm25_rank=n)
            for n, i in enumerate(ids, 1)]


def judge_for(faith, rel):
    return FakeJudge(faith=faith, rel=rel, faith_prompt=FAITHFULNESS_PROMPT,
                     rel_prompt=RELEVANCE_PROMPT)


# ------------------------------------------------------------------ 1. BM25 tie-break (AC-2)

def test_ac2_tie_break_by_id_when_inserted_in_reverse_order():
    docs = [("d", "same words"), ("c", "same words"), ("b", "same words"), ("a", "same words")]
    out = BM25Index(docs).search("same", 10)
    assert [i for i, _ in out] == ["a", "b", "c", "d"]
    assert len({s for _, s in out}) == 1


def test_ac2_tie_break_with_k_cap_keeps_smallest_ids():
    docs = [("z", "same"), ("y", "same"), ("x", "same")]
    assert [i for i, _ in BM25Index(docs).search("same", 2)] == ["x", "y"]


# ------------------------------------------------------------------ 2. BM25 over text only (AC-5)

def test_ac5_bm25_uses_chunk_text_not_title():
    a = mk("A", text="completely unrelated words", title="logic logic logic")
    b = mk("B", text="logic proofs", title="Other")
    store = FakeStore([a, b], semantic_ids=["A"])
    out = {r.chunk.id: r for r in HybridRetriever(store).retrieve("logic")}
    assert out["A"].bm25_rank is None
    assert out["A"].semantic_rank == 1
    assert out["B"].bm25_rank == 1


def test_ac5_bm25_ignores_course_id_and_source():
    a = mk("A", text="nothing here", course_id="CSE 311", source="https://example.edu/cse311")
    store = FakeStore([a], semantic_ids=[])
    assert HybridRetriever(store).retrieve("cse311") == []


# ------------------------------------------------------------------ 3. non-text block (AC-9)

def test_ac9_non_text_block_with_text_attribute_is_skipped():
    blocks = [text_block("keep1 "),
              SimpleNamespace(type="thinking", text="SECRET"),
              text_block("keep2"),
              SimpleNamespace(type="tool_use", text="ALSO-NO")]
    llm = AnthropicLLM(model="m", client=FakeAnthropicClient(blocks=blocks))
    assert llm("s", "u") == "keep1 keep2"


# ------------------------------------------------------------------ 4. huge citation (AC-7)

def test_ac7_five_thousand_digit_citation_is_ignored_not_an_error():
    items = three_retrieved()
    reply = "Claim [" + "9" * 5000 + "] and also [1]."
    ans = answer_question("q?", FakeRetriever(items), FakeLLM(reply))
    assert ans.refused is False
    assert ans.refusal_reason is None
    assert ans.citations == [items[0]]
    assert ans.answer == reply.strip()


def test_ac8_only_huge_citation_is_uncited_refusal():
    items = three_retrieved()
    ans = answer_question("q?", FakeRetriever(items), FakeLLM("x [" + "9" * 5000 + "]"))
    assert ans.refused is True and ans.refusal_reason == "uncited"
    assert ans.citations == []


# ------------------------------------------------------------------ 5. SYSTEM_PROMPT (contract)

def test_system_prompt_required_instructions():
    low = SYSTEM_PROMPT.lower()
    assert "REFUSE" in SYSTEM_PROMPT
    assert "[n]" in SYSTEM_PROMPT or "[1]" in SYSTEM_PROMPT
    assert "cite" in low or "citation" in low
    assert "only" in low and "source" in low
    assert any(w in low for w in ("transcript", "gpa", "add code", "adviser", "advisor"))
    assert any(w in low for w in ("make up", "invent", "fabricate"))


def test_system_prompt_mentions_numbered_sources_and_only_from_them():
    low = SYSTEM_PROMPT.lower()
    # "answer only from the sources": 'only' occurs near a 'source' mention
    idx = [i for i in range(len(low)) if low.startswith("only", i)]
    assert any("source" in low[max(0, i - 80): i + 120] for i in idx)


def test_system_prompt_mentions_both_personal_records_and_adviser_actions():
    low = SYSTEM_PROMPT.lower()
    assert any(w in low for w in ("transcript", "gpa", "personal"))
    assert any(w in low for w in ("add code", "petition", "adviser", "advisor"))


# ------------------------------------------------------------------ 6. pathological JSON (AC-19)

DEEP = "[" * 200000


@pytest.fixture
def catalog(tmp_path):
    return write_catalog(tmp_path)


def _assert_422(r):
    assert r.status_code == 422, r.text[:200]
    body = r.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == "invalid_input"
    assert isinstance(body["message"], str) and body["message"].strip()


def test_ac19_ask_deeply_nested_json_is_422(catalog):
    calls = []
    c = TestClient(create_app(catalog, answerer=lambda q: calls.append(q)))
    r = c.post("/ask", content=DEEP, headers={"Content-Type": "application/json"})
    _assert_422(r)
    assert calls == []


def test_ac19_plan_deeply_nested_json_is_422(catalog):
    c = TestClient(create_app(catalog))
    r = c.post("/plan", content=DEEP, headers={"Content-Type": "application/json"})
    _assert_422(r)


def test_ac19_ask_deeply_nested_object_json_is_422(catalog):
    body = '{"question":' + "[" * 200000
    r = TestClient(create_app(catalog, answerer=lambda q: None)).post(
        "/ask", content=body, headers={"Content-Type": "application/json"})
    _assert_422(r)


# ------------------------------------------------------------------ 7. judge parsing (AC-13)

def single(faith, rel):
    gold = [gi("a", "fact", ("d1",))]
    ret = FakeRetriever(by_question={"question a?": ret_items(["d1", "d2"])})
    judge = judge_for(faith, rel)
    return evaluate(gold, ret, llm=FakeLLM("fine [1]"), judge=judge).to_dict()


def test_ac13_json_with_nested_braces_parses_first_to_last_brace():
    rep = single('{"supported": 1, "total": 2, "d": {"a": 1}}', '{"score": 5}')
    assert rep["generation"]["faithfulness"] == 0.5
    assert rep["generation"]["judge_errors"] == 0


def test_ac13_two_json_objects_in_reply_is_a_judge_error():
    rep = single('{"supported":1,"total":2} and {"score":3}', '{"score": 5}')
    assert rep["generation"]["faithfulness"] is None
    assert rep["generation"]["answer_relevance"] == 1.0
    assert rep["generation"]["judge_errors"] == 1


def test_ac13_json_embedded_in_prose_parses():
    rep = single('Here: {"supported": 2, "total": 4} done.', 'ok {"score": 3} ok')
    assert rep["generation"]["faithfulness"] == 0.5
    assert rep["generation"]["answer_relevance"] == 0.5


# ------------------------------------------------------------------ 8. k truncates retrieved (AC-26)

def test_ac26_items_retrieved_has_length_k_when_more_retrieved():
    ids = ["a1", "x2", "x3", "x4", "x5", "x6"]
    gold = [gi("g", "fact", ("a1",))]
    ret = FakeRetriever(by_question={"question g?": ret_items(ids)})
    rep = evaluate(gold, ret, k=2).to_dict()
    assert rep["items"][0]["retrieved"] == ["a1", "x2"]
    assert rep["retrieval"]["k"] == 2


def test_ac26_items_retrieved_truncated_in_llm_mode_too():
    ids = ["a1", "x2", "x3", "x4", "x5", "x6"]
    gold = [gi("g", "fact", ("x4",))]
    ret = FakeRetriever(by_question={"question g?": ret_items(ids)})
    rep = evaluate(gold, ret, llm=FakeLLM("ok [1]"), k=3).to_dict()
    assert rep["items"][0]["retrieved"] == ["a1", "x2", "x3"]
    assert rep["items"][0]["first_relevant_rank"] is None
    assert rep["retrieval"]["hit_at_k"] == 0.0


def test_ac26_k_larger_than_retrieved_keeps_all():
    gold = [gi("g", "fact", ("a1",))]
    ret = FakeRetriever(by_question={"question g?": ret_items(["a1", "x2"])})
    rep = evaluate(gold, ret, k=10).to_dict()
    assert rep["items"][0]["retrieved"] == ["a1", "x2"]


# ------------------------------------------------------------------ 9, 13. load_gold (AC-14 / AC-22)

def rec(**over):
    d = {"id": "q1", "question": "What is covered?", "category": "fact",
         "relevant": ["c1"], "must_mention": ["x"]}
    d.update(over)
    return d


def write_raw(tmp_path, lines, name="gold.jsonl"):
    p = tmp_path / name
    p.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return p


def test_ac14_fact_item_with_empty_must_mention_loads(tmp_path):
    p = write_raw(tmp_path, [json.dumps(rec(must_mention=[]))])
    g = load_gold(p)
    assert len(g) == 1 and g[0].must_mention == () and g[0].relevant == ("c1",)


def test_ac14_prose_item_with_empty_must_mention_loads(tmp_path):
    p = write_raw(tmp_path, [json.dumps(rec(category="prose", must_mention=[]))])
    assert load_gold(p)[0].must_mention == ()


@pytest.mark.parametrize("sep", ["\u2028", "\u2029", "\u0085"])
def test_ac14_raw_unicode_line_separator_inside_string_does_not_split(tmp_path, sep):
    q = f"first{sep}second"
    lines = [json.dumps(rec(id="q1", question=q), ensure_ascii=False),
             json.dumps(rec(id="q2"), ensure_ascii=False)]
    raw = "\n".join(lines) + "\n"
    assert sep in raw  # really raw in the file
    p = tmp_path / "g.jsonl"
    p.write_bytes(raw.encode("utf-8"))
    g = load_gold(p)
    assert [x.id for x in g] == ["q1", "q2"]
    assert g[0].question == q


def test_ac22_physical_line_numbers_after_line_separator(tmp_path):
    lines = [json.dumps(rec(id="q1", question="a\u2028b"), ensure_ascii=False),
             json.dumps(rec(id="q2"), ensure_ascii=False),
             "{not json"]
    p = write_raw(tmp_path, lines)
    with pytest.raises(EvalError) as e:
        load_gold(p)
    assert "line 3" in str(e.value)
    import re
    assert not re.search(r"line (4|5|6)\b", str(e.value))


def test_ac22_physical_line_numbers_with_two_separators_before_bad_line(tmp_path):
    lines = [json.dumps(rec(id="q1", question="a\u2028b\u2029c"), ensure_ascii=False),
             "",
             json.dumps(rec(id="q1"), ensure_ascii=False)]  # duplicate id on physical line 3
    p = write_raw(tmp_path, lines)
    with pytest.raises(EvalError) as e:
        load_gold(p)
    assert "line 3" in str(e.value)


# ------------------------------------------------------------------ 10. rrf de-dup (AC-4)

def test_ac4_repeat_is_removed_before_ranking_b_gets_rank_two():
    out = rrf([["a", "a", "b"]])
    assert [i for i, _ in out] == ["a", "b"]
    assert out[0][1] == pytest.approx(1 / 61, abs=1e-12)
    assert out[1][1] == pytest.approx(1 / 62, abs=1e-12)


def test_ac4_dedup_keeps_first_occurrence_across_longer_list():
    out = dict(rrf([["x", "y", "x", "z", "y"]]))
    assert out["x"] == pytest.approx(1 / 61, abs=1e-12)
    assert out["y"] == pytest.approx(1 / 62, abs=1e-12)
    assert out["z"] == pytest.approx(1 / 63, abs=1e-12)


# ------------------------------------------------------------------ 11. bool rejected (AC-16/17/26)

def test_ac17_retriever_bool_top_n_rejected():
    with pytest.raises(ValueError):
        HybridRetriever(FakeStore([mk("a")], []), top_n=True)


def test_ac17_retriever_bool_k_each_rejected():
    with pytest.raises(ValueError):
        HybridRetriever(FakeStore([mk("a")], []), k_each=True)


def test_ac26_evaluate_bool_k_rejected():
    gold = [gi("g", "fact", ("a1",))]
    ret = FakeRetriever(by_question={"question g?": ret_items(["a1"])})
    with pytest.raises(ValueError):
        evaluate(gold, ret, k=True)
    with pytest.raises(ValueError):
        evaluate(gold, ret, k=False)


# ------------------------------------------------------------------ 12. judge never for refuse items (AC-13)

def test_ac13_judge_not_called_for_refuse_item_even_if_answered_with_citation():
    gold = [gi("r", "refuse", ())]
    ret = FakeRetriever(by_question={"question r?": ret_items(["d1", "d2"])})
    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 5}')
    rep = evaluate(gold, ret, llm=FakeLLM("Sure thing [1]."), judge=judge).to_dict()
    assert len(judge.calls) == 0
    g = rep["generation"]
    assert g["refusal_accuracy"] == 0.0
    assert g["n_answered"] == 0
    assert g["faithfulness"] is None and g["answer_relevance"] is None
    assert g["judge_errors"] == 0
    assert rep["items"][0]["faithfulness"] is None
    assert rep["items"][0]["answer_relevance"] is None


def test_ac13_judge_calls_only_for_answered_fact_prose_in_mixed_gold():
    gold = [gi("f", "fact", ("d1",)), gi("p", "prose", ("d1",)), gi("r", "refuse", ()),
            gi("f2", "fact", ("d1",))]
    ret = FakeRetriever(items=ret_items(["d1", "d2"]))

    def fn(system, user):
        if "question f2?" in user:
            return "REFUSE"
        return "Answer [1]."

    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 5}')
    rep = evaluate(gold, ret, llm=FakeLLM(fn=fn), judge=judge).to_dict()
    assert len(judge.calls) == 4  # f and p answered: 2 each; refuse + refused f2: none
    questions = [u for _, u in judge.calls]
    assert all("question r?" not in u and "question f2?" not in u for u in questions)
    assert rep["generation"]["n_answered"] == 2
    assert rep["generation"]["faithfulness"] == 1.0


# ------------------------------------------------------------------ 15. default answerer success (AC-21)

class FakeKB:
    """Stand-in for ChunkStore. Counts constructions via class attributes set per test."""

    instances = []
    chunks = []

    def __init__(self, *args, **kw):
        self.args = args
        self.kw = kw
        FakeKB.instances.append(self)

    def count(self):
        return len(FakeKB.chunks)

    def all_chunks(self, degree=None):
        return list(FakeKB.chunks)

    def semantic_search(self, query, k, degree=None):
        return [(c.id, 1.0) for c in FakeKB.chunks][:k]


class FakeClaude:
    instances = []
    calls = []

    def __init__(self, *args, **kw):
        FakeClaude.instances.append(self)

    def __call__(self, system, user):
        FakeClaude.calls.append((system, user))
        return "Bananas are yellow [1]."


@pytest.fixture
def default_env(tmp_path, monkeypatch):
    FakeKB.instances = []
    FakeKB.chunks = []
    FakeClaude.instances = []
    FakeClaude.calls = []
    db = tmp_path / "db"
    db.mkdir()
    monkeypatch.setenv("ADVISOR_KB_DB", str(db))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-key-not-real")
    patch_everywhere(monkeypatch, "ChunkStore", FakeKB)
    patch_everywhere(monkeypatch, "AnthropicLLM", FakeClaude)
    return db


def test_ac21_default_answerer_empty_store_is_knowledge_base_unavailable(catalog, default_env):
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "banana?"})
    assert r.status_code == 503
    assert r.json()["error"] == "knowledge_base_unavailable"
    assert set(r.json()) == {"error", "message"}
    assert FakeClaude.calls == []


def test_ac21_default_answerer_success_is_built_once_and_cached(catalog, default_env):
    FakeKB.chunks = [mk("b1", text="Banana facts: bananas are yellow fruit.", title="Fruit",
                        source="https://example.edu/fruit", type="prose"),
                     mk("o1", text="Oranges are orange.", title="Citrus",
                        source="https://example.edu/citrus", type="prose")]
    c = TestClient(create_app(catalog))
    r1 = c.post("/ask", json={"question": "banana?"})
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert set(body) == {"answer", "refused", "citations", "retrieved"}
    assert body["answer"] == "Bananas are yellow [1]."
    assert body["refused"] is False
    assert len(body["citations"]) == 1
    assert body["citations"][0]["id"] in {"b1", "o1"}
    r2 = c.post("/ask", json={"question": "oranges?"})
    assert r2.status_code == 200, r2.text
    assert len(FakeKB.instances) == 1
    assert len(FakeClaude.instances) == 1
    assert len(FakeClaude.calls) == 2
    assert str(default_env) in [str(a) for a in FakeKB.instances[0].args] + \
        [str(v) for v in FakeKB.instances[0].kw.values()]


def test_ac21_default_answerer_goes_through_answer_question_over_hybrid_retriever(catalog, default_env):
    FakeKB.chunks = [mk("b1", text="Banana facts: bananas are yellow fruit.", title="Fruit",
                        source="https://example.edu/fruit", type="prose")]
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "  banana  "})
    assert r.status_code == 200, r.text
    (system, user), = FakeClaude.calls
    assert system == SYSTEM_PROMPT
    assert "Banana facts: bananas are yellow fruit." in user
    assert user.startswith("Question: banana\n\nSources:\n[1] Fruit (https://example.edu/fruit)\n")
    assert r.json()["retrieved"] == [{"id": "b1", "title": "Fruit",
                                      "source": "https://example.edu/fruit", "type": "prose"}]
    assert r.json()["citations"] == [{"id": "b1", "title": "Fruit",
                                      "source": "https://example.edu/fruit"}]
