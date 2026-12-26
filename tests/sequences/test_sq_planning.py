"""AC-9 (the picked option doesn't fit) and AC-10 (inside an option, courses behave as others)."""
import copy

import pytest

from advisor.planner import InfeasiblePlanError
from sq_brute import unneeded_fewer
from sq_helpers import (all_of, asked, c, courses, data, missing, n_of, opt, planned, quarters,
                        run, seq, terms, tkey)

IDS = [f"{x} {i}" for x in "ABDE" for i in range(1, 6)]


def major(*reqs, **overrides):
    """major(seq, A_1=c(...)) replaces the course "A 1"."""
    cs = courses(*IDS)
    for key, value in overrides.items():
        cs[key.replace("_", " ")] = value
    return data(cs, list(reqs))


A3 = seq("s", opt("a", "A 1", "A 2", "A 3"), opt("b", "B 1"))


# ---------------------------------------------------------------- AC-9

def test_ac9_the_default_does_not_fit_and_an_unstarted_option_is_not_tried():
    assert missing(major(A3), end="WI2027", max_credits=5) == ["A 3"]


def test_ac9_exactly_fits():
    assert planned(run(major(A3), end="SP2027", max_credits=5)) == ["A 1", "A 2", "A 3"]


STARTED = seq("s", opt("a", "A 1", "A 2", "A 3", "A 4"), opt("b", "B 1", "B 2", "B 3"))


def test_ac9_neither_the_picked_option_nor_another_candidate_fits():
    """B 1, B 2 done: B is picked; the other candidate, the default A, doesn't fit either. What is
    named is what the first pick misses."""
    content = major(STARTED, B_3=c(offered=["SU"]), A_4=c(offered=["SU"]))
    assert missing(content, ["B 1", "B 2"]) == ["B 3"]


def test_ac9_a_started_option_that_does_not_fit_gives_way_to_the_default():
    """Changed by step 6 (2026-12-25); before, this was infeasible."""
    content = major(STARTED, B_3=c(offered=["SU"]))
    assert planned(run(content, ["B 1", "B 2"])) == ["A 1", "A 2", "A 3", "A 4"]


def test_ac9_a_chosen_option_that_does_not_fit():
    content = major(asked("s", ["x", "y"], opt("a", "A 1", choice="x"),
                          opt("b", "B 1", "B 2", "B 3", choice="y")))
    assert missing(content, end="WI2027", max_credits=5, sequences={"s": "y"}) == ["B 3"]
    assert planned(run(content, end="WI2027", max_credits=5)) == ["A 1"]


def test_ac9_a_prerequisite_that_is_never_offered():
    content = major(seq("s", opt("a", "A 1"), opt("b", "B 1")),
                    A_1=c(prereqs=[["E 1"]]), E_1=c(offered=["SU"]))
    assert missing(content) == ["A 1", "E 1"]


# ---------------------------------------------------------------- AC-10

def test_ac10_prerequisites_inside_an_option():
    content = major(seq("s", opt("a", "A 3", ["A 2", "D 1"], "A 1"), opt("b", "B 1")),
                    A_3=c(prereqs=[["A 2"]]), A_2=c(prereqs=[["A 1"]]))
    at = terms(run(content))
    assert sorted(at) == ["A 1", "A 2", "A 3"]
    assert tkey(at["A 1"]) < tkey(at["A 2"]) < tkey(at["A 3"])


def test_ac10_a_prerequisite_outside_the_option_is_added():
    content = major(seq("s", opt("a", "A 1"), opt("b", "B 1")), A_1=c(prereqs=[["E 1"]]))
    at = terms(run(content))
    assert sorted(at) == ["A 1", "E 1"] and tkey(at["E 1"]) < tkey(at["A 1"])


def test_ac10_quarters_offered():
    content = major(seq("s", opt("a", "A 1", "A 2"), opt("b", "B 1")),
                    A_1=c(offered=["SP"]), A_2=c(offered=["AU"], prereqs=[["A 1"]]))
    assert terms(run(content)) == {"A 1": "SP2027", "A 2": "AU2027"}


def test_ac10_summer():
    content = major(seq("s", opt("a", "A 1"), opt("b", "B 1")), A_1=c(offered=["SU"]))
    assert terms(run(content, include_summer=True)) == {"A 1": "SU2027"}
    assert missing(content) == ["A 1"]


def test_ac10_credit_limit_applies_to_the_option():
    assert [len(x) for _, x, _ in quarters(run(major(A3), max_credits=10)) if x] == [2, 1]
    assert [len(x) for _, x, _ in quarters(run(major(A3), max_credits=15)) if x] == [3]


def test_ac10_an_option_with_one_slot():
    content = major(seq("s", opt("a", "A 1"), opt("b", "B 1")))
    assert planned(run(content)) == ["A 1"]
    assert planned(run(content, ["B 1"])) == []


def test_ac10_two_sequences_are_picked_separately():
    content = major(seq("s", opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2")),
                    seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "E 2")))
    assert planned(run(content)) == ["A 1", "A 2", "D 1", "D 2"]
    assert planned(run(content, ["B 1"])) == ["B 2", "D 1", "D 2"]
    assert planned(run(content, ["E 2"])) == ["A 1", "A 2", "E 1"]
    assert planned(run(content, ["B 2", "E 1"])) == ["B 1", "E 2"]


def test_ac10_a_course_in_two_unlabeled_sequences_is_planned_once():
    content = major(seq("s", opt("a", "E 1", "A 1"), opt("b", "B 1")),
                    seq("t", opt("c", "E 1", "D 1"), opt("d", "B 2")))
    assert planned(run(content)) == ["A 1", "D 1", "E 1"]


def test_ac10_a_course_of_one_sequence_can_start_an_option_of_another():
    content = major(seq("s", opt("a", "E 1"), opt("b", "B 1")),
                    seq("t", opt("c", "D 1", "D 2"), opt("d", "E 1", "B 2")))
    assert planned(run(content, ["E 1"])) == ["B 2"]


@pytest.mark.parametrize("own,count", [(False, 1), (True, 2)])
def test_ac10_a_course_in_a_sequence_and_in_an_n_of_list(own, count):
    other = n_of(1, "A 1", "D 1", **({"own_courses": True} if own else {}))
    content = major(seq("s", opt("a", "A 1"), opt("b", "B 1"), own=own or None), other)
    assert len(planned(run(content))) == count


def test_ac10_a_course_of_a_non_default_option_that_is_also_in_an_n_of_list():
    content = major(seq("s", opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2")), n_of(1, "B 1", "D 1"))
    assert planned(run(content, ["B 1"])) == ["B 2"]


def test_ac10_the_sequence_next_to_other_requirement_types():
    content = major(A3, all_of("D 1"), n_of(2, "E 1", "E 2", "E 3"),
                    {"name": "Cr", "type": "credits", "min": 6, "courses": ["D 2", "D 3", "D 4"]})
    assert planned(run(content)) == ["A 1", "A 2", "A 3", "D 1", "D 2", "D 3", "E 1", "E 2"]


# "The option is then replaced by today's requirements": the same plan as the hand-written
# all_of and n_of, whatever the situation.

def pair(completed=(), own=False, **overrides):
    options = [opt("a", "A 1", ["A 2", "D 2"], "A 3", ["A 4", "D 4"]), opt("b", "B 1")]
    label = {"own_courses": True} if own else {}
    other = n_of(2, "A 2", "A 4", "E 1", "E 2", **label)
    with_seq = major(seq("s", *options, own=own or None), other, **overrides)
    plain = major(all_of("A 1", "A 3", **label),
                  n_of(1, "A 2", "D 2", suggested=["A 2"], **label),
                  n_of(1, "A 4", "D 4", suggested=["A 4"], **label),
                  copy.deepcopy(other), **overrides)
    return with_seq, plain, list(completed)


CASES = {
    "new": pair(),
    "labeled": pair(own=True),
    "prerequisites": pair(A_2=c(prereqs=[["E 3"]]), A_3=c(prereqs=[["A 1"], ["A 2", "D 2"]])),
    "first_alternative_never_offered": pair(A_2=c(offered=["SU"])),
    "first_alternative_overlaps_a_completed": pair(["E 4"], E_4=c(overlaps=["A 2"])),
    "labeled_overlap": pair(["E 4"], own=True, E_4=c(overlaps=["A 2"])),
    "one_course_slot_overlaps_a_completed": pair(["E 4"], E_4=c(overlaps=["A 1"])),
    "alternatives_overlap": pair(own=True, A_2=c(overlaps=["D 2"])),
    "partly_done": pair(["D 4", "A 3", "E 1"]),
    "labeled_partly_done": pair(["D 4", "A 2", "A 4"], own=True),
    "quarters": pair(A_1=c(offered=["SP"]), A_3=c(offered=["WI"], prereqs=[["A 1"]])),
}


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("limit,summer", [(5, False), (12, False), (18, True)])
def test_ac10_same_plan_as_todays_requirements(name, limit, summer):
    with_seq, plain, done = CASES[name]
    kw = dict(max_credits=limit, include_summer=summer)
    assert outcome(with_seq, done, **kw) == outcome(plain, done, **kw)


def outcome(content, done, **kw):
    try:
        return quarters(run(content, done, **kw))
    except InfeasiblePlanError as e:
        return "infeasible", sorted(e.unscheduled)


# The same, for the order in which the planner takes the requirements: by hand, a prerequisite
# group [P 1 or P 4] of P 6 gets P 1 when P 6 is taken before P 4. "Settled": in a major with
# sequences the group uses the picked option's course, so fewer courses may be planned.

P = {"P 1": c(), "P 4": c(), "P 6": c(prereqs=[["P 1", "P 4"]]), "P 9": c()}


def s_of(*ids):
    return seq("s", opt("a", *ids), opt("b", "P 9"))


@pytest.mark.parametrize("with_seq,by_hand", [
    ([s_of("P 6", "P 4")], [all_of("P 6", "P 4")]),
    ([all_of("P 6"), s_of("P 4")], [all_of("P 6"), all_of("P 4")]),
    ([s_of("P 6"), all_of("P 4")], [all_of("P 6"), all_of("P 4")]),
], ids=["inside_one_option", "sequence_after_an_all_of", "sequence_before_an_all_of"])
def test_ac10_the_sequence_is_replaced_where_it_stands(with_seq, by_hand):
    got, want = run(data(P, with_seq)), run(data(P, by_hand))
    assert (quarters(got) == quarters(want)
            or unneeded_fewer(P, planned(got), planned(want), [])), (planned(got), planned(want))


def test_ac10_a_prerequisite_group_uses_the_course_of_the_picked_option():
    """P 6 needs "P 1 or P 4"; the option's slots are P 6 and P 4: P 1 isn't planned."""
    plan = run(data(P, [s_of("P 6", "P 4")]))
    assert planned(plan) == ["P 4", "P 6"]
    assert tkey(terms(plan)["P 4"]) < tkey(terms(plan)["P 6"])
