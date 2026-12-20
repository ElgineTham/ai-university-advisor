"""Black-box tests for advisor.planner. Test names carry AC ids."""
import copy
import dataclasses
import json

import pytest

from advisor.planner import (
    AdvisorError,
    Catalog,
    CatalogError,
    InfeasiblePlanError,
    InputError,
    Plan,
    PlannedQuarter,
    load_catalog,
    make_plan,
    parse_catalog,
)

from conftest import MINI_DATA, PRE4, mini_data, mini_with_reqs


def Q(term, courses, credits):
    return (term, list(courses), credits)


def qs(plan):
    return [(q.term, list(q.courses), q.credits) for q in plan.quarters]


def cat_of(data):
    return parse_catalog(data)


def summer_catalog():
    return parse_catalog(
        {
            "courses": {
                "CSE 142": {"title": "Intro I", "credits": 4, "prereqs": [], "offered": ["SU"], "offered_verified": True}
            },
            "degree": {"name": "Summer", "requirements": [{"type": "all_of", "courses": ["CSE 142"]}]},
        }
    )


# ---------------------------------------------------------------- contract


def test_contract_types_and_hierarchy(mini):
    assert isinstance(mini, Catalog)
    assert issubclass(AdvisorError, Exception)
    for e in (CatalogError, InputError, InfeasiblePlanError):
        assert issubclass(e, AdvisorError)
    plan = make_plan(mini, "AU2026", "AU2028")
    assert isinstance(plan, Plan)
    assert isinstance(plan.quarters, tuple)
    assert isinstance(plan.quarters[0], PlannedQuarter)
    assert isinstance(plan.quarters[0].courses, tuple)
    assert isinstance(plan.ignored_completed, tuple)
    assert isinstance(plan.total_credits, int)


def test_contract_frozen(mini):
    plan = make_plan(mini, "AU2026", "AU2028")
    with pytest.raises(AttributeError):
        plan.total_credits = 1
    with pytest.raises(AttributeError):
        plan.quarters[0].term = "X"
    assert dataclasses.is_dataclass(plan)
    assert dataclasses.is_dataclass(plan.quarters[0])
    with pytest.raises(AttributeError):
        mini.degree_name = "x"


# ---------------------------------------------------------------- correct behaviour


def test_ac01_default_plan(mini):
    p = make_plan(mini, "AU2026", "AU2028")
    assert p.degree_name == "Mini CS"
    assert p.total_credits == 30
    assert p.ignored_completed == ()
    assert qs(p) == [
        Q("AU2026", ["CSE 142", "MATH 124"], 9),
        Q("WI2027", ["CSE 143", "MATH 125"], 10),
        Q("SP2027", ["CSE 311"], 4),
        Q("AU2027", ["CSE 332"], 4),
        Q("WI2028", [], 0),
        Q("SP2028", [], 0),
        Q("AU2028", ["CSE 421"], 3),
    ]


def test_ac02_max_credits_9(mini):
    p = make_plan(mini, "AU2026", "AU2028", max_credits=9)
    assert qs(p) == [
        Q("AU2026", ["CSE 142", "MATH 124"], 9),
        Q("WI2027", ["CSE 143"], 5),
        Q("SP2027", ["MATH 125"], 5),
        Q("AU2027", ["CSE 311"], 4),
        Q("WI2028", ["CSE 332"], 4),
        Q("SP2028", [], 0),
        Q("AU2028", ["CSE 421"], 3),
    ]
    assert p.total_credits == 30


def test_ac03_height_beats_id(mini):
    p = make_plan(mini, "AU2026", "AU2028", completed=["CSE 142"], max_credits=5)
    assert qs(p) == [
        Q("AU2026", ["MATH 124"], 5),
        Q("WI2027", ["CSE 143"], 5),
        Q("SP2027", ["MATH 125"], 5),
        Q("AU2027", ["CSE 311"], 4),
        Q("WI2028", ["CSE 332"], 4),
        Q("SP2028", [], 0),
        Q("AU2028", ["CSE 421"], 3),
    ]
    assert p.total_credits == 26


def test_ac04_trailing_empty_dropped(mini):
    p = make_plan(mini, "WI2027", "AU2028", completed=PRE4)
    assert qs(p) == [
        Q("WI2027", ["CSE 311"], 4),
        Q("SP2027", ["CSE 332"], 4),
        Q("AU2027", ["CSE 421"], 3),
    ]
    assert p.total_credits == 11


def test_ac05_n_of_already_satisfied(mini):
    p = make_plan(mini, "WI2027", "SP2027", completed=PRE4 + ["CSE 344"])
    assert qs(p) == [Q("WI2027", ["CSE 311"], 4), Q("SP2027", ["CSE 332"], 4)]
    assert p.total_credits == 8


def test_ac06_nothing_to_schedule(mini):
    p = make_plan(mini, "AU2026", "AU2026", completed=["CSE 311", "CSE 332", "CSE 344"])
    assert p.quarters == ()
    assert p.total_credits == 0


def test_ac07_n_of_lowest_cost():
    cat = cat_of(mini_with_reqs([{"type": "n_of", "n": 1, "courses": ["CSE 421", "CSE 344"]}]))
    p = make_plan(cat, "AU2026", "WI2027", completed=["CSE 142"])
    assert qs(p) == [Q("AU2026", ["CSE 143"], 5), Q("WI2027", ["CSE 344"], 4)]


def test_ac08_credits_requirement():
    cat = cat_of(mini_with_reqs([{"type": "credits", "min": 7, "courses": ["CSE 421", "CSE 344", "CSE 332"]}]))
    p = make_plan(cat, "AU2026", "AU2026", completed=PRE4 + ["CSE 311"])
    assert qs(p) == [Q("AU2026", ["CSE 332", "CSE 344"], 8)]


def test_ac09_double_counting():
    cat = cat_of(
        mini_with_reqs(
            [
                {"type": "all_of", "courses": ["CSE 332"]},
                {"type": "credits", "min": 4, "courses": ["CSE 332", "CSE 344"]},
            ]
        )
    )
    p = make_plan(cat, "AU2026", "AU2026", completed=PRE4 + ["CSE 311"])
    assert qs(p) == [Q("AU2026", ["CSE 332"], 4)]
    assert p.total_credits == 4


def _ac10_cat():
    d = mini_data()
    d["courses"]["CSE 123"] = {"title": "Intro III", "credits": 4, "prereqs": [], "offered": ["AU", "WI", "SP"], "offered_verified": True}
    d["courses"]["CSE 311"]["prereqs"] = [["CSE 123", "CSE 143"], ["MATH 125"]]
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["CSE 311"]}]
    return cat_of(d)


def test_ac10_or_group_picks_first_listed():
    p = make_plan(_ac10_cat(), "AU2026", "SP2027", completed=["MATH 124", "MATH 125"])
    assert qs(p) == [Q("AU2026", ["CSE 123"], 4), Q("WI2027", ["CSE 311"], 4)]


def test_ac10_or_group_already_satisfied():
    p = make_plan(_ac10_cat(), "AU2026", "SP2027", completed=["MATH 124", "MATH 125", "CSE 143"])
    assert qs(p) == [Q("AU2026", ["CSE 311"], 4)]


def test_ac11_normalization_and_ignored(mini):
    p = make_plan(mini, "AU2026", "AU2028", completed=["  cse   142 ", " engl  131", "ENGL 131"])
    assert p.ignored_completed == ("ENGL 131",)
    q0 = p.quarters[0]
    assert (q0.term, list(q0.courses), q0.credits) == Q("AU2026", ["CSE 143", "MATH 124"], 10)


def test_ac11_ignored_sorted_and_deduped(mini):
    p = make_plan(mini, "AU2026", "AU2028", completed=["zzz 1", "aaa  2", "ZZZ 1", "Aaa 2"])
    assert p.ignored_completed == ("AAA 2", "ZZZ 1")


def test_ac12_summer():
    p = make_plan(summer_catalog(), "SP2027", "AU2027", include_summer=True)
    assert qs(p) == [Q("SP2027", [], 0), Q("SU2027", ["CSE 142"], 4)]
    assert p.total_credits == 4


def test_ac13_unlocks_and_degree_name(mini):
    assert mini.unlocks("CSE 143") == ["CSE 311", "CSE 344"]
    assert mini.unlocks(" cse 421 ") == []
    assert mini.degree_name == "Mini CS"
    assert isinstance(mini.unlocks("CSE 143"), list)


def test_ac13_unlocks_any_group_and_sorted(mini):
    assert mini.unlocks("CSE 142") == ["CSE 143"]
    assert mini.unlocks("MATH 124") == ["MATH 125"]
    assert mini.unlocks("CSE 311") == ["CSE 332"]


def test_ac14_to_dict(mini):
    d = make_plan(mini, "WI2027", "AU2028", completed=PRE4).to_dict()
    assert d == {
        "degree_name": "Mini CS",
        "quarters": [
            {"term": "WI2027", "courses": ["CSE 311"], "slots": [], "credits": 4},
            {"term": "SP2027", "courses": ["CSE 332"], "slots": [], "credits": 4},
            {"term": "AU2027", "courses": ["CSE 421"], "slots": [], "credits": 3},
        ],
        "ignored_completed": [],
        "total_credits": 11,
    }
    json.dumps(d)


def test_ac15_load_catalog(tmp_path):
    data = mini_data()
    data["source"] = "http://example.com"
    data["courses"]["CSE 142"]["notes"] = "hello"
    data["degree"]["requirements"][0]["notes"] = "x"
    f = tmp_path / "cat.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    cat = load_catalog(f)
    p = make_plan(cat, "AU2026", "AU2028")
    assert p.total_credits == 30
    assert qs(p)[0] == Q("AU2026", ["CSE 142", "MATH 124"], 9)
    assert qs(p)[-1] == Q("AU2028", ["CSE 421"], 3)
    # str path also accepted
    assert load_catalog(str(f)).degree_name == "Mini CS"


def test_ac16_determinism_and_no_mutation(mini):
    completed = ["CSE 142", " math 124"]
    before = list(completed)
    a = make_plan(mini, "AU2026", "AU2028", completed=completed)
    b = make_plan(mini, "AU2026", "AU2028", completed=completed)
    assert a == b
    assert completed == before
    data = mini_data()
    snap = copy.deepcopy(data)
    parse_catalog(data)
    assert data == snap


def test_ac16_completed_set_not_mutated(mini):
    s = {"CSE 142", "cse 143"}
    make_plan(mini, "AU2026", "AU2028", completed=s)
    assert s == {"CSE 142", "cse 143"}


# ---------------------------------------------------------------- errors


def test_ac17_infeasible_offering(mini):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini, "AU2026", "SP2028")
    assert ei.value.unscheduled == ("CSE 421",)


def test_ac18_summer_excluded():
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(summer_catalog(), "SP2027", "AU2027")
    assert ei.value.unscheduled == ("CSE 142",)


def test_ac19_credits_never_fit(mini):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini, "AU2026", "AU2030", max_credits=4)
    u = ei.value.unscheduled
    assert isinstance(u, tuple)
    assert "CSE 143" in u and "MATH 124" in u
    assert list(u) == sorted(u)


BAD_ARGS = [
    {"start": "FA2026"},
    {"start": "AU26"},
    {"start": "au2026"},
    {"start": "AU1999"},
    {"start": "WI2100"},
    {"start": ""},
    {"start": "SP2027", "graduate_by": "WI2027"},
    {"start": "SU2027", "graduate_by": "AU2027", "include_summer": False},
    {"start": "SP2027", "graduate_by": "SU2027", "include_summer": False},
    {"completed": "CSE 142"},
    {"completed": ["CSE 142", 142]},
    {"max_credits": 0},
    {"max_credits": 21},
    {"max_credits": 15.0},
    {"max_credits": True},
    {"include_summer": "yes"},
    # extras implied by the input-error list
    {"graduate_by": "FA2028"},
    {"graduate_by": "AU2100"},
    {"graduate_by": ""},
    {"max_credits": "15"},
    {"max_credits": -1},
    {"include_summer": 1},
]


@pytest.mark.parametrize("override", BAD_ARGS, ids=[repr(b) for b in BAD_ARGS])
def test_ac20_input_errors(mini, override):
    kwargs = {"start": "AU2026", "graduate_by": "AU2028"}
    kwargs.update(override)
    with pytest.raises(InputError) as ei:
        make_plan(mini, **kwargs)
    assert isinstance(ei.value, AdvisorError)  # AC-24


def test_ac21_unlocks_unknown(mini):
    with pytest.raises(InputError):
        mini.unlocks("CSE 999")


def _mut(fn):
    def apply():
        d = mini_data()
        out = fn(d)
        return d if out is None else out

    return apply


def _set_course(cid, key, val):
    def f(d):
        d["courses"][cid][key] = val

    return f


def _del_course_key(cid, key):
    def f(d):
        del d["courses"][cid][key]

    return f


def _set_reqs(reqs):
    def f(d):
        d["degree"]["requirements"] = reqs

    return f


def _unnormalize(d):
    return json.loads(json.dumps(d).replace("CSE 142", "cse 142"))


def _del_top(k):
    def f(d):
        del d[k]

    return f


CATALOG_MUTATIONS = {
    "missing courses": _del_top("courses"),
    "missing degree": _del_top("degree"),
    "empty courses": lambda d: d.update(courses={}),
    "list top-level": lambda d: [d],
    "prereq unknown id": _set_course("CSE 143", "prereqs", [["CSE 999"]]),
    "self prereq": _set_course("CSE 142", "prereqs", [["CSE 142"]]),
    "cycle": _set_course("CSE 142", "prereqs", [["CSE 143"]]),
    "empty group": _set_course("CSE 142", "prereqs", [[]]),
    "duplicate in group": _set_course("CSE 311", "prereqs", [["CSE 143", "CSE 143"]]),
    "offered FA": _set_course("CSE 142", "offered", ["FA"]),
    "offered empty": _set_course("CSE 142", "offered", []),
    "offered dup": _set_course("CSE 142", "offered", ["AU", "AU"]),
    "credits 0": _set_course("CSE 142", "credits", 0),
    "credits 11": _set_course("CSE 142", "credits", 11),
    "credits 4.0": _set_course("CSE 142", "credits", 4.0),
    "credits true": _set_course("CSE 142", "credits", True),
    "missing title": _del_course_key("CSE 142", "title"),
    "empty title": _set_course("CSE 142", "title", ""),
    "missing offered_verified": _del_course_key("CSE 142", "offered_verified"),
    "unnormalized id": _unnormalize,
    "type any_of": _set_reqs([{"type": "any_of", "courses": ["CSE 311"]}]),
    "empty requirements": _set_reqs([]),
    "requirement courses empty": _set_reqs([{"type": "all_of", "courses": []}]),
    "requirement dup id": _set_reqs([{"type": "all_of", "courses": ["CSE 311", "CSE 311"]}]),
    "requirement unknown course": _set_reqs([{"type": "all_of", "courses": ["CSE 999"]}]),
    "n_of n=0": _set_reqs([{"type": "n_of", "n": 0, "courses": ["CSE 421", "CSE 344"]}]),
    "n_of n=3": _set_reqs([{"type": "n_of", "n": 3, "courses": ["CSE 421", "CSE 344"]}]),
    "n_of n bool": _set_reqs([{"type": "n_of", "n": True, "courses": ["CSE 421", "CSE 344"]}]),
    "n_of n float": _set_reqs([{"type": "n_of", "n": 1.0, "courses": ["CSE 421", "CSE 344"]}]),
    "credits min too big": _set_reqs([{"type": "credits", "min": 8, "courses": ["CSE 421", "CSE 344"]}]),
    "credits min 0": _set_reqs([{"type": "credits", "min": 0, "courses": ["CSE 421", "CSE 344"]}]),
}


@pytest.mark.parametrize("name", list(CATALOG_MUTATIONS))
def test_ac22_catalog_errors(name):
    data = _mut(CATALOG_MUTATIONS[name])()
    with pytest.raises(CatalogError) as ei:
        parse_catalog(data)
    assert isinstance(ei.value, AdvisorError)  # AC-24


def test_ac22_non_dict_variants():
    for bad in ([], "x", None, 5):
        with pytest.raises(CatalogError):
            parse_catalog(bad)


def test_ac23_load_catalog_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_catalog(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(bad)
    schema_bad = tmp_path / "schema.json"
    schema_bad.write_text(json.dumps({"courses": {}, "degree": {}}), encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(schema_bad)


def test_ac24_infeasible_is_advisor_error(mini):
    with pytest.raises(AdvisorError):
        make_plan(mini, "AU2026", "SP2028")
    assert not issubclass(FileNotFoundError, AdvisorError)


# ---------------------------------------------------------------- boundaries


def test_ac25_start_equals_graduate_by(mini):
    p = make_plan(mini, "AU2026", "AU2026", completed=["CSE 311", "CSE 332", "CSE 344"])
    assert p.quarters == ()


def test_ac26_window_24_ok_25_rejected(mini):
    make_plan(mini, "AU2026", "SP2034")  # 24 quarters
    with pytest.raises(InputError):
        make_plan(mini, "AU2026", "AU2034")  # 25


def test_ac26_window_with_summer(mini):
    make_plan(mini, "AU2026", "SU2032", include_summer=True)  # 24
    with pytest.raises(InputError):
        make_plan(mini, "AU2026", "AU2032", include_summer=True)  # 25


def test_ac27_year_bounds(mini):
    done = ["CSE 311", "CSE 332", "CSE 344"]
    assert make_plan(mini, "WI2000", "WI2000", completed=done).quarters == ()
    assert make_plan(mini, "AU2099", "AU2099", completed=done).quarters == ()
    assert make_plan(mini, "WI2000", "AU2002").total_credits == 30
    assert make_plan(mini, "AU2097", "AU2099").total_credits == 30
    with pytest.raises(InputError):
        make_plan(mini, "AU1999", "AU2000")
    with pytest.raises(InputError):
        make_plan(mini, "AU2099", "WI2100")
    with pytest.raises(InputError):
        make_plan(mini, "WI2100", "WI2100")
    with pytest.raises(InputError):
        make_plan(mini, "AU1999", "AU1999")


def test_ac27_quarter_order_across_year(mini):
    # AU2026 is immediately followed by WI2027; WI2027 < SP2027
    p = make_plan(mini, "AU2026", "WI2027", completed=PRE4 + ["CSE 344"], include_summer=False)
    assert [q.term for q in p.quarters][:2] == ["AU2026", "WI2027"][: len(p.quarters)]
    with pytest.raises(InputError):
        make_plan(mini, "WI2027", "AU2026")


def test_ac28_max_credits_bounds(mini):
    done = ["CSE 311", "CSE 332", "CSE 344"]
    make_plan(mini, "AU2026", "AU2026", completed=done, max_credits=1)
    make_plan(mini, "AU2026", "AU2026", completed=done, max_credits=20)
    p = make_plan(mini, "AU2026", "AU2028", max_credits=20)
    q0 = p.quarters[0]
    assert (q0.term, list(q0.courses), q0.credits) == Q("AU2026", ["CSE 142", "MATH 124"], 9)


def test_ac29_catalog_boundaries():
    d = mini_data()
    d["courses"]["CSE 142"]["credits"] = 1
    d["courses"]["CSE 143"]["credits"] = 10
    d["degree"]["requirements"] = [
        {"type": "n_of", "n": 2, "courses": ["CSE 421", "CSE 344"]},
        {"type": "credits", "min": 7, "courses": ["CSE 421", "CSE 344"]},
    ]
    cat = parse_catalog(d)
    assert cat.unlocks("CSE 142") == ["CSE 143"]


def test_ac29_credit_extremes_plan():
    d = mini_data()
    d["courses"]["CSE 142"]["credits"] = 1
    d["courses"]["CSE 143"]["credits"] = 10
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["CSE 143"]}]
    p = make_plan(parse_catalog(d), "AU2026", "WI2027", max_credits=10)
    assert qs(p) == [Q("AU2026", ["CSE 142"], 1), Q("WI2027", ["CSE 143"], 10)]
    assert p.total_credits == 11


@pytest.mark.parametrize(
    "make",
    [tuple, set, lambda x: (c for c in x), iter, list, frozenset],
    ids=["tuple", "set", "generator", "iter", "list", "frozenset"],
)
def test_ac30_completed_any_iterable(mini, make):
    p = make_plan(mini, "WI2027", "AU2028", completed=make(PRE4))
    assert qs(p) == [
        Q("WI2027", ["CSE 311"], 4),
        Q("SP2027", ["CSE 332"], 4),
        Q("AU2027", ["CSE 421"], 3),
    ]


def test_ac30_completed_empty(mini):
    assert make_plan(mini, "AU2026", "AU2028", completed=[]) == make_plan(mini, "AU2026", "AU2028")
    assert make_plan(mini, "AU2026", "AU2028", completed=()).total_credits == 30


# ---------------------------------------------------------------------------
# Round 2: mutation-gap tests (normative algorithm details)
# ---------------------------------------------------------------------------

def _c(credits=1, prereqs=(), offered=("AU", "WI", "SP")):
    return {
        "title": "T",
        "credits": credits,
        "prereqs": [list(g) for g in prereqs],
        "offered": list(offered),
        "offered_verified": True,
    }


def _cat(courses, reqs):
    return parse_catalog({"courses": courses, "degree": {"name": "X", "requirements": reqs}})


def test_stepB_first_fit_skips_not_stops():
    # All heights 1, so order is by id: AAA 100 (5cr), BBB 100 (5cr), CCC 100 (1cr).
    # max_credits=6: AAA fits (5); BBB does not (10>6) -> skipped; CCC fits (6).
    # Wrong "stop at first misfit" would give AU2026 [AAA] only.
    cat = _cat(
        {"AAA 100": _c(5), "BBB 100": _c(5), "CCC 100": _c(1)},
        [{"type": "all_of", "courses": ["AAA 100", "BBB 100", "CCC 100"]}],
    )
    plan = make_plan(cat, "AU2026", "WI2027", max_credits=6)
    assert qs(plan) == [
        ("AU2026", ["AAA 100", "CCC 100"], 6),
        ("WI2027", ["BBB 100"], 5),
    ]
    assert plan.total_credits == 11


def test_stepB_first_fit_skips_higher_priority_by_height():
    # Height-ordered variant: a misfitting FIL 100 (5cr) precedes the fitting SML 100 in WI2027.
    cat = _cat(
        {
            "FIL 100": _c(5),                      # h1 (no dependents), 5cr
            "BIG 100": _c(5),                      # h2 (dependent DEP 100)
            "DEP 100": _c(1, [["BIG 100"]]),
            "SML 100": _c(1),                      # h1
        },
        [{"type": "all_of", "courses": ["FIL 100", "BIG 100", "DEP 100", "SML 100"]}],
    )
    # AU2026 eligible: BIG(h2), FIL(h1), SML(h1) -> order BIG, FIL, SML.
    # max_credits=5: BIG(5) fits -> total 5; FIL no; SML no. Q1=[BIG 100].
    # WI2027 eligible: DEP(h1), FIL(h1), SML(h1) -> DEP, FIL, SML ; DEP 1, FIL 5 (1+5=6>5 skip),
    # SML 1 -> 2. Q2=[DEP 100, SML 100]. SP2027: FIL.
    plan = make_plan(cat, "AU2026", "SP2027", max_credits=5)
    assert qs(plan) == [
        ("AU2026", ["BIG 100"], 5),
        ("WI2027", ["DEP 100", "SML 100"], 2),
        ("SP2027", ["FIL 100"], 5),
    ]


def test_ac13_unlocks_sorted_three_dependents():
    # Dependents defined in non-sorted catalog order: ZZZ, MMM, AAA.
    cat = _cat(
        {
            "ZZZ 100": _c(1, [["HUB 100"]]),
            "MMM 100": _c(1, [["HUB 100"]]),
            "AAA 100": _c(1, [["HUB 100"]]),
            "HUB 100": _c(1),
        },
        [{"type": "all_of", "courses": ["HUB 100"]}],
    )
    assert cat.unlocks("HUB 100") == ["AAA 100", "MMM 100", "ZZZ 100"]
    assert cat.unlocks(" hub  100") == ["AAA 100", "MMM 100", "ZZZ 100"]


def test_ac13_unlocks_sorted_plain_string_order():
    # Plain string order: "CSE 311" < "CSE 3110"? prefix sorts first; "CSE 1000" < "CSE 311".
    cat = _cat(
        {
            "CSE 311": _c(1, [["HUB 100"]]),
            "CSE 1000": _c(1, [["HUB 100"]]),
            "CSE 3110": _c(1, [["HUB 100"]]),
            "HUB 100": _c(1),
        },
        [{"type": "all_of", "courses": ["HUB 100"]}],
    )
    assert cat.unlocks("HUB 100") == ["CSE 1000", "CSE 311", "CSE 3110"]


def test_ac13_unlocks_considers_non_first_group(mini):
    # MATH 125 appears only in CSE 311's second group.
    assert mini.unlocks("MATH 125") == ["CSE 311"]
    assert mini.unlocks("MATH 124") == ["MATH 125"]
    assert mini.unlocks("CSE 332") == ["CSE 421"]
    assert mini.unlocks("CSE 142") == ["CSE 143"]


def test_ac13_unlocks_non_first_position_in_or_group():
    cat = _cat(
        {
            "XXX 100": _c(1),
            "YYY 100": _c(1),
            "ZZZ 100": _c(1),
            "DDD 100": _c(1, [["XXX 100", "YYY 100"], ["ZZZ 100"]]),
            "EEE 100": _c(1, [["ZZZ 100"], ["XXX 100", "YYY 100"]]),
        },
        [{"type": "all_of", "courses": ["DDD 100"]}],
    )
    assert cat.unlocks("XXX 100") == ["DDD 100", "EEE 100"]
    assert cat.unlocks("YYY 100") == ["DDD 100", "EEE 100"]  # 2nd position in OR group
    assert cat.unlocks("ZZZ 100") == ["DDD 100", "EEE 100"]  # 2nd group / 1st group
    assert cat.unlocks("DDD 100") == []


def _g4a_courses():
    return {
        "PP 1": _c(1),
        "PP 2": _c(1),
        "QQ 1": _c(1),
        "TT 1": _c(1, [["PP 1", "PP 2"]]),   # satisfied via non-first option PP 2
        "TT 2": _c(1, [["QQ 1"]]),
    }


def test_stepA_cost_skips_group_satisfied_by_non_first_option_completed():
    # completed={PP 2}. cost(TT 1)=1 (group already satisfied by PP 2, no recursion
    # into PP 1); cost(TT 2)=2 (QQ 1 + TT 2). n_of picks TT 1 even though TT 2 is listed first.
    # Wrong (always recurse into first option): cost(TT 1)=2 ties -> position -> TT 2.
    cat = _cat(_g4a_courses(), [{"type": "n_of", "n": 1, "courses": ["TT 2", "TT 1"]}])
    plan = make_plan(cat, "AU2026", "WI2027", completed=["PP 2"])
    assert qs(plan) == [("AU2026", ["TT 1"], 1)]
    assert plan.total_credits == 1


def test_stepA_cost_skips_group_satisfied_by_non_first_option_in_S():
    # all_of [PP 2] puts PP 2 into S first, so have(PP 2) holds for the n_of cost.
    # Same costs as above: TT 1 chosen. PP 2 and TT 1 scheduled; TT 1 must wait a quarter.
    cat = _cat(
        _g4a_courses(),
        [
            {"type": "all_of", "courses": ["PP 2"]},
            {"type": "n_of", "n": 1, "courses": ["TT 2", "TT 1"]},
        ],
    )
    plan = make_plan(cat, "AU2026", "WI2027")
    assert qs(plan) == [("AU2026", ["PP 2"], 1), ("WI2027", ["TT 1"], 1)]


def test_stepA_cost_skips_satisfied_group_credits_requirement():
    cat = _cat(_g4a_courses(), [{"type": "credits", "min": 1, "courses": ["TT 2", "TT 1"]}])
    plan = make_plan(cat, "AU2026", "WI2027", completed=["PP 2"])
    assert qs(plan) == [("AU2026", ["TT 1"], 1)]


def _g4b_courses():
    return {
        "RR 1": _c(1),
        "SS 1": _c(1, [["RR 1"]]),
        "SS 2": _c(1, [["RR 1"]]),
        "TT 1": _c(1, [["SS 1"], ["SS 2"]]),   # RR 1 reachable via two paths
        "VV 4": _c(1),
        "VV 3": _c(1, [["VV 4"]]),
        "VV 2": _c(1, [["VV 3"]]),
        "VV 1": _c(1, [["VV 2"]]),
        "TT 2": _c(1, [["VV 1"]]),             # chain of 4 prereqs
    }


def test_stepA_cost_counts_shared_prereq_once_n_of():
    # cost(TT 1) = |{RR 1, SS 1, SS 2, TT 1}| = 4; cost(TT 2) = |{VV 4,VV 3,VV 2,VV 1,TT 2}| = 5.
    # Correct: pick TT 1 (4 < 5). Double counting RR 1 gives 5 and a tie -> TT 2 (listed first).
    # S = [RR 1, SS 1, SS 2, TT 1]; heights RR 3, SS 2, TT 1 1.
    # AU2026: RR 1 ; WI2027: SS 1, SS 2 ; SP2027: TT 1.
    cat = _cat(_g4b_courses(), [{"type": "n_of", "n": 1, "courses": ["TT 2", "TT 1"]}])
    plan = make_plan(cat, "AU2026", "SP2027")
    assert qs(plan) == [
        ("AU2026", ["RR 1"], 1),
        ("WI2027", ["SS 1", "SS 2"], 2),
        ("SP2027", ["TT 1"], 1),
    ]
    assert plan.total_credits == 4


def test_stepA_cost_counts_shared_prereq_once_credits():
    cat = _cat(_g4b_courses(), [{"type": "credits", "min": 1, "courses": ["TT 2", "TT 1"]}])
    plan = make_plan(cat, "AU2026", "SP2027")
    assert qs(plan) == [
        ("AU2026", ["RR 1"], 1),
        ("WI2027", ["SS 1", "SS 2"], 2),
        ("SP2027", ["TT 1"], 1),
    ]


def test_stepB_height_is_max_over_multiple_dependents():
    # AA 1 has dependents DD 1 (leaf) and DD 2 (DD 2 -> EE 1 -> FF 1); separate chain XX 1 -> YY 1 -> ZZ 1.
    # height: FF 1=1, EE 1=2, DD 2=3, DD 1=1, AA 1 = 1+max(1,3) = 4 (min would give 2);
    #         ZZ 1=1, YY 1=2, XX 1=3.
    # max_credits=1 (one course per quarter), all courses offered AU/WI/SP:
    # AU2026: AA 1 (h4) beats XX 1 (h3)            [min: XX 1 first]
    # WI2027: DD 2 (3), XX 1 (3), DD 1 (1) -> DD 2 (id tie-break)
    # SP2027: EE 1 (2), XX 1 (3), DD 1 (1) -> XX 1
    # AU2027: EE 1 (2), YY 1 (2), DD 1 (1) -> EE 1
    # WI2028: FF 1 (1), YY 1 (2), DD 1 (1) -> YY 1
    # SP2028: DD 1, FF 1, ZZ 1 all h1 -> DD 1
    # AU2028: FF 1, ZZ 1 -> FF 1
    # WI2029: ZZ 1
    courses = {
        "AA 1": _c(1),
        "DD 1": _c(1, [["AA 1"]]),
        "DD 2": _c(1, [["AA 1"]]),
        "EE 1": _c(1, [["DD 2"]]),
        "FF 1": _c(1, [["EE 1"]]),
        "XX 1": _c(1),
        "YY 1": _c(1, [["XX 1"]]),
        "ZZ 1": _c(1, [["YY 1"]]),
    }
    reqs = [{"type": "all_of", "courses": list(courses)}]
    plan = make_plan(_cat(courses, reqs), "AU2026", "AU2030", max_credits=1)
    assert qs(plan) == [
        ("AU2026", ["AA 1"], 1),
        ("WI2027", ["DD 2"], 1),
        ("SP2027", ["XX 1"], 1),
        ("AU2027", ["EE 1"], 1),
        ("WI2028", ["YY 1"], 1),
        ("SP2028", ["DD 1"], 1),
        ("AU2028", ["FF 1"], 1),
        ("WI2029", ["ZZ 1"], 1),
    ]
    assert plan.total_credits == 8


# ======================================================================
# v2: gen-ed slots (AC-31 .. AC-44)
# ======================================================================
import types
from collections.abc import Mapping

from conftest import MINI_GE_DATA, mini_ge_data

E = "ELECTIVE"
C3 = ["CSE 311", "CSE 332", "CSE 344"]


def G(term, courses, slots, credits):
    return (term, list(courses), list(slots), credits)


def gs(plan):
    return [(q.term, list(q.courses), list(q.slots), q.credits) for q in plan.quarters]


def _ge_mut(fn):
    def apply(d):
        fn(d)
        return d

    return apply


# ------------------------------------------------------------- AC-31


def test_ac31_planned_quarter_field_order_and_default():
    q = PlannedQuarter("AU2026", ("CSE 142",), 4)
    assert q.slots == ()
    q2 = PlannedQuarter("AU2026", ("CSE 142",), 9, ("A&H",))
    assert (q2.term, q2.courses, q2.credits, q2.slots) == ("AU2026", ("CSE 142",), 9, ("A&H",))
    assert [f.name for f in dataclasses.fields(PlannedQuarter)] == ["term", "courses", "credits", "slots"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        q2.slots = ()


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"max_credits": 9},
        {"completed": ["CSE 142"], "max_credits": 5},
        {"completed": PRE4, "start": "WI2027"},
        {"completed": ["CSE 311", "CSE 332", "CSE 344"], "graduate_by": "AU2026"},
        {"completed_credits": None},
        {"completed_credits": {}},
    ],
)
def test_ac31_no_gen_ed_catalog_has_no_slots(mini, kwargs):
    kw = {"start": "AU2026", "graduate_by": "AU2028"}
    kw.update(kwargs)
    plan = make_plan(mini, kw.pop("start"), kw.pop("graduate_by"), **kw)
    for q in plan.quarters:
        assert q.slots == ()
        assert isinstance(q.slots, tuple)
    assert plan.total_credits == sum(q.credits for q in plan.quarters)
    for qd in plan.to_dict()["quarters"]:
        assert qd["slots"] == []


def test_ac31_ac01_unchanged_with_slots_field(mini):
    plan = make_plan(mini, "AU2026", "AU2028")
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], [], 9),
        G("WI2027", ["CSE 143", "MATH 125"], [], 10),
        G("SP2027", ["CSE 311"], [], 4),
        G("AU2027", ["CSE 332"], [], 4),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 30


def test_ac31_infeasible_has_empty_unscheduled_slots(mini):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini, "AU2026", "SP2028")
    assert ei.value.unscheduled == ("CSE 421",)
    assert ei.value.unscheduled_slots == ()
    assert isinstance(ei.value.unscheduled_slots, tuple)


def test_ac31_infeasible_ac18_and_ac19_empty_slots():
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(summer_catalog(), "SP2027", "AU2027")
    assert ei.value.unscheduled_slots == ()
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(parse_catalog(mini_data()), "AU2026", "AU2030", max_credits=4)
    assert ei.value.unscheduled_slots == ()


def test_ac31_gen_ed_names_empty(mini):
    assert mini.gen_ed_names == {}
    assert len(mini.gen_ed_names) == 0


def test_ac31_no_gen_ed_catalog_unchanged_when_gen_ed_key_empty_list_on_course():
    d = mini_data()
    d["courses"]["CSE 142"]["gen_ed"] = []
    cat = parse_catalog(d)
    assert gs(make_plan(cat, "WI2027", "AU2028", completed=PRE4)) == [
        G("WI2027", ["CSE 311"], [], 4),
        G("SP2027", ["CSE 332"], [], 4),
        G("AU2027", ["CSE 421"], [], 3),
    ]


# ------------------------------------------------------------- AC-32..36


def test_ac32_default_gen_ed_plan(mini_ge):
    plan = make_plan(mini_ge, "AU2026", "AU2028")
    assert plan.degree_name == "Mini CS"
    assert plan.ignored_completed == ()
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["A&H"], 14),
        G("WI2027", ["CSE 143", "MATH 125"], ["A&H"], 15),
        G("SP2027", ["CSE 311"], ["DIV", E], 14),
        G("AU2027", ["CSE 332"], [E, E], 14),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 60
    assert isinstance(plan.quarters[0].slots, tuple)
    assert plan.total_credits == sum(q.credits for q in plan.quarters)


def test_ac33_largest_need_rule(mini_ge):
    plan = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5})
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["A&H"], 14),
        G("WI2027", ["CSE 143", "MATH 125"], ["A&H"], 15),
        G("SP2027", ["CSE 311"], ["DIV", E], 14),
        G("AU2027", ["CSE 332"], [E], 9),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 55


def test_ac33_explicit_total_changes_electives(mini_ge):
    # TOTAL=15 with NSc=5: so_far = 30 + 15 + 15 = 60 -> 0 electives.
    # Needs: NSc 5, A&H 10 -> 142 goes A&H (6) -> 2 slots, NSc 124 -> 0, DIV 1 slot.
    plan = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5, "TOTAL": 15})
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["A&H"], 14),
        G("WI2027", ["CSE 143", "MATH 125"], ["A&H"], 15),
        G("SP2027", ["CSE 311"], ["DIV"], 9),
        G("AU2027", ["CSE 332"], [], 4),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 45


def test_ac34_completed_catalog_courses_count(mini_ge):
    plan = make_plan(mini_ge, "WI2027", "AU2028", completed=PRE4)
    assert gs(plan) == [
        G("WI2027", ["CSE 311"], ["A&H", "A&H"], 14),
        G("SP2027", ["CSE 332"], ["DIV", E], 14),
        G("AU2027", ["CSE 421"], [E, E], 13),
    ]
    assert plan.total_credits == 41


def test_ac35_total_already_met(mini_ge):
    plan = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"TOTAL": 100})
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["A&H"], 14),
        G("WI2027", ["CSE 143", "MATH 125"], ["A&H"], 15),
        G("SP2027", ["CSE 311"], ["DIV"], 9),
        G("AU2027", ["CSE 332"], [], 4),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 45
    assert all(E not in q.slots for q in plan.quarters)


def test_ac36_nothing_left(mini_ge):
    plan = make_plan(
        mini_ge,
        "AU2026",
        "AU2026",
        completed=C3,
        completed_credits={"NSc": 10, "A&H": 10, "DIV": 5, "TOTAL": 60},
    )
    assert plan.quarters == ()
    assert plan.total_credits == 0


def test_ac32_slot_credits_10_exact_plan():
    d = mini_ge_data()
    d["gen_ed"]["slot_credits"] = 10
    plan = make_plan(parse_catalog(d), "AU2026", "AU2028")
    # slots: A&H, DIV (need 10, 5 -> 1 each), elective ceil((60-50)/10)=1; each 10 credits
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], [], 9),
        G("WI2027", ["CSE 143", "MATH 125"], [], 10),
        G("SP2027", ["CSE 311"], ["A&H"], 14),
        G("AU2027", ["CSE 332"], ["DIV"], 14),
        G("WI2028", [], [E], 10),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 60


# ------------------------------------------------------------- AC-37, 38


def test_ac37_gen_ed_names(mini_ge):
    names = mini_ge.gen_ed_names
    assert names == {"NSc": "Natural Sciences", "A&H": "Arts and Humanities", "DIV": "Diversity"}
    assert list(names) == ["NSc", "A&H", "DIV"]
    assert isinstance(names, Mapping)


def test_ac38_to_dict_with_slots(mini_ge):
    d = make_plan(mini_ge, "WI2027", "AU2028", completed=PRE4).to_dict()
    assert d == {
        "degree_name": "Mini CS",
        "quarters": [
            {"term": "WI2027", "courses": ["CSE 311"], "slots": ["A&H", "A&H"], "credits": 14},
            {"term": "SP2027", "courses": ["CSE 332"], "slots": ["DIV", E], "credits": 14},
            {"term": "AU2027", "courses": ["CSE 421"], "slots": [E, E], "credits": 13},
        ],
        "ignored_completed": [],
        "total_credits": 41,
    }
    assert d["quarters"][0]["slots"] == ["A&H", "A&H"]
    assert isinstance(d["quarters"][0]["slots"], list)
    json.dumps(d)


# ------------------------------------------------------------- AC-39


class _CustomMapping(Mapping):
    def __init__(self, d):
        self._d = dict(d)

    def __getitem__(self, k):
        return self._d[k]

    def __iter__(self):
        return iter(self._d)

    def __len__(self):
        return len(self._d)


@pytest.mark.parametrize(
    "wrap", [dict, types.MappingProxyType, _CustomMapping], ids=["dict", "mappingproxy", "custom"]
)
def test_ac39_any_mapping(mini_ge, wrap):
    ref = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5})
    got = make_plan(mini_ge, "AU2026", "AU2028", completed_credits=wrap({"NSc": 5}))
    assert got == ref
    assert got.total_credits == 55


def test_ac39_none_empty_omitted_equal(mini_ge):
    base = make_plan(mini_ge, "AU2026", "AU2028")
    assert make_plan(mini_ge, "AU2026", "AU2028", completed_credits=None) == base
    assert make_plan(mini_ge, "AU2026", "AU2028", completed_credits={}) == base
    assert make_plan(mini_ge, "AU2026", "AU2028", completed_credits=types.MappingProxyType({})) == base


def test_ac39_not_mutated(mini_ge):
    cc = {"NSc": 5, "A&H": 3}
    make_plan(mini_ge, "AU2026", "AU2028", completed_credits=cc)
    assert cc == {"NSc": 5, "A&H": 3}
    assert list(cc) == ["NSc", "A&H"]  # no TOTAL key injected
    cc2 = {}
    make_plan(mini_ge, "AU2026", "AU2028", completed_credits=cc2)
    assert cc2 == {}


def test_ac39_total_default_is_sum_of_categories(mini_ge):
    # explicit TOTAL equal to the category sum must equal the defaulted plan
    a = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5, "A&H": 3})
    b = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5, "A&H": 3, "TOTAL": 8})
    assert a == b
    c = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"NSc": 5, "A&H": 3, "TOTAL": 13})
    assert c != a  # extra 5 total credits removes one elective slot
    assert c.total_credits == a.total_credits - 5


def test_ac39_deterministic_and_inputs_untouched(mini_ge):
    completed = list(PRE4)
    p1 = make_plan(mini_ge, "WI2027", "AU2028", completed=completed)
    p2 = make_plan(mini_ge, "WI2027", "AU2028", completed=completed)
    assert p1 == p2
    assert completed == PRE4
    d = mini_ge_data()
    parse_catalog(d)
    assert d == MINI_GE_DATA


# ------------------------------------------------------------- AC-40


def test_ac40_slots_do_not_fit(mini_ge):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini_ge, "AU2026", "AU2026", completed=C3)
    assert ei.value.unscheduled == ()
    assert ei.value.unscheduled_slots == ("A&H", "DIV", E, E, E, E, E)
    assert isinstance(ei.value, AdvisorError)


def test_ac40_max_credits_4(mini_ge):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini_ge, "AU2026", "AU2026", completed=C3, max_credits=4)
    assert ei.value.unscheduled == ()
    assert ei.value.unscheduled_slots == ("NSc", "NSc", "A&H", "A&H", "DIV", E, E, E, E, E)
    assert isinstance(ei.value.unscheduled_slots, tuple)


def test_ac40_courses_unscheduled_but_slots_placed(mini_ge):
    # Window ends SP2028: CSE 421 (AU only) cannot be placed; all slots fit by AU2027.
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(mini_ge, "AU2026", "SP2028")
    assert ei.value.unscheduled == ("CSE 421",)
    assert ei.value.unscheduled_slots == ()


# ------------------------------------------------------------- AC-41


@pytest.mark.parametrize(
    "cc",
    [
        ["A&H"],
        "A&H",
        5,
        {"ART": 5},
        {"A&H": -1},
        {"A&H": 401},
        {"A&H": 2.5},
        {"A&H": 5.0},
        {"A&H": True},
        {"TOTAL": "5"},
        {"TOTAL": -1},
        {"TOTAL": 401},
        {"A&H": 5, "TOTAL": 4},
        {"NSc": 5, "A&H": 5, "TOTAL": 9},
        {"ELECTIVE": 5},
        {"a&h": 5},
    ],
    ids=lambda v: repr(v),
)
def test_ac41_completed_credits_errors(mini_ge, cc):
    with pytest.raises(InputError) as ei:
        make_plan(mini_ge, "AU2026", "AU2028", completed_credits=cc)
    assert isinstance(ei.value, AdvisorError)


def test_ac41_non_empty_without_gen_ed_catalog(mini):
    with pytest.raises(InputError):
        make_plan(mini, "AU2026", "AU2028", completed_credits={"TOTAL": 5})
    with pytest.raises(InputError):
        make_plan(mini, "AU2026", "AU2028", completed_credits={"A&H": 5})
    # empty / None are fine
    make_plan(mini, "AU2026", "AU2028", completed_credits={})
    make_plan(mini, "AU2026", "AU2028", completed_credits=None)


# ------------------------------------------------------------- AC-42


def _gen(fn):
    return _ge_mut(lambda d: fn(d["gen_ed"]))


def _cats_empty_only_fault(d):
    for c in d["courses"].values():
        c.pop("gen_ed", None)
    d["gen_ed"]["categories"] = []


AC42_CASES = {
    "slot0": _gen(lambda g: g.__setitem__("slot_credits", 0)),
    "slot11": _gen(lambda g: g.__setitem__("slot_credits", 11)),
    "slot_float": _gen(lambda g: g.__setitem__("slot_credits", 5.0)),
    "slot_true": _gen(lambda g: g.__setitem__("slot_credits", True)),
    "total0": _gen(lambda g: g.__setitem__("total_credits", 0)),
    "total401": _gen(lambda g: g.__setitem__("total_credits", 401)),
    "total_float": _gen(lambda g: g.__setitem__("total_credits", 60.0)),
    # only fault: categories == [] (all course tags removed so none are undefined)
    "cats_empty": _ge_mut(_cats_empty_only_fault),
    # only fault: a 4th category repeats an existing code; every tag stays valid
    "dup_code": _gen(lambda g: g["categories"].append({"code": "NSc", "name": "Dup", "credits": 5})),
    "code_elective": _gen(lambda g: g["categories"][2].__setitem__("code", "ELECTIVE")),
    "code_total": _gen(lambda g: g["categories"][2].__setitem__("code", "TOTAL")),
    "code_empty": _gen(lambda g: g["categories"][2].__setitem__("code", "")),
    "name_empty": _gen(lambda g: g["categories"][0].__setitem__("name", "")),
    "cat_credits0": _gen(lambda g: g["categories"][0].__setitem__("credits", 0)),
    "cat_credits101": _gen(lambda g: g["categories"][0].__setitem__("credits", 101)),
    "gen_ed_not_object": _ge_mut(lambda d: d.__setitem__("gen_ed", ["NSc"])),
    "course_tag_undefined": _ge_mut(lambda d: d["courses"]["CSE 142"].__setitem__("gen_ed", ["XYZ"])),
    "course_dup_tag": _ge_mut(lambda d: d["courses"]["MATH 124"].__setitem__("gen_ed", ["NSc", "NSc"])),
    "course_gen_ed_not_list": _ge_mut(lambda d: d["courses"]["MATH 124"].__setitem__("gen_ed", "NSc")),
    "course_gen_ed_none": _ge_mut(lambda d: d["courses"]["MATH 124"].__setitem__("gen_ed", None)),
}


@pytest.mark.parametrize("name", sorted(AC42_CASES))
def test_ac42_catalog_errors(name):
    d = AC42_CASES[name](mini_ge_data())
    with pytest.raises(CatalogError) as ei:
        parse_catalog(d)
    assert isinstance(ei.value, AdvisorError)


def test_ac42_mini_without_gen_ed_but_course_tagged():
    d = mini_data()
    d["courses"]["CSE 142"]["gen_ed"] = ["NSc"]
    with pytest.raises(CatalogError):
        parse_catalog(d)


def test_ac42_load_catalog_error(tmp_path):
    d = mini_ge_data()
    d["gen_ed"]["slot_credits"] = 0
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(p)


def test_ac42_load_catalog_ok_gen_ed(tmp_path):
    p = tmp_path / "ge.json"
    p.write_text(json.dumps(mini_ge_data()), encoding="utf-8")
    cat = load_catalog(p)
    assert cat.gen_ed_names == {"NSc": "Natural Sciences", "A&H": "Arts and Humanities", "DIV": "Diversity"}
    assert make_plan(cat, "AU2026", "AU2028").total_credits == 60


# ------------------------------------------------------------- AC-43


@pytest.mark.parametrize(
    "cc",
    [
        {"A&H": 0},
        {"TOTAL": 0},
        {"A&H": 400},
        {"TOTAL": 400},
        {"A&H": 5, "TOTAL": 5},
        {"NSc": 0, "A&H": 0, "DIV": 0, "TOTAL": 0},
    ],
    ids=lambda v: repr(v),
)
def test_ac43_completed_credits_accepted(mini_ge, cc):
    plan = make_plan(mini_ge, "AU2026", "AU2028", completed_credits=cc)
    assert isinstance(plan, Plan)


def test_ac43_zero_equals_omitted(mini_ge):
    base = make_plan(mini_ge, "AU2026", "AU2028")
    assert make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 0, "TOTAL": 0}) == base


def test_ac43_total_equals_sum_vs_one_less(mini_ge):
    make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 5, "TOTAL": 5})
    with pytest.raises(InputError):
        make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 5, "TOTAL": 4})


def test_ac43_value_bounds_both_sides(mini_ge):
    make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 400})
    with pytest.raises(InputError):
        make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 401})
    make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 0})
    with pytest.raises(InputError):
        make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": -1})


@pytest.mark.parametrize(
    "path,value",
    [
        (("slot_credits",), 1),
        (("slot_credits",), 10),
        (("total_credits",), 1),
        (("total_credits",), 400),
        (("categories", 0, "credits"), 1),
        (("categories", 0, "credits"), 100),
    ],
)
def test_ac43_catalog_boundaries_accepted(path, value):
    d = mini_ge_data()
    node = d["gen_ed"]
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    assert isinstance(parse_catalog(d), Catalog)


def test_ac43_course_gen_ed_empty_or_absent():
    d = mini_ge_data()
    d["courses"]["CSE 143"]["gen_ed"] = []
    assert "gen_ed" not in d["courses"]["CSE 311"]
    cat = parse_catalog(d)
    assert gs(make_plan(cat, "AU2026", "AU2028")) == gs(make_plan(parse_catalog(mini_ge_data()), "AU2026", "AU2028"))


def test_ac43_slot_credits_1_plan():
    d = mini_ge_data()
    d["gen_ed"]["slot_credits"] = 1
    plan = make_plan(parse_catalog(d), "AU2026", "AU2028")
    # categories: NSc 0, A&H 10, DIV 5 -> 15 slots; so_far = 30 + 15; electives 60-45 = 15
    labels = [s for q in plan.quarters for s in q.slots]
    assert labels == ["A&H"] * 10 + ["DIV"] * 5 + [E] * 15
    assert plan.total_credits == 30 + 30
    assert all(q.credits <= 15 for q in plan.quarters)


def test_ac43_slot_credits_10_total_400_infeasible():
    # slots: A&H, DIV, then electives ceil((400-50)/10)=35. Only one slot per
    # quarter fits (courses <=5 credits, 10+5 <=15): SP2027 A&H, AU2027 DIV,
    # WI2028 E, SP2028 E, AU2028 E -> 32 electives left over.
    d = mini_ge_data()
    d["gen_ed"]["slot_credits"] = 10
    d["gen_ed"]["total_credits"] = 400
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(parse_catalog(d), "AU2026", "AU2028")
    assert ei.value.unscheduled == ()
    assert ei.value.unscheduled_slots == (E,) * 32


# ------------------------------------------------------------- AC-44


@pytest.mark.parametrize("need,count", [(5, 1), (6, 2), (10, 2), (11, 3)])
def test_ac44_round_up(need, count):
    d = mini_data()
    d["gen_ed"] = {
        "slot_credits": 5,
        "total_credits": 20,
        "categories": [{"code": "X", "name": "Ex", "credits": need}],
    }
    plan = make_plan(parse_catalog(d), "AU2026", "AU2028")
    labels = [s for q in plan.quarters for s in q.slots]
    assert labels == ["X"] * count
    assert plan.total_credits == 30 + 5 * count


def test_ac44_exact_plan_need_6():
    d = mini_data()
    d["gen_ed"] = {
        "slot_credits": 5,
        "total_credits": 20,
        "categories": [{"code": "X", "name": "Ex", "credits": 6}],
    }
    plan = make_plan(parse_catalog(d), "AU2026", "AU2028")
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["X"], 14),
        G("WI2027", ["CSE 143", "MATH 125"], ["X"], 15),
        G("SP2027", ["CSE 311"], [], 4),
        G("AU2027", ["CSE 332"], [], 4),
        G("WI2028", [], [], 0),
        G("SP2028", [], [], 0),
        G("AU2028", ["CSE 421"], [], 3),
    ]
    assert plan.total_credits == 40


def test_ac44_need_6_via_completed_credits(mini_ge):
    # A&H need 10 - 4 = 6 -> 2 slots (CSE 142 goes to NSc: need 10 > 6); DIV 1; TOTAL met
    plan = make_plan(mini_ge, "AU2026", "AU2028", completed_credits={"A&H": 4, "TOTAL": 100})
    labels = [s for q in plan.quarters for s in q.slots]
    assert labels == ["A&H", "A&H", "DIV"]


# ------------------------------------------------------------- round 2


def test_trailing_trim_keeps_slot_only_quarter_and_drops_later_empty():
    # Spec: quarters run "through the last quarter containing at least one
    # course or slot". C3 completed -> S empty, so no courses at all.
    # Step G: C credits 12; needs NSc 10, A&H 10, DIV 5 -> slots NSc,NSc,A&H,A&H,DIV;
    # so_far = 12 + 0 + 25 = 37 -> ceil(23/5) = 5 ELECTIVE. Queue = 10 slots.
    # Each quarter holds 3 slots (15 credits): AU2026 3, WI2027 3, SP2027 3, AU2027 1.
    # Window AU2026..SP2028 = AU26, WI27, SP27, AU27, WI28, SP28; the last two are
    # empty and must be dropped (a trim that ignores slots would give quarters == ()).
    d = mini_ge_data()
    plan = make_plan(parse_catalog(d), "AU2026", "SP2028", completed=C3)
    assert gs(plan) == [
        G("AU2026", [], ["NSc", "NSc", "A&H"], 15),
        G("WI2027", [], ["A&H", "DIV", E], 15),
        G("SP2027", [], [E, E, E], 15),
        G("AU2027", [], [E], 5),
    ]
    assert plan.total_credits == 50
    assert len(plan.quarters) == 4
    assert plan.quarters[-1].courses == ()
    assert [q.term for q in plan.quarters] == ["AU2026", "WI2027", "SP2027", "AU2027"]


def test_ac42_dup_code_is_only_fault_and_baseline_ok():
    d = AC42_CASES["dup_code"](mini_ge_data())
    codes = [c["code"] for c in d["gen_ed"]["categories"]]
    assert codes == ["NSc", "A&H", "DIV", "NSc"]
    # every course tag refers to a defined code
    for c in d["courses"].values():
        assert set(c.get("gen_ed", [])) <= set(codes)
    with pytest.raises(CatalogError):
        parse_catalog(d)


def test_ac42_cats_empty_is_only_fault():
    d = AC42_CASES["cats_empty"](mini_ge_data())
    assert d["gen_ed"]["categories"] == []
    assert all(not c.get("gen_ed") for c in d["courses"].values())
    with pytest.raises(CatalogError):
        parse_catalog(d)
    # control: same tag-free catalog with one category is valid
    d["gen_ed"]["categories"] = [{"code": "NSc", "name": "N", "credits": 10}]
    parse_catalog(d)


def test_stepG_courses_processed_in_ascending_id_order():
    # slot_credits 1 -> slot count == remaining need. total_credits 1 -> no electives.
    # Cats X=6, Y=7, Z=12 (order X,Y,Z). Tags: CSE 142 [X,Z] (4cr), CSE 143 [Z] (5cr),
    # MATH 124 [Y,Z] (5cr), MATH 125 none (completed, in C). S gets MATH 124, CSE 142,
    # CSE 143 in that insertion order (all_of order; 143's prereq 142 is already in S).
    # Ascending id: 142, 143, 124, 125:
    #   142: T={X(6),Z(12)} -> Z, Z=8;  143: Z -> Z=3;  124: T={Y(7),Z(3)} -> Y, Y=2.
    #   Final X6 Y2 Z3 = 11 slots.
    # Other orders differ: reverse (125,124,143,142) -> X2 Y7 Z2;
    # C-then-S / S-then-C (insertion-based) -> X6 Y7 Z0 (13 slots).
    d = mini_data()
    d["courses"]["CSE 142"]["gen_ed"] = ["X", "Z"]
    d["courses"]["CSE 143"]["gen_ed"] = ["Z"]
    d["courses"]["MATH 124"]["gen_ed"] = ["Y", "Z"]
    d["gen_ed"] = {
        "slot_credits": 1,
        "total_credits": 1,
        "categories": [
            {"code": "X", "name": "X", "credits": 6},
            {"code": "Y", "name": "Y", "credits": 7},
            {"code": "Z", "name": "Z", "credits": 12},
        ],
    }
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["MATH 124", "CSE 142", "CSE 143"]}]
    cat = parse_catalog(d)
    plan = make_plan(cat, "AU2026", "WI2027", completed=["MATH 125"])
    # AU2026: eligible 142 (height 2), 124 (height 1) = 9cr; 6 slots fill to 15.
    # WI2027: 143 (5) then remaining 5 slots.
    assert gs(plan) == [
        G("AU2026", ["CSE 142", "MATH 124"], ["X"] * 6, 15),
        G("WI2027", ["CSE 143"], ["Y", "Y", "Z", "Z", "Z"], 10),
    ]
    assert plan.total_credits == 25
