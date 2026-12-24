"""Section 1: advisor.plan_table.plan_table (AC-1, AC-2, AC-12)."""
import copy
import functools
import importlib
import inspect

import pytest

from advisor.planner import InfeasiblePlanError, InputError, load_catalog, make_plan

from direct_helpers import (HEADER, ONE, SEPARATOR, content, parse, plan_input, plan_table,
                            plans_of, render)
from tools_helpers import CATALOG


def mk_plan(*quarters, total=0):
    return {"degree_name": "X", "ignored_completed": [], "total_credits": total,
            "quarters": [{"term": t, "courses": list(c), "slots": list(s), "credits": n}
                         for t, c, s, n in quarters]}


def test_contract_signature():
    mod = importlib.import_module("advisor.plan_table")
    params = inspect.signature(mod.plan_table).parameters
    assert list(params) == ["plan", "n", "names"]  # names: specs/major-choice.md, section 3
    assert params["names"].default is None


def test_ac1_exact_rows_for_the_spec_example():
    plan = content(ONE)["plan"]
    lines = plan_table(plan, 1).split("\n")
    assert lines[0] == "| Quarter | Courses | Credits |"
    assert lines[1] == "|---|---|---|"
    assert lines[2] == ("| Autumn 2026 | CSE 122, MATH 124, MATH 208, 1 English Composition (C) "
                        "course | 18 |")
    assert "| Winter 2030 | 3 free electives | 15 |" in lines
    assert lines[-1] == "| **Total** | | **176** [1] |"
    assert [line.split(" | ")[0] for line in lines[2:-1]] == [
        "| Autumn 2026", "| Winter 2027", "| Spring 2027", "| Autumn 2027", "| Winter 2028",
        "| Spring 2028", "| Autumn 2028", "| Winter 2029", "| Spring 2029", "| Autumn 2029",
        "| Winter 2030", "| Spring 2030"]
    assert plan_table(plan, 1) == render(plan, 1)


@pytest.mark.parametrize("n", [1, 2, 9, 12])
def test_contract_returns_str_with_the_source_number_and_no_outer_newlines(n):
    out = plan_table(content(ONE)["plan"], n)
    assert isinstance(out, str) and out == out.strip("\n")
    assert out.endswith(f"**176** [{n}] |")


def test_contract_is_pure():
    plan = content(ONE)["plan"]
    before = copy.deepcopy(plan)
    assert plan_table(plan, 1) == plan_table(plan, 1)
    assert plan == before


# ---------------------------------------------------------------- AC-2: real plans

FOUR = ["CSE 121", "CSE 122", "MATH 124", "MATH 125"]
SWEEP = [dict(start=s, graduate_by=g, max_credits=m, include_summer=su, completed=list(c))
         for s, g in (("AU2026", "SP2030"), ("WI2027", "SP2031"), ("AU2026", "SP2029"))
         for m in (12, 15, 18)
         for su in (False, True)
         for c in ((), ("CSE 121",), tuple(FOUR))]


def assert_reads_back(plan, n):
    out = plan_table(plan, n)
    rows, total, source = parse(out)
    expected = []
    for q in plan["quarters"]:
        if not q["courses"] and not q["slots"]:
            continue
        slots = {}
        for code in q["slots"]:
            slots[code] = slots.get(code, 0) + 1
        expected.append((q["term"], q["courses"], slots, q["credits"]))
    assert rows == expected
    assert [list(r[2]) for r in rows] == [list(e[2]) for e in expected]  # first appearance
    assert (total, source) == (plan["total_credits"], n)
    assert out == render(plan, n)


@functools.lru_cache(maxsize=None)
def catalog():
    return load_catalog(CATALOG)


def test_ac2_many_planner_plans_read_back():
    done, summers = 0, 0
    areas = [None, {"SSc": 10, "A&H": 5}, {"TOTAL": 45}]
    for i, kw in enumerate(SWEEP):
        kw = dict(kw)
        try:
            plan = make_plan(catalog(), kw.pop("start"), kw.pop("graduate_by"),
                             completed_credits=copy.deepcopy(areas[i % 3]), **kw).to_dict()
        except (InfeasiblePlanError, InputError):
            continue
        assert_reads_back(plan, 1 + i % 4)
        done += 1
        summers += any(q["term"].startswith("SU") and (q["courses"] or q["slots"])
                       for q in plan["quarters"])
    assert done >= 25 and summers >= 5, (done, summers)


@pytest.mark.parametrize("over", [
    {}, {"completed": FOUR}, {"include_summer": True}, {"max_credits": 10},
    {"max_credits": 15, "include_summer": True},
    {"graduate_by": "SP2029", "max_credits": 10, "completed": ["CSE 121", "MATH 124"]},
    {"total_credits_earned": 60, "completed": FOUR},
], ids=repr)
def test_ac2_toolbox_plans_and_option_plans_read_back(over):
    found = plans_of(plan_input(**over))
    assert found, over
    for plan, _, _ in found:
        assert_reads_back(plan, 3)


# ---------------------------------------------------------------- AC-12 and section 1 rules

def rows_of(plan):
    return plan_table(plan, 1).split("\n")[2:-1]


@pytest.mark.parametrize("plan", [mk_plan(), mk_plan(("AU2026", [], [], 0),
                                                     ("SU2027", [], [], 0))],
                         ids=["no_quarters", "only_empty_quarters"])
def test_ac12_no_rows_gives_header_and_total_only(plan):
    assert plan_table(plan, 2) == "\n".join(
        [HEADER, SEPARATOR, "| **Total** | | **0** [2] |"])


def test_ac12_empty_quarters_are_left_out_and_order_is_the_plans():
    plan = mk_plan(("AU2026", ["CSE 121"], [], 4), ("WI2027", [], [], 0),
                   ("SP2027", [], ["W"], 5), total=9)
    assert rows_of(plan) == ["| Autumn 2026 | CSE 121 | 4 |",
                             "| Spring 2027 | 1 Writing (W) course | 5 |"]


def test_ac12_all_four_quarter_names_and_summer():
    plan = mk_plan(("WI2027", ["A 1"], [], 1), ("SP2027", ["A 2"], [], 2),
                   ("SU2027", ["A 3"], [], 3), ("AU2027", ["A 4"], [], 4), total=10)
    assert [r.split(" | ")[0] for r in rows_of(plan)] == [
        "| Winter 2027", "| Spring 2027", "| Summer 2027", "| Autumn 2027"]


def test_ac12_one_course_and_course_order_is_kept():
    assert rows_of(mk_plan(("AU2026", ["CSE 121"], [], 4), total=4)) == [
        "| Autumn 2026 | CSE 121 | 4 |"]
    assert rows_of(mk_plan(("AU2026", ["MATH 124", "CSE 121"], [], 9), total=9)) == [
        "| Autumn 2026 | MATH 124, CSE 121 | 9 |"]


@pytest.mark.parametrize("code,name", [
    ("C", "English Composition (C)"), ("RSN", "Reasoning (RSN)"), ("W", "Writing (W)"),
    ("A&H", "Arts and Humanities (A&H)"), ("SSc", "Social Sciences (SSc)"),
    ("NSc", "Natural Sciences (NSc)"), ("AoI", "Areas of Inquiry (AoI)"),
    ("DIV", "Diversity (DIV)"), ("XYZ", "XYZ")])
@pytest.mark.parametrize("count", [1, 2, 3])
def test_contract_slot_names_and_plurals(code, name, count):
    word = "course" if count == 1 else "courses"
    assert rows_of(mk_plan(("AU2026", [], [code] * count, 5), total=5)) == [
        f"| Autumn 2026 | {count} {name} {word} | 5 |"]


@pytest.mark.parametrize("count,expected", [(1, "1 free elective"), (2, "2 free electives")])
def test_contract_free_elective_wording(count, expected):
    assert rows_of(mk_plan(("AU2026", [], ["ELECTIVE"] * count, 5), total=5)) == [
        f"| Autumn 2026 | {expected} | 5 |"]


def test_contract_courses_first_then_groups_in_order_of_first_appearance():
    plan = mk_plan(("AU2026", ["CSE 401"], ["W", "A&H", "ELECTIVE", "W", "XYZ", "A&H"], 18),
                   total=18)
    assert rows_of(plan) == [
        "| Autumn 2026 | CSE 401, 2 Writing (W) courses, 2 Arts and Humanities (A&H) courses, "
        "1 free elective, 1 XYZ course | 18 |"]


def test_contract_total_is_the_plans_total_not_a_sum_of_rows():
    out = plan_table(mk_plan(("AU2026", ["CSE 121"], [], 4), total=999), 1)
    assert out.split("\n")[-1] == "| **Total** | | **999** [1] |"
