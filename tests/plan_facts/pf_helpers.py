"""Shared helpers for tests/plan_facts (spec: specs/plan-facts.md). No network, no real model."""
import copy
import json
from pathlib import Path

from advisor.planner import InfeasiblePlanError, InputError, load_catalog, make_plan

ROOT = Path(__file__).resolve().parents[2]
REAL_PATH = ROOT / "data" / "uw_cs_bs.json"

FACT_KEYS = {"credit_limit", "include_summer", "lowest_credit_limit", "last_course_quarter",
             "last_quarter", "heaviest_quarter_credits", "summer_quarters", "earned_credits"}

BASE = {"start": "AU2026", "graduate_by": "SP2030"}


def limits(without, with_):
    return {"without_summer": without, "with_summer": with_}


def tool_input(inp):
    """`inp` as the tool takes it: with total_credits_earned, null unless the test sets it
    (specs/total-credits.md). Always a new dict; /plan and the planner don't take the key."""
    return {"total_credits_earned": None, **inp}


def run(tb, inp):
    """A successful make_plan call. Checks the invariants of every ok result."""
    before = copy.deepcopy(inp)
    sent = tool_input(inp)
    res = tb.run("make_plan", sent)
    assert res.ok is True, res.content
    assert inp == before and sent == tool_input(before), "input was mutated"
    content = res.content
    assert json.loads(json.dumps(content, allow_nan=False)) == content
    check_facts_shape(content["facts"])
    return content


def check_facts_shape(f):
    assert set(f) == FACT_KEYS
    assert type(f["credit_limit"]) is int
    assert type(f["include_summer"]) is bool
    low = f["lowest_credit_limit"]
    assert set(low) == {"without_summer", "with_summer"}
    for v in low.values():
        assert v is None or (type(v) is int and 1 <= v <= 20), low
    for k in ("last_course_quarter", "last_quarter"):
        assert f[k] is None or type(f[k]) is str
    h = f["heaviest_quarter_credits"]
    assert h is None or type(h) is int
    assert set(f["earned_credits"]) == {"total", "from_listed_courses", "other", "not_used_yet"}
    assert type(f["summer_quarters"]) is list
    assert all(type(t) is str for t in f["summer_quarters"])


def brute_lowest(catalog, start, graduate_by, **kwargs):
    """AC-4 reference: the smallest max_credits in 1..20 the planner accepts, per summer value."""
    out = {}
    for key, summer in (("without_summer", False), ("with_summer", True)):
        out[key] = None
        for mc in range(1, 21):
            try:
                make_plan(catalog, start, graduate_by, max_credits=mc, include_summer=summer,
                          **copy.deepcopy(kwargs))
            except InfeasiblePlanError:
                continue
            except InputError:
                break
            out[key] = mc
            break
    return out


def derived_facts(content):
    """AC-5 reference: the plan-dependent facts, recomputed from the returned result."""
    if not content["feasible"]:
        return {"last_course_quarter": None, "last_quarter": None,
                "heaviest_quarter_credits": None, "summer_quarters": []}
    qs = content["plan"]["quarters"]
    with_courses = [q["term"] for q in qs if q["courses"]]
    used = [q["term"] for q in qs if q["courses"] or q.get("slots")]
    return {"last_course_quarter": with_courses[-1] if with_courses else None,
            "last_quarter": used[-1] if used else None,
            "heaviest_quarter_credits": max((q["credits"] for q in qs), default=0),
            "summer_quarters": [t for t in used if t.startswith("SU")]}


def real_catalog():
    return load_catalog(REAL_PATH)


ALL_AU_WI_SP_SU = ["AU", "WI", "SP", "SU"]


def _c(prereqs=(), credits=4, offered=ALL_AU_WI_SP_SU, **extra):
    d = {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
         "offered": list(offered), "offered_verified": True}
    d.update(extra)
    return d


def small_data():
    """A chain A -> B -> C plus a summer-only course D."""
    return {"courses": {"A 100": _c(credits=5), "B 100": _c([["A 100"]], credits=3),
                        "C 100": _c([["B 100"]], credits=4), "D 100": _c(credits=2, offered=["SU"])},
            "degree": {"name": "Small",
                       "requirements": [{"type": "all_of", "courses": ["C 100"]}]}}


def summer_only_data():
    d = small_data()
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["C 100", "D 100"]}]
    return d


def gen_ed_data():
    """small_data with gen-ed slots, so a plan can consist of slots only."""
    d = small_data()
    d["gen_ed"] = {"slot_credits": 5, "total_credits": 25,
                   "categories": [{"code": "DIV", "name": "Diversity", "credits": 5}]}
    return d


def write(tmp_path, data, name="cat.json"):
    p = Path(tmp_path) / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p
