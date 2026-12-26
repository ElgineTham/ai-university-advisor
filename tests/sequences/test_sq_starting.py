"""Section 3, several starting questions: AC-15."""
import pytest

from sq_helpers import (CHEM_POINT, GENERAL, all_of, asked, c, courses, data, n_of, opt, planned,
                        quarters, run, seq, terms, tkey, two_questions)

LOW = {"math": "MATH 120", "chemistry": "CHEM 110"}


def before(plan, first, second):
    at = terms(plan)
    assert tkey(at[first]) < tkey(at[second]), at


def test_ac15_both_defaults():
    assert planned(run(two_questions())) == sorted([*GENERAL["full"], "MATH 124"])


def test_ac15_both_questions_answered_low():
    plan = run(two_questions(), starting_points=LOW)
    assert planned(plan) == sorted([*GENERAL["full"], "MATH 124", "MATH 120", "CHEM 110"])
    before(plan, "CHEM 110", "CHEM 142")
    before(plan, "MATH 120", "MATH 124")


@pytest.mark.parametrize("answers,extra", [
    ({"math": "MATH 120"}, "MATH 120"), ({"chemistry": "CHEM 110"}, "CHEM 110")])
def test_ac15_one_question_answered(answers, extra):
    plan = run(two_questions(), starting_points=answers)
    assert planned(plan) == sorted([*GENERAL["full"], "MATH 124", extra])


@pytest.mark.parametrize("has_sequence,expected", [
    (True, ["CHEM 120"]), (False, ["CHEM 110", "CHEM 120", "CHEM 142"])],
    ids=["sequence", "no_sequence"])
def test_ac15_an_unneeded_starting_point_depends_on_having_a_sequence(has_sequence, expected):
    """Section 3 (narrowed): the same degree, asking for CHEM 120 once as a sequence and once as an
    `all_of`. Nothing needs CHEM 110 or 142. Without a sequence the rule of
    specs/starting-course.md stays: the chosen start and what follows it are planned."""
    req = (seq("s", opt("a", "CHEM 120"), opt("b", "CHEM 121")) if has_sequence
           else all_of("CHEM 120"))
    cs = courses("CHEM 110", "CHEM 120", "CHEM 121", "CHEM 142", "CHEM 143", "CHEM 145")
    plan = run(data(cs, [req], starting_points=[CHEM_POINT]),
               starting_points={"chemistry": "CHEM 110"})
    assert planned(plan) == expected
    if not has_sequence:
        before(plan, "CHEM 110", "CHEM 142")


@pytest.mark.parametrize("done", [[], ["CHEM 120"]], ids=["chosen", "from_completed"])
@pytest.mark.parametrize("answer", [None, "CHEM 110", "CHEM 142"])
def test_ac15_the_short_set_has_no_chem_110_or_142(done, answer):
    kw = {} if done else {"sequences": {"chemistry": "short"}}
    if answer:
        kw["starting_points"] = {"chemistry": answer}
    plan = run(two_questions(), done, **kw)
    assert planned(plan) == sorted({*GENERAL["short"], "MATH 124"} - set(done))


def test_ac15_a_point_that_changes_nothing_leaves_the_plan_identical():
    base = run(two_questions(), sequences={"chemistry": "short"})
    low = run(two_questions(), sequences={"chemistry": "short"},
              starting_points={"chemistry": "CHEM 110"})
    assert quarters(low) == quarters(base)


def test_ac15_the_other_question_still_works_with_the_short_set():
    plan = run(two_questions(), sequences={"chemistry": "short"}, starting_points=LOW)
    assert planned(plan) == sorted([*GENERAL["short"], "MATH 120", "MATH 124"])
    before(plan, "MATH 120", "MATH 124")


def test_ac15_needed_by_another_requirement():
    plan = run(two_questions([all_of("CHEM 142")]), sequences={"chemistry": "short"},
               starting_points=LOW)
    assert {"CHEM 110", "CHEM 142", "CHEM 120"} <= set(planned(plan))
    before(plan, "CHEM 110", "CHEM 142")


def test_ac15_needed_as_the_suggested_course_of_another_requirement():
    """AMBIGUOUS for a course that is only one of several in a list; here it is the one picked."""
    plan = run(two_questions([n_of(1, "CHEM 142", "CHEM 143")]), sequences={"chemistry": "short"},
               starting_points=LOW)
    assert {"CHEM 110", "CHEM 142"} <= set(planned(plan))


@pytest.mark.parametrize("chain", [1, 2])
def test_ac15_needed_only_as_a_prerequisite(chain):
    content = two_questions()
    cs = content["courses"]
    if chain == 1:
        cs["CHEM 120"]["prereqs"] = [["CHEM 142"]]
    else:
        cs["Q 1"] = c(prereqs=[["CHEM 142"]])
        cs["CHEM 120"]["prereqs"] = [["Q 1"]]
    plan = run(content, sequences={"chemistry": "short"}, starting_points=LOW)
    before(plan, "CHEM 110", "CHEM 142")
    before(plan, "CHEM 142", "CHEM 120")


@pytest.mark.parametrize("choice,expected", [
    ("x", ["CHEM 110", "CHEM 142"]), ("y", ["CHEM 120"])])
def test_ac15_the_picked_option_decides_not_any_option(choice, expected):
    s = asked("chemistry", ["x", "y"], opt("reg", "CHEM 142", choice="x"),
              opt("alt", "CHEM 120", choice="y"))
    cs = {k: c() for k in ("CHEM 110", "CHEM 120", "CHEM 142", "CHEM 143", "CHEM 145")}
    content = data(cs, [s], starting_points=[CHEM_POINT])
    plan = run(content, sequences={"chemistry": choice}, starting_points={"chemistry": "CHEM 110"})
    assert planned(plan) == expected


@pytest.mark.parametrize("done", ["CHEM 143", "CHEM 145"])
def test_ac15_a_done_by_course_completed(done):
    plan = run(two_questions(), [done], starting_points={"chemistry": "CHEM 110"},
               sequences={"chemistry": "full"})
    assert not {"CHEM 110", "CHEM 142"} & set(planned(plan))


def test_ac15_completed_chem_110_is_not_planned_again():
    plan = run(two_questions(), ["CHEM 110"], starting_points={"chemistry": "CHEM 110"})
    assert "CHEM 110" not in planned(plan) and "CHEM 142" in planned(plan)


def test_ac15_completed_honors_calculus_and_chemistry_low():
    plan = run(two_questions(), ["MATH 134"], starting_points=LOW)
    assert not {"MATH 120", "MATH 124"} & set(planned(plan))
    before(plan, "CHEM 110", "CHEM 142")


def test_ac15_summer_and_a_low_limit_keep_the_order():
    plan = run(two_questions(), starting_points=LOW, include_summer=True, max_credits=10)
    before(plan, "CHEM 110", "CHEM 142")
    before(plan, "MATH 120", "MATH 124")
