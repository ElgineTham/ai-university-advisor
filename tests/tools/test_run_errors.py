"""run() error handling and invariants: AC-12, 13, 15, 16, 17."""
import copy
import json

import pytest

from advisor.tools import TOOL_NAMES, Toolbox
from tools_helpers import FakeRetriever, call, expect_err, two_retrieved

VALID = {
    "get_course": {"course_id": "CSE 332"},
    "get_unlocks": {"course_id": "CSE 332"},
    "make_plan": {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18},
    "search_knowledge": {"query": "admission requirements"},
}


@pytest.fixture
def tbx():
    return Toolbox(retriever=FakeRetriever(two_retrieved()))


@pytest.mark.parametrize("name", ["get_grades", None, "", "GET_COURSE", " get_course",
                                  "get_course ", 5, ["get_course"], ("get_course",),
                                  {"a": 1}, b"get_course", 1.5, True])
def test_ac15_unknown_tool(tbx, name):
    expect_err(call(tbx, name, {}), "unknown_tool")
    expect_err(call(tbx, name, {"course_id": "CSE 332"}), "unknown_tool")


@pytest.mark.parametrize("name", TOOL_NAMES)
@pytest.mark.parametrize("bad", [None, [], "CSE 332", 5, 1.5, True, ("a",), [{"course_id": "CSE 332"}]])
def test_ac16_non_dict_input(tbx, name, bad):
    expect_err(call(tbx, name, bad), "invalid_input")


@pytest.mark.parametrize("bad", [None, [], "CSE 332", 5, 1.5, True, ("a",), {}])
@pytest.mark.parametrize("name", ["nope", "get_grades", "", None])
def test_ac15_unknown_name_checked_before_input(tbx, name, bad):
    """run checks name first, then input: unknown name + non-dict input -> unknown_tool."""
    expect_err(call(tbx, name, bad), "unknown_tool")


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_ac17_empty_input_missing_required(tbx, name):
    expect_err(call(tbx, name, {}), "invalid_input")


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_ac17_extra_key(tbx, name):
    inp = dict(VALID[name], x=1)
    before = copy.deepcopy(inp)
    expect_err(call(tbx, name, inp), "invalid_input")
    assert inp == before


@pytest.mark.parametrize("name,inp", [
    ("get_course", {"course_id": 332}),
    ("get_course", {"course_id": None}),
    ("get_course", {"course_id": ["CSE 332"]}),
    ("get_course", {"course_id": True}),
    ("get_unlocks", {"course_id": 332}),
    ("get_unlocks", {"course_id": None}),
    ("get_unlocks", {"course_id": {"id": "CSE 332"}}),
    ("get_course", {"course_id": "CSE 332", "x": 1}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": "18"}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": True}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "include_summer": "yes"}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "completed": "CSE 121"}),
    ("search_knowledge", {"query": 5}),
])
def test_ac17_wrong_types(tbx, name, inp):
    before = copy.deepcopy(inp)
    expect_err(call(tbx, name, inp), "invalid_input")
    assert inp == before


def test_ac17_bool_is_not_an_integer_for_max_credits_false_too(tbx):
    inp = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": False}
    expect_err(call(tbx, "make_plan", inp), "invalid_input")


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_ac12_equal_calls_equal_results_and_input_unchanged(tbx, name):
    inp = copy.deepcopy(VALID[name])
    before = copy.deepcopy(inp)
    r1 = call(tbx, name, inp)
    assert inp == before
    r2 = call(tbx, name, inp)
    assert inp == before
    assert r1.ok is True and r2.ok is True
    assert r1.content == r2.content


def test_ac12_equal_across_toolbox_instances():
    a = Toolbox().run("get_course", {"course_id": "cse 332"})
    b = Toolbox().run("get_course", {"course_id": "cse 332"})
    assert a == b


def test_ac12_mutating_result_does_not_affect_later_results(tbx):
    r1 = call(tbx, "make_plan", VALID["make_plan"])
    snapshot = copy.deepcopy(r1.content)
    r1.content["plan"]["quarters"].clear()
    r1.content["feasible"] = "mutated"
    r2 = call(tbx, "make_plan", VALID["make_plan"])
    assert r2.content == snapshot


@pytest.mark.parametrize("name,inp", [
    ("get_course", {"course_id": "cse 332 "}),
    ("get_unlocks", {"course_id": "  e e 271"}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18,
                   "completed": ["cse121", "nope"], "area_credits": None}),
    ("make_plan", {"start": "AU2026", "graduate_by": "SP2027", "completed": []}),
    ("search_knowledge", {"query": "  hi  "}),
    ("get_course", {"course_id": "CSE 999"}),
])
def test_ac12_input_not_mutated(tbx, name, inp):
    before = copy.deepcopy(inp)
    call(tbx, name, inp)
    assert inp == before


def test_ac13_content_is_json_serializable_for_every_outcome(tbx):
    cases = [
        ("get_course", {"course_id": "CSE 332"}), ("get_course", {"course_id": "x"}),
        ("get_unlocks", {"course_id": "CSE 311"}), ("get_unlocks", {}),
        ("make_plan", VALID["make_plan"]),
        ("make_plan", {"start": "AU2026", "graduate_by": "SP2027"}),
        ("make_plan", {"start": "bad", "graduate_by": "SP2027"}),
        ("search_knowledge", VALID["search_knowledge"]),
        ("nope", {}), (None, None),
    ]
    for name, inp in cases:
        res = call(tbx, name, inp)
        dumped = json.dumps(res.content, allow_nan=False)
        assert json.loads(dumped) == res.content


def test_ok_flag_matches_outcomes(tbx):
    assert call(tbx, "get_course", {"course_id": "CSE 332"}).ok is True
    assert call(tbx, "get_course", {"course_id": "nope 1"}).ok is False


def test_run_never_raises_on_weird_inputs(tbx):
    weird = [float("nan"), float("inf"), {"course_id": float("nan")}, {1: 2}, {None: 1},
             object(), {"course_id": object()}, {"query": object()}, [[]], {"completed": [[]]},
             {"start": "AU2026", "graduate_by": "SP2030", "completed": [object()]},
             {"start": "AU2026", "graduate_by": "SP2030", "completed": ["\ud800"]},
             {"start": "AU2026", "graduate_by": "SP2030", "area_credits": {1: 2}},
             {"start": "AU2026", "graduate_by": "SP2030", "total_credits_earned": None,
              "area_credits": [{1: 2}]}]
    for name in list(TOOL_NAMES) + [None, 3, "zzz"]:
        for w in weird:
            res = tbx.run(name, w)
            assert res.ok in (True, False)
            json.dumps(res.content, allow_nan=False)
