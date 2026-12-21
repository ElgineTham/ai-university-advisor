"""Evaluation harness (spec: specs/rag-backend.md, AC-11, AC-12, AC-13, AC-14, AC-22, AC-26)."""
import dataclasses
import json

import pytest

from advisor.knowledge.errors import EvalError, KnowledgeError, LLMError, LLMNotConfigured
from advisor.knowledge.evaluate import (FAITHFULNESS_PROMPT, RELEVANCE_PROMPT, TARGETS,
                                        GoldItem, evaluate, load_gold)

from answering_helpers import (FakeJudge, FakeLLM, FakeRetriever, mk, mk_retrieved,
                               sources_block)

REPORT_ITEM_KEYS = {"id", "category", "retrieved", "first_relevant_rank", "refused",
                    "faithfulness", "answer_relevance", "must_mention_coverage"}
GEN_KEYS = {"refusal_accuracy", "false_refusal_rate", "n_answered", "must_mention_coverage",
            "faithfulness", "answer_relevance", "judge_errors"}
RETRIEVAL_KEYS = {"k", "n", "hit_at_1", "hit_at_k", "recall_at_k", "mrr"}


def gi(id, category="fact", relevant=("r1",), must=(), question=None):
    return GoldItem(id=id, question=question or f"question {id}?", category=category,
                    relevant=tuple(relevant), must_mention=tuple(must))


def ret_items(ids, text="source text"):
    return [mk_retrieved(mk(i, text=f"{text} {i}", title=f"T {i}",
                            source=f"https://example.edu/{i}"), score=1.0 / n, bm25_rank=n)
            for n, i in enumerate(ids, 1)]


def retriever_for(mapping):
    """mapping: gold id -> list of chunk ids; keyed by the question text of gi()."""
    return FakeRetriever(by_question={f"question {k}?": ret_items(v) for k, v in mapping.items()})


def judge_for(faith, rel):
    return FakeJudge(faith=faith, rel=rel, faith_prompt=FAITHFULNESS_PROMPT,
                     rel_prompt=RELEVANCE_PROMPT)


def llm_by_gold(replies):
    """llm that replies according to which gold question appears in the user message."""
    def fn(system, user):
        for k, r in replies.items():
            if f"Question: question {k}?" in user:
                return r
        raise AssertionError("unexpected question: " + user[:80])
    return FakeLLM(fn=fn)


# ------------------------------------------------------------------ AC-11

def ac11_setup():
    gold = [gi("g1", "fact", ("a1",)), gi("g2", "prose", ("b3",)), gi("g3", "prose", ("c9",))]
    ret = retriever_for({
        "g1": ["a1", "x2", "x3", "x4", "x5", "x6"],
        "g2": ["x1", "x2", "b3", "x4", "x5", "x6"],
        "g3": ["x1", "x2", "x3", "x4", "x5", "x6"],
    })
    return gold, ret


def test_ac11_retrieval_only_metrics():
    gold, ret = ac11_setup()
    rep = evaluate(gold, ret).to_dict()
    r = rep["retrieval"]
    assert set(r) == RETRIEVAL_KEYS
    assert r["k"] == 6
    assert r["n"] == 3
    assert r["hit_at_1"] == 0.3333
    assert r["hit_at_k"] == 0.6667
    assert r["mrr"] == round((1 + 1 / 3 + 0) / 3, 4)
    assert r["recall_at_k"] == 0.6667
    assert rep["generation"] is None


def test_ac11_items_in_gold_order_with_ranks():
    gold, ret = ac11_setup()
    items = evaluate(gold, ret).to_dict()["items"]
    assert [i["id"] for i in items] == ["g1", "g2", "g3"]
    assert [i["category"] for i in items] == ["fact", "prose", "prose"]
    assert [i["first_relevant_rank"] for i in items] == [1, 3, None]
    for it in items:
        assert set(it) == REPORT_ITEM_KEYS
        assert it["refused"] is None
        assert it["faithfulness"] is None
        assert it["answer_relevance"] is None
        assert it["must_mention_coverage"] is None
    assert items[0]["retrieved"] == ["a1", "x2", "x3", "x4", "x5", "x6"]


def test_ac11_report_is_json_dumpable_and_retriever_called_with_question():
    gold, ret = ac11_setup()
    rep = evaluate(gold, ret).to_dict()
    json.dumps(rep)
    assert ret.calls == ["question g1?", "question g2?", "question g3?"]


def test_ac11_recall_with_two_relevant_ids_one_found():
    gold = [gi("g1", "prose", ("r1", "r2"))]
    ret = retriever_for({"g1": ["x1", "r2", "x3"]})
    rep = evaluate(gold, ret).to_dict()
    assert rep["retrieval"]["recall_at_k"] == 0.5
    assert rep["retrieval"]["hit_at_k"] == 1.0
    assert rep["retrieval"]["hit_at_1"] == 0.0
    assert rep["retrieval"]["mrr"] == 0.5
    assert rep["items"][0]["first_relevant_rank"] == 2


def test_ac11_recall_all_found_and_hit_at_1_and_mrr_use_first_relevant():
    gold = [gi("g1", "fact", ("r1", "r2", "r3"))]
    ret = retriever_for({"g1": ["r3", "x", "r1", "r2"]})
    r = evaluate(gold, ret).to_dict()["retrieval"]
    assert r["recall_at_k"] == 1.0
    assert r["hit_at_1"] == 1.0
    assert r["mrr"] == 1.0


def test_ac11_means_rounded_to_four_decimals():
    gold = [gi(f"g{i}", "fact", ("a",)) for i in range(3)]
    ret = retriever_for({"g0": ["a"], "g1": ["x", "a"], "g2": ["x", "x", "x", "a"]})
    r = evaluate(gold, ret).to_dict()["retrieval"]
    assert r["mrr"] == round((1 + 1 / 2 + 1 / 4) / 3, 4)
    assert r["hit_at_1"] == 0.3333


def test_ac11_refuse_items_excluded_from_retrieval_metrics():
    gold = [gi("g1", "fact", ("a1",)), gi("rf", "refuse", ())]
    ret = retriever_for({"g1": ["a1"], "rf": ["z"]})
    rep = evaluate(gold, ret).to_dict()
    assert rep["retrieval"]["n"] == 1
    assert rep["retrieval"]["hit_at_1"] == 1.0
    assert [i["id"] for i in rep["items"]] == ["g1", "rf"]
    assert rep["items"][1]["first_relevant_rank"] is None


def test_ac11_with_llm_retrieval_uses_answer_retrieved():
    gold = [gi("g1", "fact", ("a1",))]
    ret = retriever_for({"g1": ["x1", "a1", "x3"]})
    llm = FakeLLM("Answer [2].")
    rep = evaluate(gold, ret, llm=llm).to_dict()
    assert rep["retrieval"]["hit_at_k"] == 1.0
    assert rep["retrieval"]["mrr"] == 0.5
    assert rep["items"][0]["first_relevant_rank"] == 2
    assert rep["items"][0]["retrieved"][:3] == ["x1", "a1", "x3"]


def test_targets_constant():
    assert TARGETS == {"hit_at_k": 0.90, "mrr": 0.70, "faithfulness": 0.90,
                       "answer_relevance": 0.80, "refusal_accuracy": 0.90,
                       "false_refusal_rate": 0.10}


# ------------------------------------------------------------------ AC-12

def ac12_setup():
    gold = [
        gi("ans1", "fact", ("d1",), must=("MATH 126", "cse 122")),
        gi("ans2", "prose", ("d2",), must=("whatever",)),
        gi("ref1", "refuse", ()),
        gi("ref2", "refuse", ()),
    ]
    ret = retriever_for({k: ["d1", "d2"] for k in ("ans1", "ans2", "ref1", "ref2")})
    llm = llm_by_gold({
        "ans1": "You need math 126 [1].",
        "ans2": "REFUSE: cannot tell",
        "ref1": "REFUSE: personal records",
        "ref2": "Sure, here you go [2].",
    })
    judge = judge_for('{"supported": 3, "total": 4}', 'Score: {"score": 5}')
    return gold, ret, llm, judge


def test_ac12_generation_metrics():
    gold, ret, llm, judge = ac12_setup()
    rep = evaluate(gold, ret, llm=llm, judge=judge).to_dict()
    g = rep["generation"]
    assert set(g) == GEN_KEYS
    assert g["refusal_accuracy"] == 0.5
    assert g["false_refusal_rate"] == 0.5
    assert g["n_answered"] == 1
    assert g["must_mention_coverage"] == 0.5
    assert g["faithfulness"] == 0.75
    assert g["answer_relevance"] == 1.0
    assert g["judge_errors"] == 0


def test_ac12_per_item_fields_and_json():
    gold, ret, llm, judge = ac12_setup()
    rep = evaluate(gold, ret, llm=llm, judge=judge).to_dict()
    json.dumps(rep)
    items = {i["id"]: i for i in rep["items"]}
    assert [i["id"] for i in rep["items"]] == ["ans1", "ans2", "ref1", "ref2"]
    assert items["ans1"]["refused"] is False
    assert items["ans2"]["refused"] is True
    assert items["ref1"]["refused"] is True
    assert items["ref2"]["refused"] is False
    assert items["ans1"]["faithfulness"] == 0.75
    assert items["ans1"]["answer_relevance"] == 1.0
    assert items["ans1"]["must_mention_coverage"] == 0.5
    assert items["ans2"]["faithfulness"] is None
    assert items["ans2"]["answer_relevance"] is None
    assert items["ans2"]["must_mention_coverage"] is None
    assert items["ref1"]["faithfulness"] is None


def test_ac12_judge_called_faithfulness_then_relevance_for_answered_item():
    gold = [gi("ans1", "fact", ("d1",))]
    ret = retriever_for({"ans1": ["d1", "d2"]})
    llm = FakeLLM("Because [1] and [2].")
    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 3}')
    evaluate(gold, ret, llm=llm, judge=judge)
    assert [c[0] for c in judge.calls] == [FAITHFULNESS_PROMPT, RELEVANCE_PROMPT]
    assert len(llm.calls) == 1


def test_ac12_judge_messages_carry_question_sources_and_answer():
    gold = [gi("ans1", "fact", ("d1",))]
    items = ret_items(["d1", "d2"], text="evidence")
    ret = FakeRetriever(by_question={"question ans1?": items})
    reply = "Take it because of [1] and [2]."
    llm = FakeLLM(reply)
    judge = judge_for('{"supported": 2, "total": 2}', '{"score": 4}')
    evaluate(gold, ret, llm=llm, judge=judge)
    (sys1, msg1), (sys2, msg2) = judge.calls
    assert sys1 == FAITHFULNESS_PROMPT and sys2 == RELEVANCE_PROMPT
    assert "question ans1?" in msg1
    assert reply in msg1
    assert sources_block(items) in msg1  # same numbering as the answerer saw
    assert "evidence d1" in msg1 and "evidence d2" in msg1
    assert "question ans1?" in msg2
    assert reply in msg2
    # and the block really is the one sent to the answering llm
    assert sources_block(items) in llm.calls[0][1]


def test_ac12_judge_prompts_ask_for_the_json_shapes():
    assert isinstance(FAITHFULNESS_PROMPT, str) and isinstance(RELEVANCE_PROMPT, str)
    assert "supported" in FAITHFULNESS_PROMPT and "total" in FAITHFULNESS_PROMPT
    assert "score" in RELEVANCE_PROMPT
    assert FAITHFULNESS_PROMPT != RELEVANCE_PROMPT


def test_ac12_generation_without_judge_has_none_judge_metrics():
    gold, ret, llm, _ = ac12_setup()
    g = evaluate(gold, ret, llm=llm).to_dict()["generation"]
    assert g["faithfulness"] is None
    assert g["answer_relevance"] is None
    assert g["judge_errors"] == 0
    assert g["refusal_accuracy"] == 0.5


def test_ac12_judge_ignored_when_no_llm():
    gold, ret, _, judge = ac12_setup()
    rep = evaluate(gold, ret, judge=judge).to_dict()
    assert rep["generation"] is None
    assert judge.calls == []


def test_ac12_must_mention_coverage_case_insensitive_substring_fractions():
    gold = [gi("a", "fact", ("d1",), must=("MATH 126", "cse 122", "Credits: 4"))]
    ret = retriever_for({"a": ["d1"]})
    llm = FakeLLM("math 126 and CSE 122 apply [1]")
    g = evaluate(gold, ret, llm=llm).to_dict()["generation"]
    assert g["must_mention_coverage"] == 0.6667


def test_ac12_coverage_averages_only_answered_items_with_phrases():
    gold = [
        gi("a", "fact", ("d1",), must=("alpha",)),
        gi("b", "fact", ("d1",), must=()),
        gi("c", "prose", ("d1",), must=("beta", "gamma")),
        gi("d", "prose", ("d1",), must=("never shown",)),
    ]
    ret = retriever_for({k: ["d1"] for k in "abcd"})
    llm = llm_by_gold({"a": "alpha [1]", "b": "nothing [1]", "c": "beta [1]", "d": "REFUSE"})
    g = evaluate(gold, ret, llm=llm).to_dict()["generation"]
    assert g["n_answered"] == 3
    assert g["must_mention_coverage"] == 0.75  # mean(1.0, 0.5); b and refused d excluded
    assert g["false_refusal_rate"] == 0.25


def test_ac12_rates_none_when_category_absent():
    ret = retriever_for({"a": ["d1"]})
    only_fact = evaluate([gi("a", "fact", ("d1",))], ret, llm=FakeLLM("ok [1]")).to_dict()["generation"]
    assert only_fact["refusal_accuracy"] is None
    assert only_fact["false_refusal_rate"] == 0.0
    ret2 = retriever_for({"r": ["d1"]})
    only_refuse = evaluate([gi("r", "refuse", ())], ret2, llm=FakeLLM("REFUSE")).to_dict()["generation"]
    assert only_refuse["false_refusal_rate"] is None
    assert only_refuse["refusal_accuracy"] == 1.0
    assert only_refuse["n_answered"] == 0
    assert only_refuse["must_mention_coverage"] is None


def test_ac12_uncited_and_no_source_answers_count_as_refused():
    gold = [gi("a", "fact", ("d1",)), gi("b", "refuse", ())]
    ret = FakeRetriever(by_question={"question a?": ret_items(["d1"]), "question b?": []})
    llm = FakeLLM("no citation at all")
    g = evaluate(gold, ret, llm=llm).to_dict()["generation"]
    assert g["false_refusal_rate"] == 1.0
    assert g["refusal_accuracy"] == 1.0
    assert g["n_answered"] == 0


def test_ac12_llm_errors_propagate():
    gold = [gi("a", "fact", ("d1",))]
    ret = retriever_for({"a": ["d1"]})

    def boom(system, user):
        raise LLMError("down")

    def nokey(system, user):
        raise LLMNotConfigured("no key")

    with pytest.raises(LLMError):
        evaluate(gold, ret, llm=boom)
    with pytest.raises(LLMNotConfigured):
        evaluate(gold, ret, llm=nokey)


# ------------------------------------------------------------------ AC-13

def single(faith, rel):
    gold = [gi("a", "fact", ("d1",))]
    ret = retriever_for({"a": ["d1", "d2"]})
    judge = judge_for(faith, rel)
    g = evaluate(gold, ret, llm=FakeLLM("fine [1]"), judge=judge).to_dict()
    return g, judge


def test_ac13_zero_total_gives_full_faithfulness():
    rep, _ = single('{"supported": 0, "total": 0}', '{"score": 3}')
    assert rep["generation"]["faithfulness"] == 1.0
    assert rep["generation"]["judge_errors"] == 0


@pytest.mark.parametrize("bad", ["not json", '{"supported": 5, "total": 4}', '{"score": 6}',
                                 '{"supported": -1, "total": 2}', '{"supported": true, "total": 1}',
                                 '{"supported": 1}', '{"total": 1}', "", "[1, 2]",
                                 '{"supported": "1", "total": 2}', "{unclosed"])
def test_ac13_bad_faithfulness_reply_is_a_judge_error(bad):
    rep, _ = single(bad, '{"score": 5}')
    g = rep["generation"]
    assert g["faithfulness"] is None
    assert g["answer_relevance"] == 1.0
    assert g["judge_errors"] == 1
    assert rep["items"][0]["faithfulness"] is None


@pytest.mark.parametrize("bad", ["not json", '{"score": 6}', '{"score": 0}', '{"score": true}',
                                 '{"score": false}', '{"supported": 1, "total": 1}', "",
                                 '{"score": "4"}', '{"score": -2}'])
def test_ac13_bad_relevance_reply_is_a_judge_error(bad):
    rep, _ = single('{"supported": 1, "total": 2}', bad)
    g = rep["generation"]
    assert g["answer_relevance"] is None
    assert g["faithfulness"] == 0.5
    assert g["judge_errors"] == 1


def test_ac13_all_judge_errors_give_none_metrics():
    rep, _ = single("nope", "nope")
    g = rep["generation"]
    assert g["faithfulness"] is None
    assert g["answer_relevance"] is None
    assert g["judge_errors"] == 2


@pytest.mark.parametrize("score,expected", [(1, 0.0), (2, 0.25), (3, 0.5), (4, 0.75), (5, 1.0)])
def test_ac13_relevance_score_scale(score, expected):
    rep, _ = single('{"supported": 1, "total": 1}', json.dumps({"score": score}))
    assert rep["generation"]["answer_relevance"] == expected
    assert rep["items"][0]["answer_relevance"] == expected


def test_ac13_json_parsed_from_first_brace_to_last_brace():
    rep, _ = single('Sure! Here it is: {"supported": 1, "total": 4} -- thanks',
                    'Rating follows\n{"score": 4}\nDone.')
    assert rep["generation"]["faithfulness"] == 0.25
    assert rep["generation"]["answer_relevance"] == 0.75


def test_ac13_errors_are_excluded_from_the_mean_not_counted_as_zero():
    gold = [gi("a", "fact", ("d1",)), gi("b", "fact", ("d1",))]
    ret = retriever_for({"a": ["d1"], "b": ["d1"]})
    judge = judge_for(['{"supported": 3, "total": 4}', "garbage"], ['{"score": 5}', '{"score": 1}'])
    g = evaluate(gold, ret, llm=FakeLLM("ok [1]"), judge=judge).to_dict()["generation"]
    assert g["faithfulness"] == 0.75
    assert g["answer_relevance"] == 0.5
    assert g["judge_errors"] == 1


def test_ac13_mean_over_items_rounded():
    gold = [gi("a", "fact", ("d1",)), gi("b", "prose", ("d1",)), gi("c", "prose", ("d1",))]
    ret = retriever_for({k: ["d1"] for k in "abc"})
    judge = judge_for(['{"supported": 1, "total": 2}', '{"supported": 1, "total": 4}',
                       '{"supported": 3, "total": 3}'], '{"score": 5}')
    g = evaluate(gold, ret, llm=FakeLLM("ok [1]"), judge=judge).to_dict()["generation"]
    assert g["faithfulness"] == round((0.5 + 0.25 + 1.0) / 3, 4)


def test_ac13_judge_called_twice_per_answered_item_never_for_refused():
    gold = [gi("a", "fact", ("d1",)), gi("b", "prose", ("d1",)), gi("c", "fact", ("d1",))]
    ret = retriever_for({k: ["d1"] for k in "abc"})
    llm = llm_by_gold({"a": "yes [1]", "b": "REFUSE", "c": "also yes [1]"})
    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 5}')
    evaluate(gold, ret, llm=llm, judge=judge)
    assert len(judge.calls) == 4
    assert [c[0] for c in judge.calls] == [FAITHFULNESS_PROMPT, RELEVANCE_PROMPT] * 2
    assert all("question b?" not in c[1] for c in judge.calls)


def test_ac13_judge_never_called_when_everything_is_refused():
    gold = [gi("a", "fact", ("d1",)), gi("b", "prose", ("d1",))]
    ret = retriever_for({"a": ["d1"], "b": ["d1"]})
    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 5}')
    g = evaluate(gold, ret, llm=FakeLLM("REFUSE"), judge=judge).to_dict()["generation"]
    assert judge.calls == []
    assert g["faithfulness"] is None and g["answer_relevance"] is None
    assert g["judge_errors"] == 0


def test_ac13_faithfulness_message_contains_answer_and_every_source_text():
    gold = [gi("a", "fact", ("d1",))]
    items = ret_items(["d1", "d2", "d3"], text="unique-evidence")
    ret = FakeRetriever(by_question={"question a?": items})
    reply = "The answer is ANSWER-TEXT-123 [3]."
    judge = judge_for('{"supported": 1, "total": 1}', '{"score": 5}')
    evaluate(gold, ret, llm=FakeLLM(reply), judge=judge)
    msg = judge.calls[0][1]
    assert reply in msg
    for it in items:
        assert it.chunk.text in msg


# ------------------------------------------------------------------ AC-26

def test_ac26_k_one_uses_only_first_id_for_every_metric():
    gold = [gi("g1", "fact", ("a2",)), gi("g2", "prose", ("b1", "b2"))]
    ret = retriever_for({"g1": ["a1", "a2", "a3"], "g2": ["b1", "b2", "x"]})
    rep = evaluate(gold, ret, k=1).to_dict()
    r = rep["retrieval"]
    assert r["k"] == 1
    assert r["n"] == 2
    assert r["hit_at_1"] == 0.5
    assert r["hit_at_k"] == 0.5
    assert r["recall_at_k"] == 0.25  # g1: 0/1, g2: 1/2
    assert r["mrr"] == 0.5
    assert [i["first_relevant_rank"] for i in rep["items"]] == [None, 1]
    assert rep["items"][0]["retrieved"][0] == "a1"


def test_ac26_k_larger_than_default_sees_deeper_ranks():
    gold = [gi("g1", "fact", ("deep",))]
    ids = [f"x{i}" for i in range(7)] + ["deep"]
    ret = retriever_for({"g1": ids})
    assert evaluate(gold, ret).to_dict()["retrieval"]["hit_at_k"] == 0.0  # default k=6
    rep = evaluate(gold, ret, k=8).to_dict()
    assert rep["retrieval"]["hit_at_k"] == 1.0
    assert rep["retrieval"]["mrr"] == round(1 / 8, 4)
    assert rep["items"][0]["first_relevant_rank"] == 8


def test_ac26_refuse_only_gold_without_llm():
    gold = [gi("r1", "refuse", ()), gi("r2", "refuse", ())]
    ret = retriever_for({"r1": ["x"], "r2": ["y"]})
    rep = evaluate(gold, ret).to_dict()
    r = rep["retrieval"]
    assert r["n"] == 0
    assert r["hit_at_1"] is None and r["hit_at_k"] is None
    assert r["recall_at_k"] is None and r["mrr"] is None
    assert rep["generation"] is None
    assert [i["id"] for i in rep["items"]] == ["r1", "r2"]
    json.dumps(rep)


@pytest.mark.parametrize("k", [0, -1, 1.5])
def test_ac26_bad_k_raises(k):
    gold, ret = ac11_setup()
    with pytest.raises(ValueError):
        evaluate(gold, ret, k=k)


# ------------------------------------------------------------------ AC-14

def write_lines(tmp_path, lines, name="gold.jsonl"):
    p = tmp_path / name
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def rec(**over):
    d = {"id": "q1", "question": "What are the prereqs for CSE 311?", "category": "fact",
         "relevant": ["cse-311-card"], "must_mention": ["MATH 126"]}
    d.update(over)
    return json.dumps(d)


def test_ac14_load_valid_file_with_blank_lines(tmp_path):
    lines = [
        rec(id="q1"),
        "",
        rec(id="q2", category="prose", relevant=["p-001", "p-002"], must_mention=["x y", "z"]),
        "",
        "",
        rec(id="q3", category="refuse", relevant=[], must_mention=[], question="What is my GPA?"),
        "",
    ]
    p = write_lines(tmp_path, lines)
    gold = load_gold(p)
    assert len(gold) == 3
    assert all(isinstance(g, GoldItem) for g in gold)
    assert [g.id for g in gold] == ["q1", "q2", "q3"]
    assert gold[0].relevant == ("cse-311-card",)
    assert gold[0].must_mention == ("MATH 126",)
    assert gold[1].relevant == ("p-001", "p-002") and gold[1].must_mention == ("x y", "z")
    assert gold[2].relevant == () and gold[2].must_mention == ()
    assert gold[2].category == "refuse"
    for g in gold:
        assert isinstance(g.relevant, tuple) and isinstance(g.must_mention, tuple)


def test_ac14_str_path_and_unicode(tmp_path):
    p = write_lines(tmp_path, [rec(question="Café naïve question?")])
    gold = load_gold(str(p))
    assert gold[0].question == "Café naïve question?"


def test_ac14_goldItem_is_frozen_dataclass_with_five_fields():
    assert dataclasses.is_dataclass(GoldItem)
    assert [f.name for f in dataclasses.fields(GoldItem)] == [
        "id", "question", "category", "relevant", "must_mention"]
    g = gi("x")
    with pytest.raises(dataclasses.FrozenInstanceError):
        g.id = "y"


# ------------------------------------------------------------------ AC-22

def rec_without(key):
    d = json.loads(rec())
    del d[key]
    return json.dumps(d)


BAD_CASES = {
    "invalid_json": ([rec(id="ok"), "{not valid json"], 2),
    "missing_category": ([rec(id="ok"), rec_without("category")], 2),
    "extra_key": ([rec(id="ok"), rec(id="b", extra="x")], 2),
    "bad_category": ([rec(id="ok"), rec(id="b", category="other")], 2),
    "duplicate_id": ([rec(id="same"), rec(id="same", question="another?")], 2),
    "fact_empty_relevant": ([rec(id="ok"), rec(id="b", relevant=[])], 2),
    "prose_empty_relevant": ([rec(id="ok"), rec(id="b", category="prose", relevant=[])], 2),
    "refuse_relevant": ([rec(id="ok"), rec(id="b", category="refuse", relevant=["x"], must_mention=[])], 2),
    "refuse_must_mention": ([rec(id="ok"), rec(id="b", category="refuse", relevant=[], must_mention=["x"])], 2),
    "relevant_not_list": ([rec(id="ok"), rec(id="b", relevant="cse-311-card")], 2),
    "missing_id": ([rec(id="ok"), rec_without("id")], 2),
    "missing_question": ([rec(id="ok"), rec_without("question")], 2),
    "missing_relevant": ([rec(id="ok"), rec_without("relevant")], 2),
    "missing_must_mention": ([rec(id="ok"), rec_without("must_mention")], 2),
    "empty_id": ([rec(id="ok"), rec(id="")], 2),
    "id_not_str": ([rec(id="ok"), rec(id=5)], 2),
    "empty_question": ([rec(id="ok"), rec(id="b", question="")], 2),
    "question_not_str": ([rec(id="ok"), rec(id="b", question=7)], 2),
    "relevant_item_not_str": ([rec(id="ok"), rec(id="b", relevant=[1])], 2),
    "must_mention_not_list": ([rec(id="ok"), rec(id="b", must_mention="MATH 126")], 2),
    "must_mention_empty_string": ([rec(id="ok"), rec(id="b", must_mention=[""])], 2),
    "must_mention_item_not_str": ([rec(id="ok"), rec(id="b", must_mention=[3])], 2),
    "line_not_an_object": ([rec(id="ok"), "[]"], 2),
    "line_is_scalar": ([rec(id="ok"), "5"], 2),
    "bad_on_line_one": ([rec_without("category"), rec(id="ok")], 1),
    "bad_on_line_three": ([rec(id="a"), rec(id="b"), "oops"], 3),
}


@pytest.mark.parametrize("name", sorted(BAD_CASES))
def test_ac22_bad_files_raise_eval_error_naming_the_line(tmp_path, name):
    lines, bad_line = BAD_CASES[name]
    p = write_lines(tmp_path, lines)
    with pytest.raises(EvalError) as ei:
        load_gold(p)
    assert f"line {bad_line}" in str(ei.value)
    assert isinstance(ei.value, KnowledgeError)


def test_ac22_line_number_counts_blank_lines(tmp_path):
    p = write_lines(tmp_path, [rec(id="a"), "", "", "not json"])
    with pytest.raises(EvalError) as ei:
        load_gold(p)
    assert "line 4" in str(ei.value)


def test_ac22_line_number_is_not_confused_for_a_shorter_one(tmp_path):
    p = write_lines(tmp_path, [rec(id="a"), rec(id="b"), rec(id="b")])
    with pytest.raises(EvalError) as ei:
        load_gold(p)
    assert "line 3" in str(ei.value)


def test_ac22_missing_file(tmp_path):
    with pytest.raises(EvalError):
        load_gold(tmp_path / "does-not-exist.jsonl")


def test_ac22_empty_file_and_blank_only_file(tmp_path):
    p = tmp_path / "empty.jsonl"
    p.write_text("", encoding="utf-8")
    with pytest.raises(EvalError):
        load_gold(p)
    q = tmp_path / "blank.jsonl"
    q.write_text("\n\n\n", encoding="utf-8")
    with pytest.raises(EvalError):
        load_gold(q)
