"""Section 1, the picking rule: AC-1 to AC-7."""
import inspect

import pytest

from advisor.planner import make_plan
from sq_helpers import (all_of, c, courses, data, n_of, opt, planned, quarters, rejects_catalog,
                        run, seq)

IDS = [f"{x} {i}" for x in "ABDE" for i in range(1, 7)]


def major(*options, overrides=None, extra=(), own=None):
    cs = courses(*IDS)
    cs.update(overrides or {})
    return data(cs, [seq("s", *options, own=own), *extra])


def test_contract_make_plan_sequences_is_the_last_parameter_and_optional():
    params = inspect.signature(make_plan).parameters
    assert list(params)[-1] == "sequences"
    assert params["sequences"].default is None


# ---------------------------------------------------------------- AC-1: nothing completed

@pytest.mark.parametrize("options,expected", [
    ([opt("a", "A 1", "A 2", "A 3"), opt("b", "B 1")], ["A 1", "A 2", "A 3"]),
    ([opt("b", "B 1"), opt("a", "A 1", "A 2", "A 3")], ["B 1"]),
    ([opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2")], ["A 1", "A 2"]),
    ([opt("b", "B 1", "B 2"), opt("a", "A 1", "A 2")], ["B 1", "B 2"]),
    ([opt("a", "A 1", "A 2"), opt("b", "B 1"), opt("d", "D 1")], ["A 1", "A 2"]),
], ids=["longer_default", "shorter_first", "tie", "tie_reversed", "three_options"])
def test_ac1_a_new_student_gets_the_first_option(options, expected):
    assert planned(run(major(*options))) == expected


def test_ac1_courses_in_no_option_do_not_move_the_default():
    content = major(opt("a", "A 1", "A 2"), opt("b", "B 1"))
    assert planned(run(content, ["E 1", "E 2"])) == ["A 1", "A 2"]


def test_ac1_an_unknown_completed_course_changes_nothing():
    plan = run(major(opt("a", "A 1", "A 2"), opt("b", "B 1")), ["ZZZ 999"])
    assert planned(plan) == ["A 1", "A 2"]
    assert plan.to_dict()["ignored_completed"] == ["ZZZ 999"]


def test_ac1_a_new_student_gets_the_default_though_another_option_is_needed_elsewhere():
    """The pick looks at completed courses, not at what the rest of the degree needs."""
    content = major(opt("a", "A 1"), opt("b", "B 1"), extra=[all_of("B 1")])
    assert planned(run(content)) == ["A 1", "B 1"]


# ---------------------------------------------------------------- AC-2: a started option

TWO = [opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2")]


@pytest.mark.parametrize("done,expected", [
    (["B 1"], ["B 2"]),
    (["B 2"], ["B 1"]),
    (["b 1"], ["B 2"]),
    (["A 1"], ["A 2"]),
    (["A 2"], ["A 1"]),
], ids=["first_of_b", "second_of_b", "written_differently", "first_of_a", "second_of_a"])
def test_ac2_a_started_option_is_continued(done, expected):
    assert planned(run(major(*TWO), done)) == expected


def test_ac2_the_third_option_is_continued():
    content = major(*TWO, opt("d", "D 1", "D 2"))
    assert planned(run(content, ["D 2"])) == ["D 1"]


@pytest.mark.parametrize("first,second,expected", [("a", "b", ["A 1"]), ("b", "a", ["B 1"])])
def test_ac2_a_course_in_both_options_keeps_the_default(first, second, expected):
    options = {"a": opt("a", "E 1", "A 1"), "b": opt("b", "E 1", "B 1")}
    assert planned(run(major(options[first], options[second]), ["E 1"])) == expected


def test_ac2_a_course_that_is_an_alternative_in_the_default_does_not_make_a_candidate():
    """E 1 is in a slot of the default, so B is no candidate although B would have nothing left."""
    content = major(opt("a", ["A 1", "E 1"], "A 2"), opt("b", "E 1"))
    assert planned(run(content, ["E 1"])) == ["A 2"]


def test_ac2_a_shorter_option_made_of_default_courses_is_no_candidate():
    content = major(opt("a", "A 1", "A 2"), opt("b", "A 1"))
    assert planned(run(content, ["A 1"])) == ["A 2"]


def test_ac2_shared_and_own_course_completed_the_option_with_the_own_course_wins():
    content = major(opt("a", "E 1", "A 1", "A 2"), opt("b", "E 1", "B 1", "B 2"))
    assert planned(run(content, ["E 1", "B 1"])) == ["B 2"]


def test_ac2_a_started_option_that_still_has_more_left_than_the_default_loses():
    """Literal reading of step 5 (fewest credits left), though AC-2 says "that option is
    continued": A has 5 left, B has 10."""
    content = major(opt("a", "A 1"), opt("b", "B 1", "B 2", "B 3"))
    assert planned(run(content, ["B 1"])) == ["A 1"]


# ---------------------------------------------------------------- AC-3: never mixed

@pytest.mark.parametrize("done,expected", [
    (["A 1", "B 1"], ["A 2"]),          # one short in each: tie, both 5 done, data order
    (["A 2", "B 2"], ["A 1"]),
    (["A 1", "B 2"], ["A 2"]),
    (["A 1", "B 1", "B 2"], []),
    (["A 1", "A 2", "B 1"], []),
])
def test_ac3_one_course_short_in_two_options_is_not_enough(done, expected):
    assert planned(run(major(*TWO), done)) == expected


def test_ac3_courses_of_two_options_do_not_add_up_to_one():
    content = major(opt("a", "A 1", "A 2", "A 3"), opt("b", "B 1", "B 2", "B 3"))
    assert planned(run(content, ["A 1", "B 2", "B 3"])) == ["B 1"]
    assert planned(run(content, ["A 1", "A 3", "B 2"])) == ["A 2"]


# ---------------------------------------------------------------- AC-4: fewest credits, ties

@pytest.mark.parametrize("a2,b2,expected", [
    (5, 4, ["B 2"]),
    (4, 5, ["A 2"]),
    (5, 5, ["A 2"]),
], ids=["b_less_left", "a_less_left", "equal"])
def test_ac4_fewest_credits_left_wins(a2, b2, expected):
    content = major(*TWO, overrides={"A 2": c(a2), "B 2": c(b2)})
    assert planned(run(content, ["A 1", "B 1"])) == expected


def test_ac4_credits_left_not_the_number_of_courses():
    """A has two 2-credit courses left (4), B one 5-credit course."""
    content = major(opt("a", "A 1", "A 2", "A 3"), opt("b", "B 1", "B 2"),
                    overrides={"A 2": c(2), "A 3": c(2)})
    assert planned(run(content, ["A 1", "B 1"])) == ["A 2", "A 3"]


@pytest.mark.parametrize("first,second,expected", [
    (3, 9, ["B 2"]),         # B: 3 left (first course), A: 5 left
    (6, 1, ["A 2"]),         # B: 6 left although the alternative has 1 credit
    (5, 1, ["B 2"]),         # 5 and 5: B has more completed (8 against 5)
], ids=["first_cheap", "first_dear", "first_equal"])
def test_ac4_an_unfilled_slot_counts_the_credits_of_its_first_course(first, second, expected):
    content = major(opt("a", "A 1", "A 2"), opt("b", "B 1", ["B 2", "B 3"]),
                    overrides={"B 1": c(8), "B 2": c(first), "B 3": c(second)})
    assert planned(run(content, ["A 1", "B 1"])) == expected


@pytest.mark.parametrize("a1,b1,expected", [(5, 6, ["B 2"]), (6, 5, ["A 2"]), (5, 5, ["A 2"])])
def test_ac4_first_tie_breaker_more_credits_completed(a1, b1, expected):
    content = major(*TWO, overrides={"A 1": c(a1), "B 1": c(b1)})
    assert planned(run(content, ["A 1", "B 1"])) == expected


def test_ac4_first_tie_breaker_counts_credits_not_courses():
    """B: two 3-credit courses done (6). D: one 8-credit course done. Both have 5 left."""
    content = major(opt("a", "A 1", "A 2", "A 3"), opt("b", "B 1", "B 2", "B 3"),
                    opt("d", "D 1", "D 2"),
                    overrides={"B 1": c(3), "B 2": c(3), "D 1": c(8)})
    assert planned(run(content, ["B 1", "B 2", "D 1"])) == ["D 2"]


def test_ac4_an_untouched_default_loses_the_tie_to_a_started_option():
    content = major(opt("a", "A 1"), opt("b", "B 1", "B 2"))
    assert planned(run(content, ["B 1"])) == ["B 2"]


@pytest.mark.parametrize("first,second,expected", [("b", "d", ["B 2"]), ("d", "b", ["D 2"])])
def test_ac4_second_tie_breaker_the_order_in_the_data(first, second, expected):
    options = {"b": opt("b", "B 1", "B 2"), "d": opt("d", "D 1", "D 2")}
    content = major(opt("a", "A 1", "A 2", "A 3"), options[first], options[second])
    for done in (["B 1", "D 1"], ["D 1", "B 1"]):
        assert planned(run(content, done)) == expected


@pytest.mark.parametrize("done", [["B 1", "B 2"], ["B 1", "B 2", "A 1"]])
def test_ac4_all_of_a_non_default_option_completed_nothing_more_is_planned(done):
    assert planned(run(major(*TWO), done)) == []


@pytest.mark.parametrize("done", [["A 1", "A 2"], ["A 1", "A 2", "B 1"],
                                  ["A 1", "A 2", "B 1", "B 2"]])
def test_ac4_all_of_the_default_completed_nothing_more_is_planned(done):
    assert planned(run(major(*TWO), done)) == []


# ---------------------------------------------------------------- AC-5: counts_as

def honors(**overrides):
    cs = {"M 1": c(), "M 2": c(), "H 1": c(counts_as="M 1"), "H 2": c(counts_as="M 2"),
          "B 1": c(), "B 2": c()}
    cs.update(overrides)
    return cs


@pytest.mark.parametrize("own", [False, True], ids=["unlabeled", "labeled"])
def test_ac5_a_stand_in_fills_a_one_course_slot(own):
    content = data(honors(), [seq("s", opt("a", "M 1", "B 1"), opt("b", "B 2"), own=own)])
    assert planned(run(content, ["H 1"])) == ["B 1"]


@pytest.mark.parametrize("own", [False, True], ids=["unlabeled", "labeled"])
def test_ac5_stand_ins_for_every_slot_leave_nothing(own):
    content = data(honors(), [seq("s", opt("a", "M 1", "M 2"), opt("b", "B 1"), own=own)])
    assert planned(run(content, ["H 1", "H 2"])) == []


def test_ac5_regular_and_honors_courses_mixed_fill_the_regular_option():
    """H 1 and M 2 done: the regular option has nothing left, the honors one has H 2."""
    content = data(honors(), [seq("s", opt("a", "M 1", "M 2"), opt("b", "H 1", "H 2"))])
    assert planned(run(content, ["H 1", "M 2"])) == []


def test_ac5_a_stand_in_meets_a_prerequisite_inside_an_option():
    content = data(honors(**{"B 1": c(prereqs=[["M 1"]])}),
                   [seq("s", opt("a", "B 1"), opt("b", "B 2"))])
    assert planned(run(content, ["H 1"])) == ["B 1"]


def test_ac5_a_stand_in_does_not_make_an_option_a_candidate():
    """H 2 counts as M 2, a course of B only, and isn't in B itself: the default stays, though
    B would have nothing left."""
    content = data(honors(), [seq("s", opt("a", "B 1", "B 2"), opt("b", "M 2"))])
    assert planned(run(content, ["H 2"])) == ["B 1", "B 2"]


def test_ac5_a_stand_in_counts_in_the_credits_left_of_a_candidate():
    """B has B 1 done itself and M 2 filled by H 2: nothing left, against 10 of the default."""
    content = data(honors(**{"D 1": c()}),
                   [seq("s", opt("a", "M 1", "D 1"), opt("b", "B 1", "M 2"))])
    assert planned(run(content, ["B 1", "H 2"])) == []


@pytest.mark.parametrize("h_credits", [5, 9])
def test_ac5_the_tie_breaker_counts_only_own_courses(h_credits):
    """A: M 1 filled by H 1 (not A's own course), M 2 left. B: B 1 done, B 2 left."""
    content = data(honors(**{"H 1": c(h_credits, counts_as="M 1")}),
                   [seq("s", opt("a", "M 1", "M 2"), opt("b", "B 1", "B 2"))])
    assert planned(run(content, ["H 1", "B 1"])) == ["B 2"]


def test_ac5_an_honors_option_is_a_candidate_through_its_own_course():
    """H 1 is in no slot of the default and is completed itself: B wins the tie with its own H 1."""
    content = data(honors(), [seq("s", opt("a", "M 1", "M 2"), opt("b", "H 1", "H 2"))])
    assert planned(run(content, ["H 1"])) == ["H 2"]


def test_ac5_the_regular_course_does_not_stand_in_for_the_honors_course():
    content = data(honors(), [seq("s", opt("a", "H 1", "H 2"), opt("b", "B 1", "B 2"))])
    assert planned(run(content, ["M 1"])) == ["H 1", "H 2"]


def test_ac5_a_stand_in_fills_a_slot_with_several_courses():
    """AMBIGUOUS: step 1 says a slot is filled if a completed course counts as one of its courses.
    Today's n_of, which the slot becomes, doesn't accept stand-ins. Literal reading of AC-5."""
    content = data(honors(), [seq("s", opt("a", ["M 1", "B 1"], "B 2"), opt("b", "M 2"))])
    assert planned(run(content, ["H 1"])) == ["B 2"]


# ---------------------------------------------------------------- AC-6: several courses in a slot

MULTI = [opt("a", ["A 1", "A 2", "A 3"], "A 4"), opt("b", "B 1", "B 2", "B 3")]


@pytest.mark.parametrize("done,expected", [
    ([], ["A 1", "A 4"]),
    (["A 4"], ["A 1"]),
    (["A 1"], ["A 4"]),
    (["A 2"], ["A 4"]),
    (["A 3"], ["A 4"]),
    (["A 1", "A 2"], ["A 4"]),
    (["A 2", "A 4"], []),
])
def test_ac6_a_completed_course_fills_the_slot_else_the_first_is_suggested(done, expected):
    assert planned(run(major(*MULTI), done)) == expected


def test_ac6_the_first_is_suggested_though_another_has_fewer_credits():
    content = major(*MULTI, overrides={"A 2": c(1), "A 3": c(1)})
    assert planned(run(content)) == ["A 1", "A 4"]


def test_ac6_the_first_is_suggested_though_it_has_a_prerequisite():
    content = major(*MULTI, overrides={"A 1": c(prereqs=[["E 1"]])})
    assert planned(run(content)) == ["A 1", "A 4", "E 1"]


def test_ac6_the_order_in_the_slot_decides_not_the_id():
    content = major(opt("a", ["A 3", "A 1"]), opt("b", "B 1"))
    assert planned(run(content)) == ["A 3"]


def test_ac6_two_slots_with_alternatives_give_two_courses():
    content = major(opt("a", ["A 1", "A 2"], ["A 3", "A 4"]), opt("b", "B 1"))
    assert planned(run(content)) == ["A 1", "A 3"]
    assert planned(run(content, ["A 2"])) == ["A 3"]
    assert planned(run(content, ["A 4"])) == ["A 1"]


@pytest.mark.parametrize("own", [True, False])
def test_ac6_one_course_cannot_be_in_two_slots_of_an_option(own):
    rejects_catalog(major(opt("a", ["A 1", "A 2"], ["A 1", "A 3"]), opt("b", "B 1"), own=own))


def test_ac6_one_completed_course_does_not_fill_labeled_slots_of_two_sequences():
    content = data(courses(*IDS), [
        seq("s", opt("a", ["E 1", "A 1"]), opt("b", "B 1"), own=True),
        seq("t", opt("a", ["E 1", "A 2"]), opt("b", "B 2"), own=True)])
    assert planned(run(content, ["E 1"])) in (["A 1"], ["A 2"])


# ---------------------------------------------------------------- AC-7: labeled and unlabeled

def shared(seq_own, other_own, first_slot):
    other = n_of(1, "E 1", "A 2")
    if other_own:
        other["own_courses"] = True
    option = opt("a", first_slot)
    return data(courses(*IDS), [seq("s", option, opt("b", "B 1"), own=seq_own or None), other])


@pytest.mark.parametrize("seq_own,other_own,count", [
    (False, False, 1), (True, False, 1), (False, True, 1), (True, True, 2)])
@pytest.mark.parametrize("first_slot", ["E 1", ["E 1", "A 1"]], ids=["one", "several"])
def test_ac7_a_course_is_used_twice_unless_both_are_labeled(seq_own, other_own, count, first_slot):
    plan = planned(run(shared(seq_own, other_own, first_slot)))
    assert len(plan) == count and "E 1" in plan
    if count == 2 and first_slot == "E 1":
        assert plan == ["A 2", "E 1"]


@pytest.mark.parametrize("own,more", [(True, 1), (False, 0)])
def test_ac7_a_completed_course_counts_once_when_labeled(own, more):
    assert len(planned(run(shared(own, own, ["E 1", "A 1"]), ["E 1"]))) == more


@pytest.mark.parametrize("own,expected", [(True, 2), (False, 1)])
def test_ac7_two_sequences_sharing_a_slot(own, expected):
    content = data(courses(*IDS), [
        seq("s", opt("a", ["E 1", "A 1"]), opt("b", "B 1"), own=own),
        seq("t", opt("a", ["E 1", "A 2"]), opt("b", "B 2"), own=own)])
    assert len(planned(run(content))) == expected


def test_ac7_own_courses_false_is_unlabeled():
    content = data(courses(*IDS), [
        seq("s", opt("a", "E 1"), opt("b", "B 1"), own=False),
        seq("t", opt("a", "E 1"), opt("b", "B 2"), own=False)])
    assert planned(run(content)) == ["E 1"]


def test_ac7_the_label_holds_for_every_slot():
    """Three slots, each also offered to one labeled n_of: the n_of needs a fourth course."""
    content = data(courses(*IDS), [
        seq("s", opt("a", "A 1", ["A 2", "D 1"], "A 3"), opt("b", "B 1"), own=True),
        n_of(1, "A 1", "A 2", "A 3", "E 1", own_courses=True)])
    assert planned(run(content)) == ["A 1", "A 2", "A 3", "E 1"]


def test_ac7_a_labeled_all_of_keeps_a_course_of_a_several_course_slot():
    content = data(courses(*IDS), [
        seq("s", opt("a", ["E 1", "A 1"]), opt("b", "B 1"), own=True),
        all_of("E 1", own_courses=True)])
    assert planned(run(content)) == ["A 1", "E 1"]


def test_ac7_an_option_that_was_not_picked_reserves_nothing():
    """B 1 is in the sequence's other option only; the labeled n_of may use it."""
    content = data(courses(*IDS), [
        seq("s", opt("a", "A 1"), opt("b", "B 1"), own=True),
        n_of(1, "B 1", "E 1", own_courses=True)])
    assert planned(run(content, ["A 1", "B 1"])) == []


def test_contract_same_input_same_plan_and_completed_order_does_not_matter():
    content = major(*MULTI, opt("d", "D 1", "D 2"))
    first = quarters(run(content, ["B 1", "D 1", "A 2"]))
    for done in (["A 2", "D 1", "B 1"], ["D 1", "A 2", "B 1"]):
        assert quarters(run(content, done)) == first
