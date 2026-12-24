"""Shared helpers for tests/credits (spec: specs/total-credits.md, with the tool input of
specs/credit-logic-in-code.md). No network, no real model."""
import copy
import json
import sys
from pathlib import Path

from advisor.planner import InfeasiblePlanError, load_catalog, make_plan
from real_catalog import REAL_PATH

ROOT = Path(__file__).resolve().parents[2]
CATALOG = REAL_PATH
REAL = load_catalog(CATALOG)

FOUR = ["CSE 121", "CSE 122", "MATH 124", "MATH 125"]  # 4 + 4 + 5 + 5 = 18 credits
BASE = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}


def request(total=None, completed=FOUR, areas=None, **over):
    inp = dict(BASE, completed=list(completed), total_credits_earned=total)
    if areas is not None:
        inp.update(credit_inputs(areas))
    inp.update(over)
    return inp


def credit_inputs(areas):
    """{code: n} as extra area_credits, and "TOTAL" as other_credits."""
    out = {"area_credits": [{"area": a, "credits": n, "source": "extra"}
                            for a, n in areas.items() if a != "TOTAL"]}
    if "TOTAL" in areas:
        out["other_credits"] = areas["TOTAL"]
    return out


def run(tb, inp):
    """A successful make_plan call; the input must come back untouched."""
    before = copy.deepcopy(inp)
    res = tb.run("make_plan", inp)
    assert res.ok is True, res.content
    assert inp == before, "input was mutated"
    json.dumps(res.content, allow_nan=False)
    return res.content


def reject(tb, inp):
    before = copy.deepcopy(inp)
    res = tb.run("make_plan", inp)
    assert res.ok is False, res.content
    assert set(res.content) == {"error", "message"}, res.content
    assert res.content["error"] == "invalid_input", res.content
    assert inp == before, "input was mutated"
    return res.content["message"]


def earned(total, listed, other, not_used_yet):
    return {"total": total, "from_listed_courses": listed, "other": other,
            "not_used_yet": not_used_yet}


def reference(completed_credits, completed=FOUR, start="AU2026", graduate_by="SP2030",
              max_credits=18, include_summer=False):
    """The planner called directly: the plan the spec says the tool must return."""
    return make_plan(REAL, start, graduate_by, completed=list(completed),
                     max_credits=max_credits, include_summer=include_summer,
                     completed_credits=copy.deepcopy(completed_credits)).to_dict()


def lowest_limits(completed_credits, completed=FOUR):
    out = {}
    for key, summer in (("without_summer", False), ("with_summer", True)):
        out[key] = None
        for mc in range(1, 21):
            try:
                reference(completed_credits, completed, max_credits=mc, include_summer=summer)
            except InfeasiblePlanError:
                continue
            out[key] = mc
            break
    return out


def electives(plan):
    return sum(q["slots"].count("ELECTIVE") for q in plan["quarters"])


def planner_calls(fn):
    """Run fn() and record every entry into advisor.planner.make_plan, however it was
    imported. Returns (fn's result, the completed_credits of each call)."""
    code = make_plan.__code__
    seen = []

    def profile(frame, event, arg):
        if event == "call" and frame.f_code is code:
            seen.append(copy.deepcopy(frame.f_locals.get("completed_credits")))

    old = sys.getprofile()
    sys.setprofile(profile)
    try:
        result = fn()
    finally:
        sys.setprofile(old)
    return result, seen
