"""Planner behavior for specs/starting-course.md. Test names carry the AC id."""
import copy
from types import MappingProxyType

import pytest

from advisor.planner import (InfeasiblePlanError, InputError, load_catalog, make_plan,
                             parse_catalog, resolve_starting_points)
from sc_helpers import (BAD_STARTING_POINTS, PRECHANGE, REAL_PATH, START_POINT, course, flat,
                        plain_data, quarters, start_data, state, two_point_data)

WIN = ("AU2026", "AU2028")


@pytest.fixture
def start():
    return parse_catalog(start_data())


@pytest.fixture(scope="module")
def real():
    return load_catalog(REAL_PATH)


def seq(*courses):
    terms = ["AU2026", "WI2027", "SP2027", "AU2027", "WI2028"]
    # START courses are offered every quarter, but summer is excluded by default.
    return [(t, [c]) for t, c in zip(terms, courses)]


# ---------------------------------------------------------------- AC-1, AC-2

def test_ac1_default_starts_at_first_option(start):
    plan = make_plan(start, *WIN)
    assert quarters(plan) == seq("P 101", "P 102", "P 103", "X 200")
    assert plan.total_credits == 16
    assert set(plan.to_dict()) == {"degree_name", "quarters", "ignored_completed", "total_credits"}
    assert [q["slots"] for q in plan.to_dict()["quarters"]] == [[], [], [], []]


@pytest.mark.parametrize("choice,expected", [
    ("P 102", ("P 102", "P 103", "X 200")),
    ("P 103", ("P 103", "X 200")),
    ("P 101", ("P 101", "P 102", "P 103", "X 200")),
])
def test_ac2_chosen_start(start, choice, expected):
    plan = make_plan(start, *WIN, starting_points={"prog": choice})
    assert quarters(plan) == seq(*expected)
    assert plan.total_credits == 4 * len(expected)


@pytest.mark.parametrize("value", ["p 102", "  P   102  "])
def test_ac2_chosen_course_id_is_normalized(start, value):
    assert flat(make_plan(start, *WIN, starting_points={"prog": value})) == ["P 102", "P 103", "X 200"]
    assert resolve_starting_points(start, {"prog": value}) == [state("prog", "P 102", False)]


def test_ac2_planner_does_not_strip_spaces_inside_ids(start):
    # "like completed": normalize() keeps the space, so "P102" names no option.
    with pytest.raises(InputError):
        resolve_starting_points(start, {"prog": "P102"})


def test_ac2_starting_points_is_the_eighth_positional_parameter(start):
    plan = make_plan(start, "AU2026", "AU2028", (), 15, False, None, {"prog": "P 103"})
    assert flat(plan) == ["P 103", "X 200"]


def test_ac2_any_mapping_is_accepted(start):
    m = MappingProxyType({"prog": "P 103"})
    assert flat(make_plan(start, *WIN, starting_points=m)) == ["P 103", "X 200"]


# ---------------------------------------------------------------- AC-3, AC-4

AC3 = [
    ((), ("P 101", "P 102", "P 103", "X 200"), "P 101", True),
    (("P 101",), ("P 102", "P 103", "X 200"), "P 102", False),
    (("P 110",), ("P 102", "P 103", "X 200"), "P 102", False),
    (("P 102",), ("P 103", "X 200"), "P 103", False),
    (("P 103",), ("X 200",), None, False),
    (("P 113",), ("X 200",), None, False),
]


@pytest.mark.parametrize("done,courses,first,assumed", AC3,
                         ids=["none", "P101", "P110", "P102", "P103", "P113"])
def test_ac3_completed(start, done, courses, first, assumed):
    assert quarters(make_plan(start, *WIN, completed=list(done))) == seq(*courses)
    assert resolve_starting_points(start, None, done) == [state("prog", first, assumed)]
    assert resolve_starting_points(start, completed=list(done)) == [state("prog", first, assumed)]


def test_ac3_completed_is_normalized_in_resolve_and_plan(start):
    assert resolve_starting_points(start, completed=["  p   110 "]) == [state("prog", "P 102", False)]
    assert flat(make_plan(start, *WIN, completed=["p 110"])) == ["P 102", "P 103", "X 200"]


def test_ac3_completed_generator_counts_for_the_start(start):
    plan = make_plan(start, *WIN, completed=(c for c in ["P 102"]))
    assert flat(plan) == ["P 103", "X 200"]


def test_ac3_unrelated_or_unknown_completed_keeps_default(start):
    assert resolve_starting_points(start, completed=["X 200", "NOPE 1"]) == [state("prog", "P 101", True)]


@pytest.mark.parametrize("choice,done,first", [
    ("P 101", ["P 102"], "P 103"),
    ("P 103", ["P 101"], "P 103"),
    ("P 102", ["P 110"], "P 102"),
    ("P 101", ["P 101"], "P 102"),
    ("P 103", ["P 103"], None),
    ("P 101", ["P 113"], None),
])
def test_ac4_choice_and_completed_take_the_later(start, choice, done, first):
    got = resolve_starting_points(start, {"prog": choice}, done)
    assert got == [state("prog", first, False)]
    expected = {"P 102": ["P 102", "P 103", "X 200"], "P 103": ["P 103", "X 200"], None: ["X 200"]}[first]
    assert flat(make_plan(start, *WIN, completed=done, starting_points={"prog": choice})) == expected


def test_ac3_explicit_default_is_not_assumed(start):
    assert resolve_starting_points(start, {"prog": "P 101"}) == [state("prog", "P 101", False)]


def test_ac3_default_is_taken_from_data_not_the_first_option():
    d = start_data()
    d["degree"]["starting_points"][0]["default"] = "P 102"
    cat = parse_catalog(d)
    assert resolve_starting_points(cat) == [state("prog", "P 102", True)]
    assert flat(make_plan(cat, *WIN)) == ["P 102", "P 103", "X 200"]


# ---------------------------------------------------------------- sequence rules

def test_ac1_links_count_toward_urgency():
    d = start_data()
    d["courses"]["AAA 100"] = course()  # sorts before P 101 and has nothing after it
    d["degree"]["requirements"].append({"type": "all_of", "courses": ["AAA 100"]})
    plan = make_plan(parse_catalog(d), *WIN, max_credits=4)
    assert flat(plan) == ["P 101", "P 102", "P 103", "AAA 100", "X 200"]


def test_ac2_missing_prereqs_of_a_sequence_course_are_added_first():
    d = start_data()
    d["courses"]["Q 100"] = course()
    d["courses"]["P 102"]["prereqs"] = [["Q 100"]]
    plan = make_plan(parse_catalog(d), *WIN, starting_points={"prog": "P 102"})
    assert quarters(plan) == [("AU2026", ["Q 100"]), ("WI2027", ["P 102"]),
                              ("SP2027", ["P 103"]), ("AU2027", ["X 200"])]


def test_ac1_sequence_is_added_before_requirements():
    d = start_data()
    d["degree"]["requirements"][0]["courses"] = ["P 113", "P 103"]  # P 113 listed first
    assert flat(make_plan(parse_catalog(d), *WIN)) == ["P 101", "P 102", "P 103", "X 200"]


def test_ac1_sequence_is_scheduled_even_if_no_requirement_needs_it():
    d = start_data()
    d["courses"]["Y 100"] = course()
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["Y 100"]}]
    cat = parse_catalog(d)
    assert sorted(flat(make_plan(cat, *WIN))) == ["P 101", "P 102", "P 103", "Y 100"]
    assert sorted(flat(make_plan(cat, *WIN, completed=["P 103"]))) == ["Y 100"]


def test_ac1_sequence_courses_count_toward_gen_ed_and_total_credits():
    d = start_data()
    d["courses"]["P 101"]["gen_ed"] = ["RSN"]
    d["gen_ed"] = {"slot_credits": 4, "total_credits": 24,
                   "categories": [{"code": "RSN", "name": "Reasoning", "credits": 4}]}
    out = make_plan(parse_catalog(d), *WIN, max_credits=20).to_dict()
    slots = [s for q in out["quarters"] for s in q["slots"]]
    assert slots == ["ELECTIVE", "ELECTIVE"]  # RSN covered by P 101; 24 - 16 = 8
    assert out["total_credits"] == 24


def test_ac10_short_window_is_infeasible(start):
    with pytest.raises(InfeasiblePlanError) as ei:
        make_plan(start, "AU2026", "SP2027")
    assert ei.value.unscheduled == ("X 200",)


@pytest.mark.parametrize("choice", ["P 101", "P 102", None])
@pytest.mark.parametrize("summer", [False, True])
def test_ac21_consecutive_options_never_share_a_quarter(start, choice, summer):
    sp = None if choice is None else {"prog": choice}
    plan = make_plan(start, *WIN, max_credits=20, include_summer=summer, starting_points=sp)
    when = {c: i for i, (_, cs) in enumerate(quarters(plan)) for c in cs}
    order = [c for c in ("P 101", "P 102", "P 103") if c in when]
    assert len(order) == (2 if choice == "P 102" else 3)
    assert [when[c] for c in order] == sorted({when[c] for c in order})


def test_ac21_real_data_at_20_credits(real):
    plan = make_plan(real, "AU2026", "SP2030", max_credits=20)
    when = {c: i for i, (_, cs) in enumerate(quarters(plan)) for c in cs}
    assert (when["CSE 121"], when["CSE 122"], when["CSE 123"]) == (0, 1, 2)


def test_ac21_options_linked_by_recommendation_in_a_later_group():
    d = start_data()
    d["courses"]["P 102"]["recommended"] = [["P 110"], ["P 113", "P 101"]]
    plan = make_plan(parse_catalog(d), *WIN, max_credits=20)
    assert quarters(plan)[:2] == [("AU2026", ["P 101"]), ("WI2027", ["P 102"])]


def test_ac21_option_before_start_scheduled_for_a_requirement_still_precedes_start():
    d = start_data()
    d["degree"]["requirements"].insert(0, {"type": "all_of", "courses": ["P 101"]})
    plan = make_plan(parse_catalog(d), *WIN, max_credits=20, starting_points={"prog": "P 102"})
    assert quarters(plan) == seq("P 101", "P 102", "P 103", "X 200")


# ---------------------------------------------------------------- recommended is information only

def test_ac8_recommended_alone_has_no_effect_on_plans():
    d = plain_data()
    d["courses"]["P 102"]["recommended"] = [["P 101"]]
    d["degree"]["requirements"] = [{"type": "all_of", "courses": ["P 102", "P 113"]}]
    cat = parse_catalog(d)
    assert quarters(make_plan(cat, *WIN)) == [("AU2026", ["P 102", "P 113"])]
    assert cat.unlocks("P 101") == []


def test_ac1_unlocks_covers_prerequisites_only(start):
    assert start.unlocks("P 101") == []
    assert start.unlocks("P 103") == ["X 200"]


# ---------------------------------------------------------------- AC-5, AC-6, AC-8 (plans)

def test_ac5_real_default_plan(real):
    plan = make_plan(real, "AU2026", "SP2030", max_credits=18)  # raises if infeasible
    assert plan.total_credits == 180
    when = {c: t for t, cs in quarters(plan) for c in cs}
    assert (when["CSE 121"], when["CSE 122"], when["CSE 123"]) == ("AU2026", "WI2027", "SP2027")
    assert resolve_starting_points(real) == [state("programming", "CSE 121", True)]


def check_prechange(cat, name, starting_points):
    case = PRECHANGE[name]
    kw = dict(case["args"], starting_points=starting_points)
    if "plan" in case:
        assert make_plan(cat, **kw).to_dict() == case["plan"]
    else:
        with pytest.raises(InfeasiblePlanError) as ei:
            make_plan(cat, **kw)
        assert list(ei.value.unscheduled) == case["unscheduled"]
        assert list(ei.value.unscheduled_slots) == case["unscheduled_slots"]


@pytest.mark.parametrize("name", list(PRECHANGE))
def test_ac6_cse123_gives_the_pre_change_plan(real, name):
    check_prechange(real, name, {"programming": "CSE 123"})


def test_ac6_headline_numbers(real):
    plan = make_plan(real, "AU2026", "SP2030", max_credits=18,
                     starting_points={"programming": "CSE 123"})
    assert plan.total_credits == 182
    assert plan.quarters[0].courses == ("CSE 123", "MATH 124", "MATH 208")


@pytest.mark.parametrize("name", ["done_123", "done_143"])
def test_ac6_nothing_is_added_once_every_option_is_done(real, name):
    check_prechange(real, name, None)


@pytest.mark.parametrize("done,first", [
    (["CSE 142"], "CSE 122"), (["CSE 121"], "CSE 122"), (["CSE 122"], "CSE 123"),
    (["CSE 143"], None), (["CSE 123"], None), (["cse  142"], "CSE 122"),
])
def test_ac5_real_done_by(real, done, first):
    assert resolve_starting_points(real, completed=done) == [state("programming", first, False)]


def test_ac8_catalog_without_the_new_keys_plans_as_before():
    cat = parse_catalog(plain_data())
    plan = make_plan(cat, *WIN)
    assert quarters(plan) == [("AU2026", ["P 103"]), ("WI2027", ["X 200"])]
    assert make_plan(cat, *WIN, starting_points=None) == plan
    assert make_plan(cat, *WIN, starting_points={}) == plan
    assert resolve_starting_points(cat) == []
    assert resolve_starting_points(cat, {}) == []
    assert cat.starting_points == []


def test_ac8_empty_values_equal_missing_keys():
    d = plain_data()
    d["degree"]["starting_points"] = []
    for c in d["courses"].values():
        c["recommended"] = []
    cat = parse_catalog(d)
    assert cat.starting_points == []
    assert make_plan(cat, *WIN) == make_plan(parse_catalog(plain_data()), *WIN)


# ---------------------------------------------------------------- AC-19, AC-20

@pytest.mark.parametrize("bad", BAD_STARTING_POINTS, ids=repr)
def test_ac19_invalid_starting_points(start, bad):
    with pytest.raises(InputError):
        make_plan(start, *WIN, starting_points=bad)
    with pytest.raises(InputError):
        resolve_starting_points(start, bad)


@pytest.mark.parametrize("bad", ["", [("prog", "P 101")], 5, {"PROG": "P 101"}, {"prog": "P 110"},
                                 {"prog": ["P 101"]}, {"prog": "P 101", "zzz": "P 101"}], ids=repr)
def test_ac19_more_invalid_starting_points(start, bad):
    with pytest.raises(InputError):
        make_plan(start, *WIN, starting_points=bad)
    with pytest.raises(InputError):
        resolve_starting_points(start, bad)


def test_ac19_validated_even_when_every_option_is_done(start):
    with pytest.raises(InputError):
        make_plan(start, *WIN, completed=["P 103"], starting_points={"prog": "X 200"})


def test_ac19_mapping_on_catalog_without_starting_points():
    cat = parse_catalog(plain_data())
    with pytest.raises(InputError):
        make_plan(cat, *WIN, starting_points={"prog": "P 101"})
    with pytest.raises(InputError):
        resolve_starting_points(cat, {"prog": "P 101"})


@pytest.mark.parametrize("empty", [None, {}])
def test_ac20_none_and_empty_behave_as_omitted(start, empty):
    assert make_plan(start, *WIN, starting_points=empty) == make_plan(start, *WIN)
    assert resolve_starting_points(start, empty) == [state("prog", "P 101", True)]


# ---------------------------------------------------------------- AC-22

def test_ac22_starting_points_property_shape_and_isolation(start):
    first = start.starting_points
    assert first == [START_POINT]
    first[0]["options"][0]["done_by"].append("zzz")
    first[0]["options"][0]["course"] = "zzz"
    first[0]["options"].pop()
    first[0]["default"] = "zzz"
    first.append({})
    assert start.starting_points == [START_POINT]
    assert start.starting_points is not start.starting_points
    assert flat(make_plan(start, *WIN)) == ["P 101", "P 102", "P 103", "X 200"]
    with pytest.raises(AttributeError):
        start.starting_points = []


def test_ac22_resolve_result_is_isolated(start):
    first = resolve_starting_points(start)
    first[0]["start"] = "P 103"
    first.append({})
    assert resolve_starting_points(start) == [state("prog", "P 101", True)]


def test_ac22_no_call_changes_its_inputs():
    data = two_point_data()
    snapshot = copy.deepcopy(data)
    cat = parse_catalog(data)
    assert data == snapshot
    choice, done = {"prog": "p 102"}, [" p  101 "]
    make_plan(cat, *WIN, completed=done, starting_points=choice)
    resolve_starting_points(cat, choice, done)
    assert choice == {"prog": "p 102"} and done == [" p  101 "]
    assert data == snapshot


def test_ac22_catalog_is_not_tied_to_the_input_dict():
    data = start_data()
    cat = parse_catalog(data)
    data["degree"]["starting_points"][0]["options"][0]["done_by"].append("X 200")
    data["degree"]["starting_points"][0]["default"] = "P 103"
    assert cat.starting_points == [START_POINT]


# ---------------------------------------------------------------- AC-23

def test_ac23_two_starting_points():
    cat = parse_catalog(two_point_data())
    assert [p["id"] for p in cat.starting_points] == ["prog", "lang"]
    assert resolve_starting_points(cat) == [state("prog", "P 101", True), state("lang", "Q 101", True)]
    plan = make_plan(cat, *WIN, max_credits=20)
    assert quarters(plan) == [("AU2026", ["P 101", "Q 101"]), ("WI2027", ["P 102", "Q 102"]),
                              ("SP2027", ["P 103"]), ("AU2027", ["X 200"])]


@pytest.mark.parametrize("choice,states,courses", [
    ({"lang": "Q 102"}, [("prog", "P 101", True), ("lang", "Q 102", False)],
     ["P 101", "P 102", "P 103", "Q 102", "X 200"]),
    ({"prog": "P 103"}, [("prog", "P 103", False), ("lang", "Q 101", True)],
     ["P 103", "Q 101", "Q 102", "X 200"]),
])
def test_ac23_choosing_one_leaves_the_other_at_default(choice, states, courses):
    cat = parse_catalog(two_point_data())
    assert resolve_starting_points(cat, choice) == [state(*s) for s in states]
    assert sorted(flat(make_plan(cat, *WIN, starting_points=choice))) == courses


def test_ac23_done_state_is_per_starting_point():
    cat = parse_catalog(two_point_data())
    assert resolve_starting_points(cat, completed=["Q 102"]) == [
        state("prog", "P 101", True), state("lang", None, False)]


def test_ac3_resolve_is_public():
    import advisor.planner

    assert "resolve_starting_points" in advisor.planner.__all__
