"""The recounter's own checks, on made-up catalogs: it must reject wrong plans, or AC-18 to AC-20
prove nothing. Also the option-picking rule of section 1 as the tests implement it."""
import pytest

from mcb_helpers import expected_option, expand, picked, problems


def course(credits=5, prereqs=(), **extra):
    return {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
            "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True, "gen_ed": [],
            "source": "https://www.washington.edu/x", **extra}


COURSES = {
    "A 1": course(), "A 2": course(), "B 1": course(), "B 2": course(), "C 1": course(3),
    "H 1": course(counts_as="A 1"), "D 1": course(), "D 2": course(), "D 3": course(),
}


def seq(*options, sid="s", **extra):
    return {"type": "sequence", "id": sid, "name": sid,
            "options": [{"id": i, "label": i, "slots": s, **({"choice": c} if c else {})}
                        for i, s, c in options], **extra}


def degree(*requirements):
    return {"degree": {"name": "T", "requirements": list(requirements)}}


TWO = seq(("a", [["A 1"], ["A 2"]], None), ("b", [["B 1"], ["B 2"]], None))


def pick(completed, req=TWO, choice=None):
    return expected_option(req, completed, COURSES, choice)["id"]


def test_rule_nothing_completed_gives_the_default_even_if_another_is_shorter():
    short = seq(("long", [["A 1"], ["A 2"]], None), ("short", [["B 1"]], None))
    assert pick([], short) == "long"


def test_rule_a_started_option_is_continued_and_a_tie_keeps_completed_credits():
    assert pick(["B 1"]) == "b"
    assert pick(["B 1", "A 1"]) == "a"  # a tie in all but the order


def test_rule_a_course_in_both_keeps_the_default():
    both = seq(("a", [["A 1"], ["A 2"]], None), ("b", [["A 1"], ["B 2"]], None))
    assert pick(["A 1"], both) == "a"


def test_rule_counts_as_fills_a_slot_but_makes_no_candidate():
    other = seq(("x", [["B 1"]], None), ("y", [["A 1"]], None))
    assert pick(["H 1"], other) == "x"
    mine = seq(("x", [["A 1"], ["A 2"]], None), ("y", [["B 1"]], None))
    assert pick(["H 1"], mine) == "x"


def test_rule_tie_is_broken_by_completed_credits():
    req = seq(("a", [["B 1"]], None), ("b", [["C 1"], ["A 2"]], None),
              ("c", [["D 1"], ["D 2"], ["D 3"]], None))
    assert pick(["C 1", "D 1", "D 2"], req) == "c"  # 5 left each; 10 completed against 3


def test_rule_choice_limits_the_options_and_wins_over_completed():
    req = seq(("a", [["A 1"], ["A 2"]], "one"), ("b", [["B 1"]], "two"), ("c", [["C 1"]], "two"),
              question="?", choices=[{"id": "one", "label": "1"}, {"id": "two", "label": "2"}])
    assert pick(["A 1", "A 2"], req, "two") == "b"
    assert pick(["C 1"], req, "two") == "c"
    assert pick(["B 1"], req, "one") == "a"


def plan_of(*quarters):
    terms = ["AU2026", "WI2027", "SP2027", "AU2027"]
    return {"quarters": [{"term": t, "courses": list(q), "slots": [],
                          "credits": sum(COURSES[c]["credits"] for c in q)}
                         for t, q in zip(terms, quarters)]}


def wrong(data, plan, completed=()):
    return problems("x", plan, completed=completed, data=data, courses=COURSES)


def test_recount_accepts_one_whole_option():
    assert wrong(degree(TWO), plan_of(["A 1"], ["A 2"])) == []
    assert wrong(degree(TWO), plan_of(["B 2"]), ["B 1"]) == []


def test_recount_rejects_mixed_options():
    assert wrong(degree(TWO), plan_of(["A 1"], ["B 2"]))
    assert wrong(degree(TWO), plan_of(["A 2"]), ["B 1"])


def test_recount_rejects_a_whole_option_the_rule_did_not_pick():
    assert wrong(degree(TWO), plan_of(["B 1", "B 2"]))


def test_recount_counts_as_fills_a_slot():
    assert wrong(degree(dict(TWO, own_courses=True)), plan_of(["A 2"]), ["H 1"]) == []


def test_recount_multi_course_slot():
    data = degree(seq(("a", [["A 1"], ["B 1", "B 2"]], None), ("b", [["C 1"]], None)))
    assert wrong(data, plan_of(["A 1"], ["B 2"])) == []
    assert wrong(data, plan_of(["A 1"]))


@pytest.mark.parametrize("labeled", [True, False])
def test_recount_a_labeled_sequence_uses_a_course_once(labeled):
    extra = {"own_courses": True} if labeled else {}
    one = seq(("a", [["A 1"]], None), ("b", [["B 1"]], None), sid="one", **extra)
    n_of = {"type": "n_of", "name": "n", "n": 1, "courses": ["A 1", "A 2"], **extra}
    assert bool(wrong(degree(one, n_of), plan_of(["A 1"]))) is labeled
    assert wrong(degree(one, n_of), plan_of(["A 1", "A 2"])) == []


def test_admission_sequence_follows_the_degrees_option():
    data = degree(TWO)
    data["degree"]["admission"] = {"default": "p", "question": "?", "paths": [{
        "id": "p", "label": "p", "requirements": [
            {"type": "sequence", "id": "s", "options": [{"id": "a", "slots": [["A 1"]]},
                                                        {"id": "b", "slots": [["B 1"]]}]}],
    }]}
    for done, want in (([], "A 1"), (["B 2"], "B 1")):
        whole = expand(data, picked(data, done, COURSES), done, COURSES)
        (path,) = whole["degree"]["admission"]["paths"]
        assert [r["courses"] for r in path["requirements"]] == [[want]]


ASKED = dict(seq(("long", [["A 1"], ["A 2"]], None), ("mid", [["A 1"]], None),
                 ("short", [["B 1"]], None)), question="?",
             choices=[{"id": "x", "label": "x"}, {"id": "y", "label": "y"}])
for _option, _choice in zip(ASKED["options"], ["x", "y", "y"]):
    _option["choice"] = _choice


@pytest.mark.parametrize("completed,choice,option_id", [
    ([], None, "long"),
    (["A 1"], None, "long"),       # in the first choice too: the others stay closed
    (["B 1"], None, "short"),      # outside the first choice: every option is allowed
    (["A 1", "B 1"], None, "short"),
    (["A 1"], "y", "mid"),         # a given choice allows only its options
    (["B 1"], "x", "long"),
])
def test_rule_2_a_question_keeps_to_the_first_choice_until_a_course_outside_it(completed, choice,
                                                                               option_id):
    assert pick(completed, ASKED, choice) == option_id
