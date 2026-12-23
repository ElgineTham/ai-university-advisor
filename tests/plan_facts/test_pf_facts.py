"""make_plan `facts` (specs/plan-facts.md, AC-1 to AC-5 and AC-10 to AC-16)."""
import builtins
import copy
import io
import socket
import time

import pytest

from advisor.planner import load_catalog
from advisor.tools import Toolbox
from pf_helpers import (BASE, REAL_PATH, brute_lowest, derived_facts, gen_ed_data, limits,
                        real_catalog, run, small_data, summer_only_data, tool_input, write)

ALL_SMALL = ["A 100", "B 100", "C 100", "D 100"]


@pytest.fixture(scope="module")
def tb():
    return Toolbox()


@pytest.fixture(scope="module")
def catalog():
    return real_catalog()


def check_derived(content):
    for key, value in derived_facts(content).items():
        assert content["facts"][key] == value, key


# ---------------------------------------------------------------- AC-1, AC-2, AC-3

def test_ac1_default_request_is_infeasible_with_exact_facts(tb):
    c = run(tb, dict(BASE))
    assert c["feasible"] is False
    assert c["facts"] == {
        "credit_limit": 15, "include_summer": False,
        "lowest_credit_limit": limits(17, 15),
        "last_course_quarter": None, "last_quarter": None,
        "heaviest_quarter_credits": None, "summer_quarters": [],
        "earned_credits": {"total": 0, "from_listed_courses": 0, "other": 0,
                           "not_used_yet": None}}


def test_ac2_with_summer_exact_facts(tb):
    c = run(tb, dict(BASE, include_summer=True))
    assert c["feasible"] is True
    assert c["facts"] == {
        "credit_limit": 15, "include_summer": True,
        "lowest_credit_limit": limits(17, 15),
        "last_course_quarter": "AU2028", "last_quarter": "AU2029",
        "heaviest_quarter_credits": 15,
        "summer_quarters": ["SU2027", "SU2028", "SU2029"],
        "earned_credits": {"total": 0, "from_listed_courses": 0, "other": 0,
                           "not_used_yet": 0}}


def test_ac3_starting_at_cse123(tb):
    c = run(tb, dict(BASE, starting_points={"programming": "CSE 123"}))
    assert c["facts"]["lowest_credit_limit"] == limits(18, 15)


# ---------------------------------------------------------------- the limits are real boundaries

@pytest.mark.parametrize("summer,mc,feasible", [
    (False, 16, False), (False, 17, True), (False, 18, True),
    (True, 14, False), (True, 15, True), (True, 16, True)])
def test_ac4_both_sides_of_the_lowest_limit(tb, summer, mc, feasible):
    c = run(tb, dict(BASE, include_summer=summer, max_credits=mc))
    assert c["feasible"] is feasible
    assert c["facts"]["credit_limit"] == mc
    assert c["facts"]["include_summer"] is summer
    assert c["facts"]["lowest_credit_limit"] == limits(17, 15)
    check_derived(c)


# ---------------------------------------------------------------- AC-4: brute force

REAL_CASES = {
    "default": {},
    "start122": {"starting_points": {"programming": "CSE 122"}},
    "start123": {"starting_points": {"programming": "CSE 123"}},
    "winter": {"start": "WI2027"},
    "long": {"graduate_by": "SP2031"},
    "short": {"graduate_by": "SP2029"},
    "too-short": {"graduate_by": "AU2028"},
    "same-quarter": {"graduate_by": "AU2026"},
    "summer-start": {"start": "SU2026"},
    "summer-end": {"graduate_by": "SU2030"},
    "completed": {"completed": ["CSE 121", "CSE 122", "MATH 124"]},
    "completed-more": {"graduate_by": "SP2029",
                       "completed": ["CSE 121", "CSE 122", "CSE 123", "MATH 124", "MATH 125",
                                     "MATH 126", "CSE 311"]},
    "gen-ed-credit": {"area_credits": [{"area": "SSc", "credits": 15, "source": "extra"},
                                       {"area": "A&H", "credits": 10, "source": "extra"}]},
}


@pytest.mark.parametrize("name", REAL_CASES)
def test_ac4_real_catalog_agrees_with_brute_force(tb, catalog, name):
    inp = dict(BASE, **copy.deepcopy(REAL_CASES[name]))
    kwargs = {k: v for k, v in inp.items() if k not in ("start", "graduate_by")}
    if "area_credits" in kwargs:  # what the planner gets for these extra credits
        kwargs["completed_credits"] = {i["area"]: i["credits"] for i in kwargs.pop("area_credits")}
    expected = brute_lowest(catalog, inp["start"], inp["graduate_by"], **kwargs)
    if name == "summer-start":  # the request itself is only valid with summer
        inp["include_summer"] = True
    if name == "summer-end":
        inp["include_summer"] = True
    c = run(tb, inp)
    assert c["facts"]["lowest_credit_limit"] == expected


def test_ac4_completed_variants_give_the_same_limits_as_canonical_ids(tb, catalog):
    canon = ["CSE 121", "CSE 122", "CSE 123", "MATH 124", "MATH 125"]
    expected = brute_lowest(catalog, "AU2026", "SP2029", completed=canon)
    assert expected != brute_lowest(catalog, "AU2026", "SP2029")  # guard: the list matters
    c = run(tb, {"start": "AU2026", "graduate_by": "SP2029",
                 "completed": ["cse121", "CSE-122", " cse 123 ", "math124", "MATH-125"]})
    assert c["facts"]["lowest_credit_limit"] == expected


@pytest.mark.parametrize("extra", [{}, {"max_credits": 1}, {"max_credits": 12},
                                   {"max_credits": 20}])
@pytest.mark.parametrize("summer", [None, False, True])
def test_ac4_limits_do_not_depend_on_max_credits_or_include_summer(tb, extra, summer):
    inp = dict(BASE, **extra)
    if summer is not None:
        inp["include_summer"] = summer
    c = run(tb, inp)
    assert c["facts"]["lowest_credit_limit"] == limits(17, 15)
    assert c["facts"]["credit_limit"] == extra.get("max_credits", 15)
    assert c["facts"]["include_summer"] is bool(summer)


@pytest.mark.parametrize("data", [small_data, summer_only_data, gen_ed_data])
@pytest.mark.parametrize("end", ["AU2026", "WI2027", "SP2027", "SU2027", "AU2027"])
@pytest.mark.parametrize("completed", [[], ["A 100"], ["A 100", "B 100"], ALL_SMALL])
def test_ac4_ac5_small_catalog_agrees_with_brute_force(tmp_path, data, end, completed):
    path = write(tmp_path, data())
    inp = {"start": "AU2026", "graduate_by": end, "completed": completed,
           "include_summer": True}
    expected = brute_lowest(load_catalog(path), "AU2026", end, completed=completed)
    c = run(Toolbox(catalog_path=path), inp)
    assert c["facts"]["lowest_credit_limit"] == expected
    check_derived(c)


# ---------------------------------------------------------------- AC-5

@pytest.mark.parametrize("extra", [
    {"include_summer": True}, {"max_credits": 18}, {"max_credits": 20},
    {"max_credits": 20, "include_summer": True},
    {"max_credits": 17, "starting_points": {"programming": "CSE 122"}},
    {"graduate_by": "SP2032"},
    {"graduate_by": "SP2031", "max_credits": 12, "include_summer": True},
], ids=repr)
def test_ac5_facts_agree_with_the_returned_plan(tb, extra):
    c = run(tb, dict(BASE, **extra))
    assert c["feasible"] is True
    check_derived(c)


def au_only_c_data():
    """C 100 is autumn-only, so SP2027 and SU2027 are empty quarters inside the plan."""
    d = small_data()
    d["courses"]["C 100"]["offered"] = ["AU"]
    return d


def test_ac5_empty_summer_quarters_are_not_listed(tmp_path):
    tb = Toolbox(catalog_path=write(tmp_path, au_only_c_data()))
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2027", "include_summer": True})
    qs = {q["term"]: q for q in c["plan"]["quarters"]}
    assert qs["SU2027"]["courses"] == [] and qs["SU2027"]["slots"] == []  # guard
    assert c["facts"]["summer_quarters"] == []
    assert c["facts"]["last_course_quarter"] == "AU2027"
    assert c["facts"]["last_quarter"] == "AU2027"
    assert c["facts"]["heaviest_quarter_credits"] == 5


def test_ac5_summer_quarter_with_a_course_is_listed(tmp_path):
    tb = Toolbox(catalog_path=write(tmp_path, summer_only_data()))
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2027", "include_summer": True})
    assert c["facts"]["summer_quarters"] == ["SU2027"]


def test_ac5_slots_only_plan_has_no_last_course_quarter(tmp_path):
    tb = Toolbox(catalog_path=write(tmp_path, gen_ed_data()))
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2027", "completed": ALL_SMALL})
    qs = c["plan"]["quarters"]
    assert c["feasible"] is True and any(q["slots"] for q in qs)  # guard
    assert not any(q["courses"] for q in qs)
    assert c["facts"]["last_course_quarter"] is None
    assert c["facts"]["last_quarter"] == [q["term"] for q in qs if q["slots"]][-1]
    check_derived(c)


def test_ac5_slot_quarters_after_the_last_course(tb):
    f = run(tb, dict(BASE, include_summer=True))["facts"]
    assert (f["last_course_quarter"], f["last_quarter"]) == ("AU2028", "AU2029")


# ---------------------------------------------------------------- AC-10, 11, 12

def test_ac10_window_too_short_for_any_limit(tb):
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2028"})
    assert c["feasible"] is False
    assert c["facts"]["lowest_credit_limit"] == limits(None, None)
    check_derived(c)


def test_ac11_only_summer_and_heavier_quarters_work(tb):
    c = run(tb, {"start": "AU2026", "graduate_by": "SP2029"})
    assert c["facts"]["lowest_credit_limit"] == limits(None, 19)


@pytest.mark.parametrize("mc,feasible", [(18, False), (19, True)])
def test_ac11_boundary_at_19(tb, mc, feasible):
    c = run(tb, {"start": "AU2026", "graduate_by": "SP2029", "max_credits": mc,
                 "include_summer": True})
    assert c["feasible"] is feasible


def test_ac12_summer_start(tb):
    c = run(tb, {"start": "SU2026", "graduate_by": "SP2030", "include_summer": True})
    assert c["facts"]["lowest_credit_limit"] == limits(None, 14)
    check_derived(c)


# ---------------------------------------------------------------- AC-13

@pytest.mark.parametrize("summer", [False, True])
def test_ac13_everything_completed(tmp_path, summer):
    tb = Toolbox(catalog_path=write(tmp_path, small_data()))
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2027", "completed": ALL_SMALL,
                 "include_summer": summer})
    assert c["feasible"] is True
    assert not any(q["courses"] or q["slots"] for q in c["plan"]["quarters"])
    assert c["facts"] == {
        "credit_limit": 15, "include_summer": summer,
        "lowest_credit_limit": limits(1, 1),
        "last_course_quarter": None, "last_quarter": None,
        "heaviest_quarter_credits": 0, "summer_quarters": [],
        "earned_credits": {"total": 14, "from_listed_courses": 14, "other": 0,
                           "not_used_yet": 0}}


# ---------------------------------------------------------------- AC-14

def test_ac14_window_too_long_only_with_summer(tb, catalog):
    c = run(tb, {"start": "AU2026", "graduate_by": "AU2032"})
    low = c["facts"]["lowest_credit_limit"]
    assert low["with_summer"] is None
    assert low == brute_lowest(catalog, "AU2026", "AU2032")
    assert low["without_summer"] == 11


def test_ac14_exactly_24_quarters_with_summer_is_not_too_long(tb):
    # AU2026..SP2032 is 23 quarters with summer: both variants are planned.
    low = run(tb, {"start": "AU2026", "graduate_by": "SP2032"})["facts"]["lowest_credit_limit"]
    assert low == limits(12, 10)
    # AU2026..SU2032 is exactly 24 with summer; without summer the end is rejected.
    low = run(tb, {"start": "AU2026", "graduate_by": "SU2032",
                   "include_summer": True})["facts"]["lowest_credit_limit"]
    assert low["without_summer"] is None
    assert type(low["with_summer"]) is int


def test_ac14_too_long_both_ways_on_a_completed_small_catalog(tmp_path):
    tb = Toolbox(catalog_path=write(tmp_path, small_data()))
    res = tb.run("make_plan", tool_input({"start": "AU2026", "graduate_by": "AU2034",
                                          "completed": ALL_SMALL}))
    # Without summer this is over 24 quarters too: unchanged invalid_input, no facts.
    assert res.ok is False and set(res.content) == {"error", "message"}


# ---------------------------------------------------------------- AC-15

@pytest.mark.parametrize("mc", [1, 20])
@pytest.mark.parametrize("summer", [False, True])
def test_ac15_credit_limit_extremes(tb, mc, summer):
    c = run(tb, dict(BASE, max_credits=mc, include_summer=summer))
    assert c["facts"]["credit_limit"] == mc
    assert c["facts"]["include_summer"] is summer
    assert c["feasible"] is (mc == 20)
    assert c["facts"]["lowest_credit_limit"] == limits(17, 15)
    check_derived(c)


# ---------------------------------------------------------------- AC-16 and guarantees

FULL = {"start": "AU2026", "graduate_by": "SP2030", "include_summer": True, "max_credits": 16,
        "completed": ["cse121", "MATH-124", "nope 1"],
        "area_credits": [{"area": "SSc", "credits": 5, "source": "extra"}],
        "starting_points": {"programming": "cse 122"}}


@pytest.mark.parametrize("inp", [BASE, dict(BASE, include_summer=True), FULL],
                         ids=["infeasible", "summer", "all-options"])
def test_ac16_equal_calls_equal_results_and_input_unchanged(tb, inp):
    given = copy.deepcopy(inp)
    a = run(tb, given)
    b = run(tb, given)
    assert given == inp
    assert a == b == run(Toolbox(), given)


@pytest.mark.parametrize("inp", [BASE, dict(BASE, include_summer=True)],
                         ids=["infeasible", "feasible"])
def test_ac16_changing_a_result_does_not_affect_later_calls(inp):
    tb = Toolbox()
    a = run(tb, dict(inp))
    snapshot = copy.deepcopy(a)
    a["facts"]["lowest_credit_limit"]["without_summer"] = -1
    a["facts"]["lowest_credit_limit"].clear()
    a["facts"]["summer_quarters"].append("zzz")
    a["facts"].clear()
    a.clear()
    assert run(tb, dict(inp)) == snapshot


def test_contract_limits_do_not_leak_between_different_requests():
    tb = Toolbox()
    assert run(tb, dict(BASE))["facts"]["lowest_credit_limit"] == limits(17, 15)
    other = run(tb, dict(BASE, starting_points={"programming": "CSE 123"}))
    assert other["facts"]["lowest_credit_limit"] == limits(18, 15)
    shorter = run(tb, {"start": "AU2026", "graduate_by": "SP2029"})
    assert shorter["facts"]["lowest_credit_limit"] == limits(None, 19)
    assert run(tb, dict(BASE))["facts"]["lowest_credit_limit"] == limits(17, 15)


def test_contract_make_plan_opens_no_files_and_no_sockets(monkeypatch):
    tb = Toolbox()
    opened = []

    def refuse(*args, **kwargs):
        opened.append(args)
        raise AssertionError(f"file or socket opened: {args}")

    with monkeypatch.context() as m:
        m.setattr(builtins, "open", refuse)
        m.setattr(io, "open", refuse)
        m.setattr(socket, "socket", refuse)
        res = tb.run("make_plan", tool_input(dict(BASE, include_summer=True)))
    assert opened == []
    assert res.ok is True and "facts" in res.content


@pytest.mark.parametrize("inp", [
    BASE, dict(BASE, include_summer=True), {"start": "AU2026", "graduate_by": "AU2028"},
    {"start": "AU2026", "graduate_by": "SP2032"}], ids=["base", "summer", "none", "long"])
def test_contract_call_takes_under_one_second(tb, inp):
    t = time.perf_counter()
    run(tb, dict(inp))
    assert time.perf_counter() - t < 1.0
