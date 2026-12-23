"""No double counting of completed courses (spec: specs/completed-credits.md), AC-2 to AC-4.
The AC-1 description sentence was replaced by specs/credit-logic-in-code.md."""
import copy

import pytest

from tools_helpers import call, expect_err

BASE = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}
DONE = ["PHYS 121", "MATH 124"]

# ------------------------------------------------------------------ AC-2, AC-4

def _plan(tb, **extra):
    res = call(tb, "make_plan", dict(BASE, **copy.deepcopy(extra)))
    assert res.ok is True, res.content
    assert res.content["feasible"] is True
    return res.content["plan"]


def _slots(plan, code):
    return sum(q["slots"].count(code) for q in plan["quarters"])


def test_ac2_completed_courses_are_counted_without_completed_credits(tb):
    none = _plan(tb, completed=[])
    done = _plan(tb, completed=DONE)
    assert none["total_credits"] == 180
    assert done["total_credits"] == 170
    assert done["ignored_completed"] == []
    assert not set(DONE) & {c for q in done["quarters"] for c in q["courses"]}
    assert _slots(done, "NSc") <= _slots(none, "NSc")


def test_ac4_credits_from_elsewhere_still_count(tb):
    extra = [{"area": "SSc", "credits": 20, "source": "extra"}]
    assert _plan(tb, completed=DONE, area_credits=extra)["total_credits"] == 150


# ------------------------------------------------------------------ AC-3 (light)
# Bad types and unknown areas are covered in test_plan.py (test_ac17_make_plan_bad_shapes) and
# tests/credit_logic/test_cl_tool.py.

def test_ac3_negative_area_credits_still_rejected(tb):
    extra = [{"area": "SSc", "credits": -1, "source": "extra"}]
    expect_err(call(tb, "make_plan", dict(BASE, area_credits=extra)), "invalid_input")
