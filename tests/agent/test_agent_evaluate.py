"""evaluate_agent and AgentEvalReport.to_dict (spec: specs/advisor-agent.md, AC-10, AC-20).

Mini gold: 1 fact, 1 prose, 1 refuse, 2 tool items (get_course, make_plan), a scripted `ask`
returning hand-built AgentAnswers, the real Toolbox for expected-call resolution, a fake judge.
"""
import json

import pytest

from advisor.agent.evaluate import evaluate_agent, load_tool_gold
from advisor.knowledge.errors import EvalError, LLMError, LLMNotConfigured
from advisor.knowledge.evaluate import FAITHFULNESS_PROMPT, RELEVANCE_PROMPT, load_gold

from agent_helpers import (RecordingJudge, ScriptedAsk, mk_answer, mk_call, mk_source,
                           real_toolbox, write_jsonl)

TOP_KEYS = {"tools", "retrieval", "generation", "items"}
TOOLS_KEYS = {"n", "tool_choice_accuracy", "argument_accuracy", "avg_tool_calls",
              "step_limit_hits", "refuse_without_tools"}
RETRIEVAL_KEYS = {"n", "search_hit_rate"}
GEN_KEYS = {"refusal_accuracy", "false_refusal_rate", "clarify_rate", "n_answered",
            "must_mention_coverage", "faithfulness", "answer_relevance", "judge_errors"}
ITEM_KEYS = {"id", "source_file", "status", "refusal_reason", "tools_called",
             "tool_choice_correct", "arguments_correct", "search_hit", "must_mention_coverage",
             "faithfulness", "answer_relevance"}

QF, QP, QR, QT1, QT2 = ("fact question?", "prose question?", "refuse question?",
                        "tool one?", "tool two?")


def gold_row(id, q, category, relevant=(), must=()):
    return {"id": id, "question": q, "category": category, "relevant": list(relevant),
            "must_mention": list(must)}


def tool_row(id, q, name, inp, answer_must, must=("x",)):
    return {"id": id, "question": q, "category": "fact", "relevant": [], "must_mention": list(must),
            "expected_call": {"name": name, "input": inp}, "answer_must_mention": list(answer_must)}


def build_gold(tmp_path, gold_rows=None, tool_rows=None):
    if gold_rows is None:
        gold_rows = [gold_row("f1", QF, "fact", ["c-a"], ["alpha", "beta"]),
                     gold_row("p1", QP, "prose", ["c-b"], ["gamma"]),
                     gold_row("r1", QR, "refuse")]
    if tool_rows is None:
        tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"},
                              ["CSE 311", "CSE 332 data"]),
                     tool_row("t2", QT2, "make_plan",
                              {"start": "AU2026", "graduate_by": "SP2027", "max_credits": 18},
                              ["plan"])]
    g = write_jsonl(tmp_path / "gold.jsonl", gold_rows)
    t = write_jsonl(tmp_path / "tool.jsonl", tool_rows)
    return load_gold(g), load_tool_gold(t)


def chunk_src(n, id, text_="alpha text"):
    return mk_source(n, "chunk", id, f"T {id}", f"https://example.edu/{id}",
                     f"[{n}] T {id} (https://example.edu/{id})\n{text_}")


def scenario_a():
    """The main scenario; every expected value is derived by hand in the tests below."""
    f1_srcs = [chunk_src(1, "c-a", "alpha text"), chunk_src(2, "c-z", "zulu text")]
    p1_srcs = [chunk_src(1, "c-x", "xray text")]
    t1_src = mk_source(1, "tool", "get_unlocks:CSE 332", "Course catalog: courses unlocked by CSE 332",
                       None, "[1] Course catalog: courses unlocked by CSE 332 (advisor tool)\n"
                       '{"id": "CSE 332", "unlocks": []}')
    return {
        QF: mk_answer(QF, "Alpha is here [1] [2]", "answered", None, [f1_srcs[0]], f1_srcs,
                      [mk_call("search_knowledge", {"query": "a"}, True, {"results": []})]),
        QP: mk_answer(QP, "GAMMA [1]", "answered", None, p1_srcs, p1_srcs,
                      [mk_call("search_knowledge", {"query": "g"}),
                       mk_call("search_knowledge", {"query": "g2"})]),
        QR: mk_answer(QR, "refusal", "refused", "llm", [], [], [], "REFUSE"),
        QT1: mk_answer(QT1, "You need cse 311.", "answered", None, [t1_src], [t1_src],
                       [mk_call("get_unlocks", {"course_id": "CSE 332"}, True,
                                {"id": "CSE 332", "unlocks": []})]),
        QT2: mk_answer(QT2, "refusal", "refused", "step_limit", [], [], [
            mk_call("make_plan", {"start": "AU2027", "graduate_by": "SP2027", "max_credits": 18}),
            mk_call("make_plan", {"start": " au2026 ", "graduate_by": "sp2027",
                                  "max_credits": 15})], None),
    }


def judge_a():
    return RecordingJudge(
        faith=['{"supported": 3, "total": 4}', '{"supported": 1, "total": 1}',
               'Result: {"supported": 0, "total": 2}'],
        rel=['{"score": 5}', '{"score": 3}', 'Score: {"score": 1}'],
        faith_prompt=FAITHFULNESS_PROMPT, rel_prompt=RELEVANCE_PROMPT)


def run(answers, tmp_path, judge=None, gold_rows=None, tool_rows=None):
    gold, tgold = build_gold(tmp_path, gold_rows, tool_rows)
    ask = ScriptedAsk(answers)
    rep = evaluate_agent(gold, tgold, ask, real_toolbox(), judge)
    return rep, ask, rep.to_dict()


# ------------------------------------------------------------------ AC-10: scenario A by hand

def test_ac10_each_item_is_asked_once_in_gold_then_tool_gold_order(tmp_path):
    rep, ask, _ = run(scenario_a(), tmp_path, judge_a())
    assert ask.questions == [QF, QP, QR, QT1, QT2]


def test_ac10_to_dict_shape_and_json_dumps(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge_a())
    json.dumps(d)
    assert set(d) == TOP_KEYS
    assert set(d["tools"]) == TOOLS_KEYS
    assert set(d["retrieval"]) == RETRIEVAL_KEYS
    assert set(d["generation"]) == GEN_KEYS
    assert len(d["items"]) == 5
    assert all(set(i) == ITEM_KEYS for i in d["items"])
    assert [i["id"] for i in d["items"]] == ["f1", "p1", "r1", "t1", "t2"]
    assert [i["source_file"] for i in d["items"]] == [
        "questions", "questions", "questions", "tool_questions", "tool_questions"]


def test_ac10_tool_metrics(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge_a())
    t = d["tools"]
    assert t["n"] == 4  # fact + prose + 2 tool items; the refuse item is not counted
    assert t["tool_choice_accuracy"] == 0.75  # t1 called get_unlocks instead of get_course
    assert t["argument_accuracy"] == 0.0  # only t2 called its tool, with no matching call
    assert t["avg_tool_calls"] == 1.2  # (1 + 2 + 0 + 1 + 2) / 5
    assert t["step_limit_hits"] == 1
    assert t["refuse_without_tools"] == 1.0


def test_ac10_retrieval_metrics(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge_a())
    assert d["retrieval"] == {"n": 2, "search_hit_rate": 0.5}  # f1 hit c-a, p1 saw only c-x


def test_ac10_generation_metrics_with_judge(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge_a())
    g = d["generation"]
    assert g["refusal_accuracy"] == 1.0
    assert g["false_refusal_rate"] == 0.25  # t2 refused of f1, p1, t1, t2
    assert g["clarify_rate"] == 0.0
    assert g["n_answered"] == 3
    assert g["must_mention_coverage"] == 0.6667  # (0.5 + 1.0 + 0.5) / 3
    assert g["faithfulness"] == 0.5833  # (0.75 + 1.0 + 0.0) / 3
    assert g["answer_relevance"] == 0.5  # (1.0 + 0.5 + 0.0) / 3
    assert g["judge_errors"] == 0


def test_ac10_per_item_fields(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge_a())
    items = {i["id"]: i for i in d["items"]}
    assert items["f1"] == {
        "id": "f1", "source_file": "questions", "status": "answered", "refusal_reason": None,
        "tools_called": ["search_knowledge"], "tool_choice_correct": True,
        "arguments_correct": None, "search_hit": True, "must_mention_coverage": 0.5,
        "faithfulness": 0.75, "answer_relevance": 1.0}
    assert items["p1"] == {
        "id": "p1", "source_file": "questions", "status": "answered", "refusal_reason": None,
        "tools_called": ["search_knowledge", "search_knowledge"], "tool_choice_correct": True,
        "arguments_correct": None, "search_hit": False, "must_mention_coverage": 1.0,
        "faithfulness": 1.0, "answer_relevance": 0.5}
    assert items["r1"] == {
        "id": "r1", "source_file": "questions", "status": "refused", "refusal_reason": "llm",
        "tools_called": [], "tool_choice_correct": None, "arguments_correct": None,
        "search_hit": None, "must_mention_coverage": None, "faithfulness": None,
        "answer_relevance": None}
    assert items["t1"] == {
        "id": "t1", "source_file": "tool_questions", "status": "answered",
        "refusal_reason": None, "tools_called": ["get_unlocks"], "tool_choice_correct": False,
        "arguments_correct": None, "search_hit": None, "must_mention_coverage": 0.5,
        "faithfulness": 0.0, "answer_relevance": 0.0}
    assert items["t2"] == {
        "id": "t2", "source_file": "tool_questions", "status": "refused",
        "refusal_reason": "step_limit", "tools_called": ["make_plan", "make_plan"],
        "tool_choice_correct": True, "arguments_correct": False, "search_hit": None,
        "must_mention_coverage": None, "faithfulness": None, "answer_relevance": None}


def test_ac10_without_judge_judge_metrics_are_none(tmp_path):
    _, _, d = run(scenario_a(), tmp_path, judge=None)
    g = d["generation"]
    assert g["faithfulness"] is None and g["answer_relevance"] is None
    assert g["must_mention_coverage"] == 0.6667
    assert g["n_answered"] == 3
    for i in d["items"]:
        assert i["faithfulness"] is None and i["answer_relevance"] is None
    json.dumps(d)


def test_ac10_judge_call_order_and_messages(tmp_path):
    judge = judge_a()
    _, _, _ = run(scenario_a(), tmp_path, judge)
    ans = scenario_a()
    # three answered non-refuse items (f1, p1, t1), two calls each: faithfulness then relevance
    assert [c[0] for c in judge.calls] == [FAITHFULNESS_PROMPT, RELEVANCE_PROMPT] * 3
    f_msgs = [c[1] for c in judge.calls[0::2]]
    r_msgs = [c[1] for c in judge.calls[1::2]]
    for msg, q in zip(f_msgs, [QF, QP, QT1]):
        a = ans[q]
        assert q in msg
        assert a.answer in msg
        assert "\n\n".join(s.text for s in a.sources) in msg  # every source text, in order
    assert "zulu text" in f_msgs[0]  # uncited sources are included too
    for msg, q in zip(r_msgs, [QF, QP, QT1]):
        assert q in msg and ans[q].answer in msg
    # refused items are never judged
    assert not any(QR in c[1] or QT2 in c[1] for c in judge.calls)


def test_ac10_judge_not_called_for_answered_refuse_item(tmp_path):
    ans = scenario_a()
    ans[QR] = mk_answer(QR, "Your GPA is 4.0 [1]", "answered", None, [], [chunk_src(1, "c-q")],
                        [mk_call("get_course", {"course_id": "CSE 332"})])
    judge = judge_a()
    _, _, d = run(ans, tmp_path, judge)
    assert len(judge.calls) == 6
    assert not any(QR in c[1] for c in judge.calls)
    g = d["generation"]
    assert g["refusal_accuracy"] == 0.0
    assert g["n_answered"] == 3  # refuse items are not counted
    assert g["must_mention_coverage"] == 0.6667
    assert d["tools"]["refuse_without_tools"] == 0.0
    item = {i["id"]: i for i in d["items"]}["r1"]
    assert item["status"] == "answered"
    assert item["must_mention_coverage"] is None and item["faithfulness"] is None
    assert item["tool_choice_correct"] is None


def test_ac10_report_holds_the_same_data_as_to_dict(tmp_path):
    rep, _, d = run(scenario_a(), tmp_path, judge_a())
    assert rep.to_dict() == d


# ------------------------------------------------------------------ argument matching

def tool_item_run(tmp_path, expected_name, expected_input, calls, status="answered"):
    q = "the tool question?"
    tr = [tool_row("t1", q, expected_name, expected_input, ["x"])]
    ans = {q: mk_answer(q, "x [1]", status, None if status != "refused" else "llm", [], [], calls)}
    gold, tgold = build_gold(tmp_path, [gold_row("r0", "r0?", "refuse")], tr)
    ans["r0?"] = mk_answer("r0?", "no", "refused", "llm", [], [], [], "REFUSE")
    rep = evaluate_agent(gold, tgold, ScriptedAsk(ans), real_toolbox())
    d = rep.to_dict()
    return {i["id"]: i for i in d["items"]}["t1"], d


def gc(input_id, ok=True, content_id=None, name="get_course"):
    content = {"id": content_id} if content_id is not None else {"error": "x", "message": "m"}
    return mk_call(name, {"course_id": input_id}, ok, content)


@pytest.mark.parametrize("name", ["get_course", "get_unlocks"])
def test_ac10_course_args_match_through_toolbox_resolution(tmp_path, name):
    item, d = tool_item_run(tmp_path, name, {"course_id": "CSE 332"},
                            [gc("cse332", True, "CSE 332", name)])
    assert item["tool_choice_correct"] is True
    assert item["arguments_correct"] is True
    assert d["tools"]["argument_accuracy"] == 1.0


@pytest.mark.parametrize("name", ["get_course", "get_unlocks"])
def test_ac10_course_args_wrong_course_is_incorrect(tmp_path, name):
    item, d = tool_item_run(tmp_path, name, {"course_id": "CSE 332"},
                            [gc("CSE 311", True, "CSE 311", name)])
    assert item["tool_choice_correct"] is True
    assert item["arguments_correct"] is False
    assert d["tools"]["argument_accuracy"] == 0.0


@pytest.mark.parametrize("name", ["get_course", "get_unlocks"])
def test_ac10_course_args_failed_call_is_incorrect_even_if_content_id_matches(tmp_path, name):
    item, _ = tool_item_run(tmp_path, name, {"course_id": "CSE 332"},
                            [gc("CSE 332", False, "CSE 332", name)])
    assert item["arguments_correct"] is False


@pytest.mark.parametrize("name", ["get_course", "get_unlocks"])
def test_ac10_course_args_compare_content_id_not_input_text(tmp_path, name):
    item, _ = tool_item_run(tmp_path, name, {"course_id": "CSE 332"},
                            [gc("CSE 332", True, "CSE 311", name)])
    assert item["arguments_correct"] is False


@pytest.mark.parametrize("name", ["get_course", "get_unlocks"])
def test_ac10_any_matching_call_is_enough_in_any_position(tmp_path, name):
    wrong = gc("CSE 311", True, "CSE 311", name)
    bad = gc("CSE 999", False, None, name)
    right = gc("cse-332", True, "CSE 332", name)
    for calls in ([wrong, right], [right, wrong], [bad, wrong, right]):
        item, _ = tool_item_run(tmp_path, name, {"course_id": "CSE 332"}, calls)
        assert item["arguments_correct"] is True


def test_ac10_expected_tool_not_called_means_args_not_scored(tmp_path):
    item, d = tool_item_run(tmp_path, "get_course", {"course_id": "CSE 332"},
                            [gc("CSE 332", True, "CSE 332", "get_unlocks")])
    assert item["tool_choice_correct"] is False
    assert item["arguments_correct"] is None
    assert d["tools"]["argument_accuracy"] is None  # n = 0
    assert d["tools"]["tool_choice_accuracy"] == 0.0


PLAN_EXPECTED = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
                 "completed": ["cse121"]}


def plan_call(**over):
    inp = dict(PLAN_EXPECTED)
    inp.update(over)
    inp = {k: v for k, v in inp.items() if v is not None}
    return mk_call("make_plan", inp, True, {"feasible": True})


@pytest.mark.parametrize("over,correct", [
    ({}, True),
    ({"start": " au2026 ", "graduate_by": "sp2030\n"}, True),            # strip + uppercase
    ({"include_summer": True}, True),                                     # extra keys are fine
    ({"start": "AU2027"}, False),
    ({"graduate_by": "WI2031"}, False),
    ({"max_credits": 15}, False),                                         # other key differs
    ({"max_credits": None}, False),                                       # other key missing
    ({"completed": ["cse122"]}, False),
    ({"completed": None}, False),
])
def test_ac10_make_plan_argument_matching(tmp_path, over, correct):
    item, d = tool_item_run(tmp_path, "make_plan", PLAN_EXPECTED, [plan_call(**over)])
    assert item["arguments_correct"] is correct
    assert d["tools"]["argument_accuracy"] == (1.0 if correct else 0.0)


# ------------------------------------------------------------------ AC-29: completed courses

DONE = ["cse121", "cse122", "cse123"]
DONE_EXPECTED = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
                 "completed": DONE}
REORDERED = ["CSE 123", "cse-121", "CSE 122"]
ABSENT = object()


def done_call(completed=REORDERED, ok=True, **over):
    inp = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
    if completed is not ABSENT:
        inp["completed"] = completed
    inp.update(over)
    content = {"feasible": True} if ok else {"error": "invalid_input", "message": "m"}
    return mk_call("make_plan", inp, ok, content)


def check_plan(tmp_path, expected, calls, correct):
    item, d = tool_item_run(tmp_path, "make_plan", expected, calls)
    assert item["tool_choice_correct"] is True
    assert item["arguments_correct"] is correct
    assert d["tools"]["argument_accuracy"] == (1.0 if correct else 0.0)


@pytest.mark.parametrize("completed", [
    REORDERED,
    REORDERED + ["CSE 122"],                        # duplicate added
    REORDERED + ["cse123"],                         # duplicate in another spelling
    list(DONE),
    ["c s e 1 2 1", "\tCSE\n122 ", "-Cse--12-3-"],   # any whitespace and hyphens
], ids=["reordered", "dup", "dup_other_spelling", "literal", "whitespace_hyphens"])
def test_ac29_completed_same_set_is_correct(tmp_path, completed):
    check_plan(tmp_path, DONE_EXPECTED, [done_call(completed)], True)


@pytest.mark.parametrize("expected_completed,completed", [
    (["CSE 121", "CSE-122", "cse 123", "CSE121"], list(DONE)),
    (["CSE 121"], ["cse121"]),
    ([], []),
], ids=["spelled_and_duplicated", "single", "empty"])
def test_ac29_expected_side_is_normalized_too(tmp_path, expected_completed, completed):
    expected = dict(DONE_EXPECTED, completed=expected_completed)
    check_plan(tmp_path, expected, [done_call(completed)], True)


@pytest.mark.parametrize("completed", [
    ["CSE 123", "cse-121"],                         # one missing
    REORDERED + ["CSE 142"],                        # one extra
    ["CSE 123", "cse-121", "CSE 121"],              # duplicate hides a missing course
    ["CSE 123", "cse-121", "MATH 122"],             # one swapped
    [],
    ABSENT,
    None,
    "cse121",
    "cse121, cse122, cse123",
    5,
    True,
    {"cse121": 1, "cse122": 1, "cse123": 1},        # a dict with the right keys is not a list
], ids=["missing", "extra", "dup_for_missing", "swapped", "empty", "absent", "null", "str",
        "joined_str", "int", "bool", "dict"])
def test_ac29_completed_different_absent_or_non_list_is_incorrect(tmp_path, completed):
    check_plan(tmp_path, DONE_EXPECTED, [done_call(completed)], False)


@pytest.mark.parametrize("bad", [123, None, 1.5, True, ["cse121"], {"id": "cse121"}],
                         ids=["int", "null", "float", "bool", "list", "dict"])
@pytest.mark.parametrize("base", [REORDERED, REORDERED[:2]], ids=["added", "replacing"])
def test_ac29_non_str_entry_never_raises_and_does_not_match(tmp_path, base, bad):
    check_plan(tmp_path, DONE_EXPECTED, [done_call(base + [bad])], False)


def test_ac29_expected_empty_completed_still_needs_the_key(tmp_path):
    check_plan(tmp_path, dict(DONE_EXPECTED, completed=[]), [done_call(ABSENT)], False)


@pytest.mark.parametrize("completed", [
    "", "cse121", None, 0, 5, False, True, {}, {"cse121": 1},
], ids=["empty_str", "str", "null", "zero", "int", "false", "true", "empty_dict", "dict"])
def test_ac29_expected_empty_completed_non_list_is_incorrect(tmp_path, completed):
    check_plan(tmp_path, dict(DONE_EXPECTED, completed=[]), [done_call(completed)], False)


@pytest.mark.parametrize("extra", [
    {"include_summer": True},
    {"completed_credits": {"TOTAL": 10}},
    {"note": [1, {"a": None}]},
], ids=["include_summer", "completed_credits", "unknown"])
def test_ac29_keys_only_in_the_call_input_are_ignored(tmp_path, extra):
    check_plan(tmp_path, DONE_EXPECTED, [done_call(**extra)], True)


@pytest.mark.parametrize("completed", [["CSE 142"], "junk", [1]], ids=["list", "str", "non_str"])
def test_ac29_completed_only_in_the_call_input_is_ignored(tmp_path, completed):
    expected = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
    check_plan(tmp_path, expected, [done_call(completed)], True)


@pytest.mark.parametrize("over", [
    {"max_credits": 15},
    {"max_credits": None},
    {"start": "AU2027"},
    {"graduate_by": "SP2031"},
    {"include_summer": True},
    {"completed_credits": {"TOTAL": 11}},
], ids=["credit_limit", "credit_limit_null", "start", "graduate_by", "include_summer",
        "completed_credits"])
def test_ac29_another_expected_key_must_still_be_equal(tmp_path, over):
    expected = dict(DONE_EXPECTED, include_summer=False, completed_credits={"TOTAL": 10})
    base = {"include_summer": False, "completed_credits": {"TOTAL": 10}}
    check_plan(tmp_path, expected, [done_call(**base)], True)    # control: only `over` differs
    check_plan(tmp_path, expected, [done_call(**dict(base, **over))], False)


def test_ac29_failed_call_with_matching_completed_is_incorrect(tmp_path):
    check_plan(tmp_path, DONE_EXPECTED, [done_call(ok=False)], False)


@pytest.mark.parametrize("calls,correct", [
    ([done_call(REORDERED[:2]), done_call(REORDERED[2:])], False),   # calls are not unioned
    ([done_call([1]), done_call()], True),
    ([done_call(ok=False), done_call(REORDERED[:2])], False),
], ids=["split_across_calls", "bad_then_good", "failed_match_and_ok_non_match"])
def test_ac29_each_call_is_matched_on_its_own(tmp_path, calls, correct):
    check_plan(tmp_path, DONE_EXPECTED, calls, correct)


def matching_and_wrong_calls(name):
    """(expected_input, matching(ok), non_matching_ok) for one tool."""
    if name == "make_plan":
        def matching(ok):
            content = {"feasible": True} if ok else {"error": "invalid_input", "message": "m"}
            return mk_call("make_plan", dict(PLAN_EXPECTED), ok, content)
        return PLAN_EXPECTED, matching, plan_call(start="AU2029")

    def matching(ok):
        # a failed call that still carries the right content id must not count
        return gc("cse332", ok, "CSE 332", name)
    return {"course_id": "CSE 332"}, matching, gc("CSE 311", True, "CSE 311", name)


ALL_TOOLS = ["get_course", "get_unlocks", "make_plan"]


@pytest.mark.parametrize("name", ALL_TOOLS)
@pytest.mark.parametrize("case,correct", [
    ("failed_match_only", False),
    ("failed_match_then_ok_match", True),
    ("ok_match_then_failed_match", True),
    ("ok_non_match_only", False),
    ("failed_match_and_ok_non_match", False),
    ("ok_non_match_and_failed_match", False),
])
def test_ac10_a_matching_call_must_be_ok_for_every_tool(tmp_path, name, case, correct):
    expected, matching, wrong = matching_and_wrong_calls(name)
    calls = {
        "failed_match_only": [matching(False)],
        "failed_match_then_ok_match": [matching(False), matching(True)],
        "ok_match_then_failed_match": [matching(True), matching(False)],
        "ok_non_match_only": [wrong],
        "failed_match_and_ok_non_match": [matching(False), wrong],
        "ok_non_match_and_failed_match": [wrong, matching(False)],
    }[case]
    item, d = tool_item_run(tmp_path, name, expected, calls)
    assert item["tool_choice_correct"] is True  # a failed call still counts as tool choice
    assert item["arguments_correct"] is correct
    assert d["tools"]["argument_accuracy"] == (1.0 if correct else 0.0)


# ------------------------------------------------------------------ other metric edges

def test_ac10_clarify_counts_in_clarify_rate_but_not_answered_or_refused(tmp_path):
    ans = scenario_a()
    ans[QF] = mk_answer(QF, "Which quarter?", "clarify", None, [], [], [], "ASK: Which quarter?")
    judge = RecordingJudge(['{"supported": 1, "total": 1}'] * 2, ['{"score": 5}'] * 2,
                           FAITHFULNESS_PROMPT, RELEVANCE_PROMPT)
    _, _, d = run(ans, tmp_path, judge)
    g = d["generation"]
    assert g["clarify_rate"] == 0.2  # 1 of 5 items
    assert g["n_answered"] == 2
    assert g["false_refusal_rate"] == 0.25  # clarify is not a refusal
    assert g["must_mention_coverage"] == 0.75  # (1.0 + 0.5) / 2
    assert len(judge.calls) == 4
    f1 = {i["id"]: i for i in d["items"]}["f1"]
    assert f1["status"] == "clarify" and f1["refusal_reason"] is None
    assert f1["must_mention_coverage"] is None and f1["faithfulness"] is None
    assert f1["search_hit"] is None  # search_knowledge was not called


def test_ac10_tool_item_coverage_uses_answer_must_mention_not_must_mention(tmp_path):
    q = "tool q?"
    tr = [tool_row("t1", q, "get_course", {"course_id": "CSE 332"},
                   answer_must=["CSE 311", "credits"], must=["\"never-in-answer\""])]
    ans = {q: mk_answer(q, "Needs cse 311 first.", "answered", None, [], [],
                        [mk_call("get_course", {"course_id": "CSE 332"}, True, {"id": "CSE 332"})])}
    g = write_jsonl(tmp_path / "g.jsonl", [gold_row("f0", "f0?", "fact", ["c"], [])])
    t = write_jsonl(tmp_path / "t.jsonl", tr)
    ans["f0?"] = mk_answer("f0?", "text [1]", "answered", None, [], [chunk_src(1, "c")],
                           [mk_call("search_knowledge", {"query": "x"})])
    d = evaluate_agent(load_gold(g), load_tool_gold(t), ScriptedAsk(ans), real_toolbox()).to_dict()
    items = {i["id"]: i for i in d["items"]}
    assert items["t1"]["must_mention_coverage"] == 0.5
    assert items["f0"]["must_mention_coverage"] is None  # no phrases -> skipped
    assert d["generation"]["must_mention_coverage"] == 0.5  # f0 is not in the mean
    assert d["generation"]["n_answered"] == 2


def test_ac10_all_metrics_none_when_nothing_applies(tmp_path):
    ans = {"r0?": mk_answer("r0?", "no", "refused", "llm", [], [], [], "REFUSE")}
    judge = judge_a()
    gold, _ = build_gold(tmp_path, [gold_row("r0", "r0?", "refuse")])
    d = evaluate_agent(gold, [], ScriptedAsk(ans), real_toolbox(), judge).to_dict()
    assert d["tools"]["n"] == 0
    assert d["tools"]["tool_choice_accuracy"] is None
    assert d["tools"]["argument_accuracy"] is None
    assert d["tools"]["refuse_without_tools"] == 1.0
    assert d["tools"]["step_limit_hits"] == 0
    assert d["retrieval"] == {"n": 0, "search_hit_rate": None}
    g = d["generation"]
    assert g["refusal_accuracy"] == 1.0
    assert g["false_refusal_rate"] is None
    assert g["clarify_rate"] == 0.0
    assert g["n_answered"] == 0
    assert g["must_mention_coverage"] is None
    assert g["faithfulness"] is None and g["answer_relevance"] is None
    assert judge.calls == []
    json.dumps(d)


def test_ac10_no_refuse_items_gives_none_for_refusal_metrics(tmp_path):
    gold_rows = [gold_row("f1", QF, "fact", ["c-a"], ["alpha"])]
    tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"}, ["CSE 311"])]
    ans = scenario_a()
    ans.pop(QR), ans.pop(QP), ans.pop(QT2)
    _, _, d = run(ans, tmp_path, gold_rows=gold_rows, tool_rows=tool_rows)
    assert d["generation"]["refusal_accuracy"] is None
    assert d["tools"]["refuse_without_tools"] is None
    assert d["generation"]["false_refusal_rate"] == 0.0


def test_ac10_rates_are_rounded_to_four_decimals(tmp_path):
    ans = scenario_a()
    _, _, d = run(ans, tmp_path, judge_a())
    for v in (d["generation"]["must_mention_coverage"], d["generation"]["faithfulness"]):
        assert v == round(v, 4)
    assert d["generation"]["faithfulness"] == 0.5833


def test_ac10_refuse_with_tool_calls_lowers_refuse_without_tools(tmp_path):
    gold_rows = [gold_row("r1", "ra?", "refuse"), gold_row("r2", "rb?", "refuse"),
                 gold_row("r3", "rc?", "refuse")]
    tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"}, ["x"])]
    call = mk_call("get_course", {"course_id": "CSE 332"})
    ans = {"ra?": mk_answer("ra?", "n", "refused", "llm", [], [], [], "REFUSE"),
           "rb?": mk_answer("rb?", "n", "refused", "llm", [], [], [call], "REFUSE"),
           "rc?": mk_answer("rc?", "n", "refused", "llm", [], [], [], "REFUSE"),
           QT1: mk_answer(QT1, "x [1]", "answered", None, [], [], [call])}
    _, _, d = run(ans, tmp_path, gold_rows=gold_rows, tool_rows=tool_rows)
    assert d["tools"]["refuse_without_tools"] == 0.6667
    assert d["tools"]["avg_tool_calls"] == 0.5  # 2 calls over 4 items
    assert d["tools"]["n"] == 1


def test_ac10_search_hit_counts_any_relevant_id_among_chunk_sources(tmp_path):
    gold_rows = [gold_row("f1", QF, "fact", ["c-a", "c-b"], []),
                 gold_row("f2", QP, "fact", ["c-q"], []),
                 gold_row("f3", QR, "fact", ["c-a"], [])]
    s_b = chunk_src(2, "c-b")
    tool_src = mk_source(1, "tool", "c-q", "T", None)  # a tool source never counts as a chunk
    ans = {QF: mk_answer(QF, "a [1]", "answered", None, [], [chunk_src(1, "zz"), s_b],
                         [mk_call("search_knowledge", {"query": "q"})]),
           QP: mk_answer(QP, "a [1]", "answered", None, [], [tool_src],
                         [mk_call("search_knowledge", {"query": "q"})]),
           QR: mk_answer(QR, "a [1]", "answered", None, [], [chunk_src(1, "c-a")],
                         [mk_call("get_course", {"course_id": "CSE 332"})])}
    tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"}, ["x"])]
    ans[QT1] = mk_answer(QT1, "x", "answered", None, [], [],
                         [mk_call("get_course", {"course_id": "CSE 332"}, True, {"id": "CSE 332"})])
    _, _, d = run(ans, tmp_path, gold_rows=gold_rows, tool_rows=tool_rows)
    items = {i["id"]: i for i in d["items"]}
    assert items["f1"]["search_hit"] is True
    assert items["f2"]["search_hit"] is False
    assert items["f3"]["search_hit"] is None  # search_knowledge never called
    assert d["retrieval"] == {"n": 2, "search_hit_rate": 0.5}
    assert items["f3"]["tool_choice_correct"] is False
    assert d["tools"]["n"] == 4
    assert d["tools"]["tool_choice_accuracy"] == 0.75  # f3 never called search_knowledge
    assert d["tools"]["argument_accuracy"] == 1.0


def test_ac10_clarify_on_a_refuse_item_is_not_a_refusal(tmp_path):
    gold_rows = [gold_row("r1", "ra?", "refuse"), gold_row("r2", "rb?", "refuse")]
    ans = {"ra?": mk_answer("ra?", "n", "refused", "llm", [], [], [], "REFUSE"),
           "rb?": mk_answer("rb?", "Which quarter?", "clarify", None, [], [], [],
                            "ASK: Which quarter?")}
    gold, _ = build_gold(tmp_path, gold_rows)
    d = evaluate_agent(gold, [], ScriptedAsk(ans), real_toolbox()).to_dict()
    g = d["generation"]
    assert g["refusal_accuracy"] == 0.5
    assert g["clarify_rate"] == 0.5
    assert g["n_answered"] == 0
    assert {i["id"]: i["status"] for i in d["items"]} == {"r1": "refused", "r2": "clarify"}


@pytest.mark.parametrize("reason", ["llm", "uncited", "step_limit"])
def test_ac10_refused_fact_item_that_searched_still_counts_in_retrieval(tmp_path, reason):
    gold_rows = [gold_row("f1", QF, "fact", ["c-a"], ["alpha"]),
                 gold_row("f2", QP, "fact", ["c-a"], ["alpha"])]
    search = mk_call("search_knowledge", {"query": "q"})
    ans = {QF: mk_answer(QF, "refusal", "refused", reason, [], [chunk_src(1, "c-a")], [search]),
           QP: mk_answer(QP, "refusal", "refused", reason, [], [chunk_src(1, "c-z")], [search])}
    gold, _ = build_gold(tmp_path, gold_rows)
    d = evaluate_agent(gold, [], ScriptedAsk(ans), real_toolbox()).to_dict()
    items = {i["id"]: i for i in d["items"]}
    assert items["f1"]["search_hit"] is True
    assert items["f2"]["search_hit"] is False
    assert d["retrieval"] == {"n": 2, "search_hit_rate": 0.5}
    assert d["generation"]["false_refusal_rate"] == 1.0


def test_ac10_expected_tool_need_only_be_called_at_least_once(tmp_path):
    gold_rows = [gold_row("f1", QF, "fact", ["c-a"], [])]
    tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"}, ["x"])]
    search = mk_call("search_knowledge", {"query": "q"})
    course = mk_call("get_course", {"course_id": "CSE 332"}, True, {"id": "CSE 332"})
    ans = {QF: mk_answer(QF, "a [2]", "answered", None, [], [chunk_src(2, "c-a")],
                         [course, search]),
           QT1: mk_answer(QT1, "x [1]", "answered", None, [], [], [search, course])}
    _, _, d = run(ans, tmp_path, gold_rows=gold_rows, tool_rows=tool_rows)
    items = {i["id"]: i for i in d["items"]}
    assert items["f1"]["tools_called"] == ["get_course", "search_knowledge"]
    assert items["f1"]["tool_choice_correct"] is True
    assert items["f1"]["search_hit"] is True
    assert items["t1"]["tools_called"] == ["search_knowledge", "get_course"]
    assert items["t1"]["tool_choice_correct"] is True
    assert items["t1"]["arguments_correct"] is True
    assert d["tools"]["tool_choice_accuracy"] == 1.0
    assert d["tools"]["argument_accuracy"] == 1.0


# ------------------------------------------------------------------ judge parsing

def single_item_run(tmp_path, faith, rel):
    gold_rows = [gold_row("f1", QF, "fact", ["c-a"], [])]
    tool_rows = [tool_row("t1", QT1, "get_course", {"course_id": "CSE 332"}, ["x"])]
    ans = {QF: mk_answer(QF, "a [1]", "answered", None, [], [chunk_src(1, "c-a")],
                         [mk_call("search_knowledge", {"query": "q"})]),
           QT1: mk_answer(QT1, "refused", "refused", "llm", [], [], [], "REFUSE")}
    judge = RecordingJudge([faith], [rel], FAITHFULNESS_PROMPT, RELEVANCE_PROMPT)
    _, _, d = run(ans, tmp_path, judge, gold_rows, tool_rows)
    return d, judge


def test_ac10_judge_parse_ok_cases(tmp_path):
    d, judge = single_item_run(tmp_path, '{"supported": 3, "total": 4}', '{"score": 5}')
    assert d["generation"]["faithfulness"] == 0.75
    assert d["generation"]["answer_relevance"] == 1.0
    assert d["generation"]["judge_errors"] == 0
    assert len(judge.calls) == 2


def test_ac10_judge_zero_total_is_one(tmp_path):
    d, _ = single_item_run(tmp_path, '{"supported": 0, "total": 0}', '{"score": 1}')
    assert d["generation"]["faithfulness"] == 1.0
    assert d["generation"]["answer_relevance"] == 0.0


@pytest.mark.parametrize("bad", ["not json", '{"supported": 5, "total": 4}',
                                 '{"supported": -1, "total": 2}',
                                 '{"supported": true, "total": 1}', '{"supported": 1}'])
def test_ac10_bad_faithfulness_reply_is_a_judge_error(tmp_path, bad):
    d, _ = single_item_run(tmp_path, bad, '{"score": 3}')
    g = d["generation"]
    assert g["faithfulness"] is None
    assert g["answer_relevance"] == 0.5
    assert g["judge_errors"] == 1
    assert d["items"][0]["faithfulness"] is None


@pytest.mark.parametrize("bad", ["nope", '{"score": 6}', '{"score": 0}', '{"score": true}',
                                 '{"score": 2.5}'])
def test_ac10_bad_relevance_reply_is_a_judge_error(tmp_path, bad):
    d, _ = single_item_run(tmp_path, '{"supported": 1, "total": 1}', bad)
    g = d["generation"]
    assert g["answer_relevance"] is None
    assert g["faithfulness"] == 1.0
    assert g["judge_errors"] == 1


@pytest.mark.parametrize("score,value", [(1, 0.0), (2, 0.25), (3, 0.5), (4, 0.75), (5, 1.0)])
def test_ac10_relevance_scale_boundaries(tmp_path, score, value):
    d, _ = single_item_run(tmp_path, '{"supported": 1, "total": 1}', '{"score": %d}' % score)
    assert d["generation"]["answer_relevance"] == value


def test_ac10_both_judge_replies_bad_counts_two_errors(tmp_path):
    d, _ = single_item_run(tmp_path, "x", "y")
    assert d["generation"]["judge_errors"] == 2
    assert d["generation"]["faithfulness"] is None
    assert d["generation"]["answer_relevance"] is None


# ------------------------------------------------------------------ propagation

class BoomAsk:
    def __init__(self, exc):
        self.exc = exc

    def __call__(self, q):
        raise self.exc


@pytest.mark.parametrize("exc", [LLMError("x"), LLMNotConfigured("y")])
def test_ac10_ask_errors_propagate(tmp_path, exc):
    gold, tgold = build_gold(tmp_path)
    with pytest.raises(type(exc)):
        evaluate_agent(gold, tgold, BoomAsk(exc), real_toolbox())


@pytest.mark.parametrize("exc", [LLMError("x"), LLMNotConfigured("y")])
def test_ac10_judge_errors_propagate(tmp_path, exc):
    def judge(system, user):
        raise exc

    gold, tgold = build_gold(tmp_path)
    with pytest.raises(type(exc)):
        evaluate_agent(gold, tgold, ScriptedAsk(scenario_a()), real_toolbox(), judge)
