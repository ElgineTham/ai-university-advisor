"""An oracle written from specs/credit-logic-in-code.md (sections 2 and 3), built on the planner
called directly. Nothing here looks at how the tool does it. No network, no real model."""
import copy
import functools
import json
import re
import sys

from advisor.planner import InfeasiblePlanError, InputError, make_plan
from pf_helpers import brute_lowest, derived_facts, real_catalog

REAL = real_catalog()
RAW = __import__("real_catalog").real_data()
COURSES = RAW["courses"]
CATEGORIES = [c["code"] for c in RAW["gen_ed"]["categories"]]
NAMES = {c["code"]: c["name"] for c in RAW["gen_ed"]["categories"]}

FOUR = ["CSE 121", "CSE 122", "MATH 124", "MATH 125"]  # 18 credits, all NSc
SIX = FOUR + ["PHYS 121", "CHEM 142"]                  # 28 credits, all NSc
WINDOW = {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}

T1 = ("You said you have {0} credits in total, but the courses you listed already add up to "
      "{1}. Which is right?")
T2 = ("You said you have {0} credits in total, but the courses you listed and your other "
      "credits add up to {1}. Which is right?")
T3 = ("You said you have {0} credits on top of your courses, but the areas you named add up "
      "to {1}. Which is right?")
T4 = "Are your {0} credits from the courses you listed, or extra credits on top of them?"


def item(area, credits, source):
    return {"area": area, "credits": credits, "source": source}


def request(completed=SIX, total=None, areas=None, other=None, **over):
    inp = dict(WINDOW, completed=list(completed), total_credits_earned=total, **over)
    if areas is not None:
        inp["area_credits"] = [item(*a) for a in areas]
    if other is not None:
        inp["other_credits"] = other
    return inp


def canon(entry):
    key = re.sub(r"[\s-]", "", entry).upper()
    return next((c for c in COURSES if c.replace(" ", "") == key), entry)


def known(completed):
    return {canon(c) for c in completed} & set(COURSES)


def listed_credits(completed):
    return sum(COURSES[c]["credits"] for c in known(completed))


def in_area(completed, area):
    return sum(COURSES[c]["credits"] for c in known(completed)
               if area in (COURSES[c].get("gen_ed") or []))


def _settings(inp):
    return {"completed": [canon(c) for c in inp.get("completed", [])],
            "max_credits": inp.get("max_credits", 15),
            "include_summer": inp.get("include_summer", False),
            "starting_points": inp.get("starting_points")}


def plan_with(inp, credits, **over):
    s = _settings(inp)
    s.update(over)
    return make_plan(REAL, inp["start"], inp["graduate_by"],
                     completed_credits=copy.deepcopy(credits), **s).to_dict()


def outcome(inp, credits):
    """What step 4 compares: the plan, or the unscheduled lists."""
    try:
        return "plan", plan_with(inp, credits)
    except InfeasiblePlanError as e:
        return "infeasible", (tuple(e.unscheduled), tuple(e.unscheduled_slots))


def decide(inp):
    """Steps 1 to 4. Returns {"ask": text} or what the planner gets and what N4 reports."""
    completed = inp.get("completed", [])
    total, other = inp.get("total_credits_earned"), inp.get("other_credits")
    listed = listed_credits(completed)
    unknown = any(canon(c) not in COURSES for c in completed)
    if total is not None and total < listed:
        return {"ask": T1.format(total, listed)}
    room = total - listed if total is not None else other
    sums = {}
    for a in inp.get("area_credits") or []:
        sums.setdefault(a["area"], {"included": 0, "extra": 0, "unclear": 0})
        sums[a["area"]][a["source"]] += a["credits"]
    sure, undecided, not_added = {}, {}, {}
    for area in (c for c in CATEGORIES if c in sums):
        s = sums[area]
        have = in_area(completed, area)
        inc_in = min(s["included"], have)
        unc_in = min(s["unclear"], have - inc_in)
        inc_out, unc_out = s["included"] - inc_in, s["unclear"] - unc_in
        drop_inc_out = room is None and not unknown
        sure[area] = s["extra"] + unc_out + (0 if drop_inc_out else inc_out)
        undecided[area] = unc_in
        not_added[area] = inc_in + unc_in + (inc_out if drop_inc_out else 0)
    total_sure = sum(sure.values())
    if room is not None and total_sure > room:
        if total is not None:
            return {"ask": T2.format(total, listed + total_sure)}
        return {"ask": T3.format(other, total_sure)}

    def passed(extra):
        cc = {a: v for a, v in extra.items() if v}
        if room is not None:
            cc["TOTAL"] = room
        return cc or None

    none_added = passed(sure)
    all_added = passed({a: sure[a] + undecided[a] for a in sure})
    total_undecided = sum(undecided.values())
    compared = False
    if total_undecided and not (room is not None and total_sure + total_undecided > room):
        compared = True
        if outcome(inp, none_added) != outcome(inp, all_added):
            parts = [f"{sums[a]['unclear']} {NAMES[a]}" for a in undecided if undecided[a]]
            named = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
            return {"ask": T4.format(named), "parts": parts}
    return {"ask": None, "credits": none_added, "all_added": all_added, "compared": compared,
            "areas": sum(v for v in sure.values()),
            "not_added": {a: n for a, n in not_added.items() if n}}


@functools.lru_cache(maxsize=None)
def _lowest(key):
    start, end, kwargs = json.loads(key)
    return brute_lowest(REAL, start, end, **kwargs)


def lowest_limits(inp, credits):
    s = _settings(inp)
    kwargs = {"completed": s["completed"], "starting_points": s["starting_points"],
              "completed_credits": credits}
    return dict(_lowest(json.dumps([inp["start"], inp["graduate_by"], kwargs])))


def options(inp, credits, lowest):
    asked, summer_asked = inp.get("max_credits", 15), inp.get("include_summer", False)
    out = []
    for key, summer in (("without_summer", False), ("with_summer", True)):
        limit = lowest[key]
        if limit is None:
            continue
        if summer and limit <= asked:
            limit = asked
        if (limit, summer) == (asked, summer_asked):
            continue
        entry = {"credit_limit": limit, "include_summer": summer, "plan": None, "facts": None}
        if not (limit > 18 and limit > asked):
            try:
                plan = plan_with(inp, credits, max_credits=limit, include_summer=summer)
            except (InfeasiblePlanError, InputError):
                continue
            entry["plan"] = plan
            entry["facts"] = derived_facts({"feasible": True, "plan": plan})
        out.append(entry)
    return out


def earned(inp, decision, plan):
    listed = listed_credits(inp.get("completed", []))
    cc = decision["credits"] or {}
    areas = decision["areas"]
    other = cc["TOTAL"] if "TOTAL" in cc else areas
    unused = None
    if plan is not None:
        electives = sum(q["slots"].count("ELECTIVE") for q in plan["quarters"])
        unused = 0 if electives else max(
            0, min(other - areas, listed + other + plan["total_credits"] - 180))
    return {"total": listed + other, "from_listed_courses": listed, "other": other,
            "not_used_yet": unused}


def check_notes(content, inp, decision):
    """N1 to N4: which notes appear, in which order, with which numbers and names."""
    e = content["facts"]["earned_credits"]
    expected = []
    if known(inp.get("completed", [])) or e["total"] > 0:
        expected.append("N1")
    if e["other"] > 0:
        expected.append("N2")
    if (e["not_used_yet"] or 0) > 0:
        expected.append("N3")
    if decision["not_added"]:
        expected.append("N4")
    notes = content["notes"]
    assert isinstance(notes, list) and all(isinstance(n, str) and n for n in notes), notes
    assert [kind(n) for n in notes] == expected, notes
    by = dict(zip(expected, notes))
    if "N2" in by:
        assert has_number(e["total"], by["N2"]), by["N2"]
    if "N3" in by:
        assert has_number(e["not_used_yet"], by["N3"]), by["N3"]
        assert re.search(r"(?i)gen[- ]?ed|general[- ]education|\bareas?\b", by["N3"]), by["N3"]
    if "N4" in by:
        for area, n in decision["not_added"].items():
            assert re.search(rf"(?<![\d.]){n}\s+(?:credits? (?:of |in )?)?{re.escape(NAMES[area])}|"
                             rf"{re.escape(NAMES[area])}[^.;]{{0,15}}(?<![\d.]){n}(?!\d)",
                             by["N4"]), (area, n, by["N4"])
        for area in set(CATEGORIES) - set(decision["not_added"]):
            assert NAMES[area] not in by["N4"], (area, by["N4"])


def has_number(n, text):
    return re.search(rf"(?<![\w.-]){n}(?!\w|\.\d)", text) is not None


def kind(note):
    if has_number(180, note):
        return "N1"
    if re.search(r"(?i)\bcorrect", note):
        return "N4"
    if re.search(r"(?i)(?:not|n't)\b[^.;]{0,20}\bused\b|\bunused\b", note):
        return "N3"
    if re.search(r"(?i)\bearned\b", note):
        return "N2"
    return "?"


# specs/econ-physics.md section 5: CS results with a plan also have this note. These tests are
# about the credit notes, so call() checks that it is there exactly once and takes it out.
LANGUAGE_NOTE = ("Say that the degree also needs a foreign language (up to 15 credits, or none "
                 "with enough high school classes), and that the plan doesn't include it.")


def without_language_note(content):
    if "notes" not in content:
        return content
    has_plan = bool(content.get("plan")) or any(o.get("plan") for o in content.get("options", []))
    assert content["notes"].count(LANGUAGE_NOTE) == int(has_plan), content["notes"]
    return dict(content, notes=[n for n in content["notes"] if n != LANGUAGE_NOTE])


def call(tb, inp):
    """A successful make_plan call; the input must come back untouched."""
    before = copy.deepcopy(inp)
    res = tb.run("make_plan", inp)
    assert res.ok is True, res.content
    assert inp == before, "input was mutated"
    assert json.loads(json.dumps(res.content, allow_nan=False)) == res.content
    return without_language_note(res.content)


def check(tb, inp):
    """Run the tool and compare the whole result with the oracle. Returns (content, decision)."""
    d = decide(inp)
    c = call(tb, inp)
    if d["ask"]:
        assert c == {"ask_student": d["ask"]}
        return c, d
    s = _settings(inp)
    try:
        plan = plan_with(inp, d["credits"])
        failure = None
    except InfeasiblePlanError as e:
        plan, failure = None, e
    keys = {"feasible", "starting_points", "facts", "notes"}
    keys |= {"plan"} if failure is None else {"message", "unscheduled", "unscheduled_slots",
                                              "options"}
    assert set(c) == keys
    assert c["feasible"] is (failure is None)
    lowest = lowest_limits(inp, d["credits"])
    facts = {"credit_limit": s["max_credits"], "include_summer": s["include_summer"],
             "lowest_credit_limit": lowest,
             **derived_facts({"feasible": failure is None, "plan": plan}),
             "earned_credits": earned(inp, d, plan)}
    assert c["facts"] == facts
    if failure is None:
        assert c["plan"] == plan
    else:
        assert c["message"] == str(failure)
        assert c["unscheduled"] == list(failure.unscheduled)
        assert c["unscheduled_slots"] == list(failure.unscheduled_slots)
        assert c["options"] == options(inp, d["credits"], lowest)
    check_notes(c, inp, d)
    return c, d


def planner_calls(fn):
    """Run fn() and record the completed_credits of every entry into the planner, with zero
    areas dropped and {} read as null (the plan is the same either way)."""
    code = make_plan.__code__
    seen = []

    def profile(frame, event, arg):
        if event == "call" and frame.f_code is code:
            cc = frame.f_locals.get("completed_credits")
            if cc is not None:
                cc = {k: v for k, v in cc.items() if v or k == "TOTAL"} or None
            seen.append(cc)

    old = sys.getprofile()
    sys.setprofile(profile)
    try:
        result = fn()
    finally:
        sys.setprofile(old)
    return result, seen
