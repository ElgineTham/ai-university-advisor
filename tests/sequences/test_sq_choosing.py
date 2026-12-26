"""Section 2, choosing: AC-13. The fixture follows the Chemistry table of the spec for Biology."""
from types import MappingProxyType

import pytest

from advisor.planner import make_plan, parse_catalog
from sq_helpers import (GENERAL, asked, c, chem_like, courses, data, opt, planned, quarters, run,
                        seq, terms, tkey)

ORGANIC = ["CHEM 237", "CHEM 238", "CHEM 239"]


def bio():
    cs, req = chem_like()
    return data(cs, [req])


@pytest.mark.parametrize("choice", ["full", "middle", "short"])
def test_ac13_each_choice_gives_that_set(choice):
    assert planned(run(bio(), sequences={"chemistry": choice})) == sorted(GENERAL[choice])


@pytest.mark.parametrize("value", [None, {}])
def test_ac13_no_choice_gives_the_full_set(value):
    assert planned(run(bio(), sequences=value)) == sorted(GENERAL["full"])


def test_ac13_any_mapping_is_accepted():
    plan = make_plan(parse_catalog(bio()), "AU2026", "SP2030",
                     sequences=MappingProxyType({"chemistry": "short"}))
    assert planned(plan) == sorted(GENERAL["short"])


@pytest.mark.parametrize("done,expected", [
    # CHEM 143 and 145 are in the first choice: the full set stays, although the middle set
    # would have fewer credits left (15 against 20 for CHEM 143)
    (["CHEM 143"], ["CHEM 153", *ORGANIC]),
    (["CHEM 145"], ["CHEM 155", "CHEM 165", *ORGANIC]),
    (["CHEM 143", "CHEM 153"], ORGANIC),
    (["CHEM 237"], ["CHEM 142", "CHEM 152", "CHEM 162", "CHEM 238", "CHEM 239"]),
    (["CHEM 120"], ["CHEM 220", "CHEM 221"]),
    (["CHEM 120", "CHEM 220", "CHEM 221"], []),
    # CHEM 223 is only in the middle options: 15 left, the default has 30
    (["CHEM 223"], ["CHEM 142", "CHEM 152", "CHEM 224"]),
    # CHEM 220 is only in the short option: all options are allowed
    (["CHEM 220"], ["CHEM 120", "CHEM 221"]),
    (["CHEM 224"], ["CHEM 142", "CHEM 152", "CHEM 223"]),
    # courses of both kinds: all options, and step 5 decides
    (["CHEM 143", "CHEM 223"], ["CHEM 153", "CHEM 224"]),
    (["CHEM 142", "CHEM 220"], ["CHEM 120", "CHEM 221"]),
    (["CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 220"], ["CHEM 239"]),
    # in the first choice
    (["CHEM 142"], ["CHEM 152", "CHEM 162", *ORGANIC]),
    (["CHEM 142", "CHEM 152"], ["CHEM 162", *ORGANIC]),
], ids=["143", "145", "143_153", "237", "120", "short_done", "223", "220", "224", "143_223",
        "142_220", "full_nearly_done_220", "142", "142_152"])
def test_ac13_without_a_choice_completed_courses_decide(done, expected):
    assert planned(run(bio(), done)) == sorted(expected)


@pytest.mark.parametrize("done,choice,expected", [
    (["CHEM 143"], "full", ["CHEM 153", *ORGANIC]),
    (["CHEM 145"], "full", ["CHEM 155", "CHEM 165", *ORGANIC]),
    (["CHEM 145"], "middle", ["CHEM 155", "CHEM 223", "CHEM 224"]),
    (["CHEM 143", "CHEM 153"], "full", ORGANIC),
    (["CHEM 143", "CHEM 153"], "middle", ["CHEM 223", "CHEM 224"]),
    (["CHEM 257"], "full", ["CHEM 142", "CHEM 152", "CHEM 162", "CHEM 238", "CHEM 239"]),
    (["CHEM 142", "CHEM 152", "CHEM 162"], "middle", ["CHEM 223", "CHEM 224"]),
], ids=["143_full", "145_full", "145_middle", "143_153_full", "143_153_middle", "257_full",
        "general_done_middle"])
def test_ac13_within_a_choice_a_started_option_is_continued(done, choice, expected):
    assert planned(run(bio(), done, sequences={"chemistry": choice})) == sorted(expected)


def test_ac13_143_with_full_gives_153_then_organic():
    at = terms(run(bio(), ["CHEM 143"], sequences={"chemistry": "full"}))
    assert tkey(at["CHEM 153"]) < tkey(at["CHEM 237"]) < tkey(at["CHEM 238"]) < tkey(at["CHEM 239"])


@pytest.mark.parametrize("done,choice", [
    (["CHEM 120", "CHEM 220", "CHEM 221"], "full"),
    (["CHEM 120", "CHEM 220"], "middle"),
    (["CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238"], "short"),
], ids=["short_done_full", "short_partly_middle", "full_partly_short"])
def test_ac13_a_given_choice_wins_over_completed_courses(done, choice):
    plan = run(bio(), done, sequences={"chemistry": choice})
    assert planned(plan) == sorted(set(GENERAL[choice]) - set(done))


def test_ac13_the_default_choice_given_is_not_the_same_as_no_choice():
    done = ["CHEM 120", "CHEM 220"]
    assert planned(run(bio(), done)) == ["CHEM 221"]
    assert planned(run(bio(), done, sequences={"chemistry": "full"})) == sorted(GENERAL["full"])


# ---------------------------------------------------------------- step 2, "Allowed options"

def chosen(options, done=(), ids=("x", "y"), extra=None, **kw):
    cs = courses(*[f"{a} {i}" for a in "ABDE" for i in range(1, 6)])
    cs.update(extra or {})
    return planned(run(data(cs, [asked("s", list(ids), *options)]), done, **kw))


def test_ac13_a_course_in_both_choices_does_not_open_the_other_choices():
    """E 1 is in f2 (first choice) and g (second). Only f1 and f2 are allowed: f2 has 10 left.
    With all options, g would have nothing left."""
    options = [opt("f1", "A 1", "A 2", "A 3", choice="x"),
               opt("f2", "E 1", "A 4", "A 5", choice="x"), opt("g", "E 1", choice="y")]
    assert chosen(options, ["E 1"]) == ["A 4", "A 5"]


def test_ac13_a_course_only_in_the_second_choice_opens_it():
    options = [opt("f", "A 1", "A 2", "A 3", choice="x"), opt("g", "B 1", "B 2", choice="y")]
    assert chosen(options) == ["A 1", "A 2", "A 3"]
    assert chosen(options, ["B 1"]) == ["B 2"]
    assert chosen(options, ["B 1"], sequences={"s": "x"}) == ["A 1", "A 2", "A 3"]


def test_ac13_a_course_only_in_the_third_choice_opens_all():
    options = [opt("f", "A 1", "A 2", choice="x"), opt("g", "B 1", choice="y"),
               opt("h", "D 1", "D 2", choice="z")]
    assert chosen(options, ["D 2"], ids=("x", "y", "z")) == ["D 1"]


@pytest.mark.parametrize("done,expected", [
    (["A 4", "B 1"], ["A 5"]),                # the other first-choice option wins
    (["A 1", "B 1", "B 2"], ["B 3"]),         # the second choice wins
    (["A 1", "A 2", "B 1"], ["A 3"]),         # the default wins
])
def test_ac13_completed_courses_of_both_kinds(done, expected):
    options = [opt("f1", "A 1", "A 2", "A 3", choice="x"), opt("f2", "A 4", "A 5", choice="x"),
               opt("g", "B 1", "B 2", "B 3", choice="y")]
    assert chosen(options, done) == expected


# the first option listed belongs to the second choice
SECOND_FIRST = [opt("g", "B 1", "B 2", choice="y"), opt("f", "A 1", choice="x"),
                opt("h", "D 1", "D 2", "D 3", "D 4", choice="y")]


@pytest.mark.parametrize("done,expected", [
    ([], ["A 1"]),                  # the default is the first allowed option, not the first listed
    (["E 1"], ["A 1"]),             # a course in no option
    (["A 1"], []),
    (["B 1"], ["B 2"]),
    # all allowed, so the default is the first listed (g, 10 left); h (15 left) loses, and
    # f, with 5 left, is no candidate
    (["D 1"], ["B 1", "B 2"]),
], ids=["nothing", "unrelated", "first_choice", "g_started", "h_started"])
def test_ac13_the_first_option_listed_is_of_the_second_choice(done, expected):
    assert chosen(SECOND_FIRST, done) == expected


def test_ac13_a_stand_in_does_not_open_the_other_choices():
    """H 1 counts as B 1 but is in no option itself: only the first choice stays allowed."""
    assert chosen(SECOND_FIRST, ["H 1"], extra={"H 1": c(counts_as="B 1")}) == ["A 1"]


def test_ac13_without_choices_every_option_is_allowed():
    content = data(courses("A 1", "A 2", "A 3", "B 1", "B 2"),
                   [seq("s", opt("f", "A 1", "A 2", "A 3"), opt("g", "B 1", "B 2"))])
    assert planned(run(content, ["B 1"])) == ["B 2"]


def test_ac13_same_input_same_plan():
    a = quarters(run(bio(), ["CHEM 143"], sequences={"chemistry": "full"}))
    assert a == quarters(run(bio(), ["CHEM 143"], sequences={"chemistry": "full"}))
