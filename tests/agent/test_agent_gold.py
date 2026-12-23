"""load_tool_gold, the real answer key and AGENT_TARGETS
(spec: specs/advisor-agent.md, AC-11, AC-20 and the Evaluation / Inputs section)."""
import json
from pathlib import Path

import pytest

from advisor.agent.evaluate import AGENT_TARGETS, evaluate_agent, load_tool_gold
from advisor.knowledge.errors import EvalError
from advisor.knowledge.evaluate import load_gold
from advisor.tools import TOOL_NAMES

from agent_helpers import GOLD_FILE, TOOL_GOLD_FILE, ScriptedAsk, real_toolbox, write_jsonl


def item(id="t1", **over):
    d = {"id": id, "question": "What do I need before CSE 332?", "category": "fact",
         "relevant": [], "must_mention": ["\"CSE 311\""],
         "expected_call": {"name": "get_course", "input": {"course_id": "CSE 332"}},
         "answer_must_mention": ["CSE 311"]}
    d.update(over)
    return d


def write_raw(tmp_path, lines, name="tg.jsonl"):
    p = tmp_path / name
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def val(x, name):
    """Field of a ToolGoldItem (attribute) or dict."""
    return x[name] if isinstance(x, dict) else getattr(x, name)


# ------------------------------------------------------------------ AGENT_TARGETS

def test_agent_targets_exact():
    assert AGENT_TARGETS == {"tool_choice_accuracy": 0.90, "argument_accuracy": 0.90,
                             "search_hit_rate": 0.85, "refusal_accuracy": 0.90,
                             "false_refusal_rate": 0.10, "faithfulness": 0.90,
                             "answer_relevance": 0.80, "avg_tool_calls": 3.0}


# ------------------------------------------------------------------ load_tool_gold: valid

def test_load_valid_file_with_blank_lines_returns_items_in_order(tmp_path):
    p = write_raw(tmp_path, [json.dumps(item("a")), "", json.dumps(item("b")), "   ",
                             json.dumps(item("c", expected_call={
                                 "name": "make_plan",
                                 "input": {"start": "AU2026", "graduate_by": "SP2030"}},
                                 answer_must_mention=["2030", "plan"]))])
    items = load_tool_gold(p)
    assert [val(i, "id") for i in items] == ["a", "b", "c"]
    assert val(items[0], "question") == "What do I need before CSE 332?"
    assert val(items[0], "category") == "fact"
    assert list(val(items[0], "answer_must_mention")) == ["CSE 311"]
    assert list(val(items[2], "answer_must_mention")) == ["2030", "plan"]
    ec = val(items[2], "expected_call")
    ec_name = ec["name"] if isinstance(ec, dict) else ec.name
    assert ec_name == "make_plan"


def test_load_accepts_str_path(tmp_path):
    p = write_jsonl(tmp_path / "x.jsonl", [item("a")])
    assert len(load_tool_gold(str(p))) == 1


@pytest.mark.parametrize("name", ["get_course", "get_unlocks", "make_plan"])
def test_load_accepts_each_allowed_tool_name(tmp_path, name):
    p = write_jsonl(tmp_path / "x.jsonl", [item("a", expected_call={"name": name, "input": {}})])
    assert len(load_tool_gold(p)) == 1


def test_load_splits_on_newline_only(tmp_path):
    d = item("a", question="before\u2028after?")
    p = tmp_path / "x.jsonl"
    p.write_text(json.dumps(d, ensure_ascii=False) + "\n", encoding="utf-8")
    items = load_tool_gold(p)
    assert len(items) == 1
    assert val(items[0], "question") == "before\u2028after?"


# ------------------------------------------------------------------ AC-20: errors name the line

def bad_cases():
    no_amm = item("a")
    del no_amm["answer_must_mention"]
    no_ec = item("a")
    del no_ec["expected_call"]
    extra = item("a")
    extra["bonus"] = 1
    return [
        ("missing_answer_must_mention", no_amm),
        ("empty_answer_must_mention", item("a", answer_must_mention=[])),
        ("empty_string_phrase", item("a", answer_must_mention=["ok", ""])),
        ("non_str_phrase", item("a", answer_must_mention=[5])),
        ("answer_must_mention_not_list", item("a", answer_must_mention="CSE 311")),
        ("unknown_tool_name", item("a", expected_call={"name": "get_grades", "input": {}})),
        ("search_knowledge_name", item("a", expected_call={"name": "search_knowledge",
                                                            "input": {"query": "x"}})),
        ("non_dict_input_str", item("a", expected_call={"name": "get_course", "input": "CSE 332"})),
        ("non_dict_input_list", item("a", expected_call={"name": "get_course", "input": []})),
        ("non_dict_input_none", item("a", expected_call={"name": "get_course", "input": None})),
        ("extra_key", extra),
        ("missing_expected_call", no_ec),
        ("expected_call_not_dict", item("a", expected_call="get_course")),
        ("category_not_fact", item("a", category="prose")),
        ("relevant_not_list", item("a", relevant="x")),
        ("must_mention_not_list", item("a", must_mention="x")),
        ("question_not_str", item("a", question=5)),
        ("empty_id", item("")),
    ]


@pytest.mark.parametrize("name,bad", bad_cases(), ids=[n for n, _ in bad_cases()])
def test_ac20_bad_item_raises_eval_error_naming_line_2(tmp_path, name, bad):
    p = write_raw(tmp_path, [json.dumps(item("ok1")), json.dumps(bad)])
    with pytest.raises(EvalError) as ei:
        load_tool_gold(p)
    assert "line 2" in str(ei.value)


def test_ac20_bad_item_on_line_1(tmp_path):
    p = write_raw(tmp_path, [json.dumps(item("a", answer_must_mention=[])), json.dumps(item("b"))])
    with pytest.raises(EvalError) as ei:
        load_tool_gold(p)
    assert "line 1" in str(ei.value)


def test_ac20_invalid_json_names_the_line(tmp_path):
    p = write_raw(tmp_path, [json.dumps(item("a")), "{not json"])
    with pytest.raises(EvalError) as ei:
        load_tool_gold(p)
    assert "line 2" in str(ei.value)


def test_ac20_duplicate_id_names_the_second_line(tmp_path):
    p = write_raw(tmp_path, [json.dumps(item("same")), json.dumps(item("same"))])
    with pytest.raises(EvalError) as ei:
        load_tool_gold(p)
    assert "line 2" in str(ei.value)


def test_ac20_blank_lines_still_count_toward_line_numbers(tmp_path):
    p = write_raw(tmp_path, [json.dumps(item("a")), "", "", json.dumps(item("b", category="x"))])
    with pytest.raises(EvalError) as ei:
        load_tool_gold(p)
    assert "line 4" in str(ei.value)


def test_ac20_missing_file_raises_eval_error(tmp_path):
    with pytest.raises(EvalError):
        load_tool_gold(tmp_path / "nope.jsonl")


@pytest.mark.parametrize("content", ["", "\n", "\n\n   \n"])
def test_ac20_empty_file_raises_eval_error(tmp_path, content):
    p = tmp_path / "empty.jsonl"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(EvalError):
        load_tool_gold(p)


def test_ac20_evaluate_agent_rejects_id_shared_between_gold_and_tool_gold(tmp_path):
    g = write_jsonl(tmp_path / "g.jsonl", [
        {"id": "dup", "question": "gold q?", "category": "fact", "relevant": ["c"],
         "must_mention": []}])
    t = write_jsonl(tmp_path / "t.jsonl", [item("dup")])
    with pytest.raises(EvalError):
        evaluate_agent(load_gold(g), load_tool_gold(t), ScriptedAsk({}), real_toolbox())


# ------------------------------------------------------------------ AC-11: the real answer key

REAL_TOOL_ITEMS = load_tool_gold(TOOL_GOLD_FILE)


def test_ac11_real_key_loads_from_path_and_str():
    assert len(load_tool_gold(TOOL_GOLD_FILE)) == len(REAL_TOOL_ITEMS)
    assert len(load_tool_gold(str(TOOL_GOLD_FILE))) == len(REAL_TOOL_ITEMS)
    assert len(REAL_TOOL_ITEMS) >= 15


def test_ac11_every_item_has_non_empty_answer_must_mention():
    for it in REAL_TOOL_ITEMS:
        phrases = list(val(it, "answer_must_mention"))
        assert phrases, val(it, "id")
        assert all(isinstance(p, str) and p.strip() for p in phrases), val(it, "id")


def test_ac11_ids_do_not_collide_with_questions_jsonl():
    tool_ids = [val(i, "id") for i in REAL_TOOL_ITEMS]
    gold_ids = [g.id for g in load_gold(GOLD_FILE)]
    assert len(tool_ids) == len(set(tool_ids))
    assert not set(tool_ids) & set(gold_ids)


def test_ac11_raw_file_has_exactly_the_contract_keys():
    keys = {"id", "question", "category", "relevant", "must_mention", "expected_call",
            "answer_must_mention"}
    for line in Path(TOOL_GOLD_FILE).read_text(encoding="utf-8").split("\n"):
        if line.strip():
            d = json.loads(line)
            assert set(d) == keys, d["id"]
            assert d["category"] == "fact"
            assert d["expected_call"]["name"] in TOOL_NAMES[:3]


def test_ac11_no_answer_fact_appears_in_its_own_question():
    """A fact the question already contains proves nothing: an answer that only echoes the
    question would score it. Case, spaces and punctuation are ignored ("cse311" == "CSE 311")."""
    import re

    def norm(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    echoed = [(val(it, "id"), p) for it in REAL_TOOL_ITEMS
              for p in val(it, "answer_must_mention")
              if norm(p) in norm(val(it, "question"))]
    assert echoed == []


def test_ac11_answer_facts_are_short_plain_strings():
    for it in REAL_TOOL_ITEMS:
        for p in val(it, "answer_must_mention"):
            assert len(p) <= 40, (val(it, "id"), p)


def test_ac11_answer_facts_avoid_quarter_wording_and_very_short_strings():
    """Spec "Answer-key extension": no quarter names/codes (Claude may word them either way)
    and nothing so short that it matches by accident (e.g. a bare "4" matches "CSE 142")."""
    quarters = {"autumn", "winter", "spring", "summer", "au", "wi", "sp", "su"}
    for it in REAL_TOOL_ITEMS:
        for p in val(it, "answer_must_mention"):
            assert p.strip().lower() not in quarters, (val(it, "id"), p)
            assert len(p.strip()) >= 3, (val(it, "id"), p)


def test_ac11_course_id_facts_exist_in_the_tool_json_of_the_expected_call():
    """Facts that look like course ids must come from the tool result (hand-check guard)."""
    import re
    tb = real_toolbox()
    for it in REAL_TOOL_ITEMS:
        ec = val(it, "expected_call")
        name = ec["name"] if isinstance(ec, dict) else ec.name
        inp = ec["input"] if isinstance(ec, dict) else ec.input
        if name == "make_plan":
            continue
        dumped = json.dumps(tb.run(name, inp).content)
        for p in val(it, "answer_must_mention"):
            if re.fullmatch(r"[A-Z]+( [A-Z])? \d{3}", p):
                assert p in dumped, (val(it, "id"), p)


def test_ac11_default_expected_calls_still_run_on_real_data():
    tb = real_toolbox()
    for it in REAL_TOOL_ITEMS:
        ec = val(it, "expected_call")
        name = ec["name"] if isinstance(ec, dict) else ec.name
        inp = ec["input"] if isinstance(ec, dict) else ec.input
        if name == "make_plan":  # the key has no credits; the tool needs the argument
            inp = dict(inp, total_credits_earned=None)
        assert tb.run(name, inp).ok is True
