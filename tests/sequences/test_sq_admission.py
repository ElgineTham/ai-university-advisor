"""Section 1, "In an admission path": AC-8. Admission to the made-up major opens in AU, WI or SP
when the path's courses are finished by the SP, AU or WI before."""
import pytest

from sq_helpers import (adm_seq, all_of, asked, c, courses, data, opt, planned, run, seq, terms,
                        tkey)

STARTS = [{"starts": "AU", "done_by": "SP"}, {"starts": "WI", "done_by": "AU"},
          {"starts": "SP", "done_by": "WI"}]


def admission(*requirements):
    return {"question": "Already in?", "default": "other", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "other", "label": "Not yet", "requirements": list(requirements),
         "starts": STARTS}]}


def catalog_courses():
    cs = courses("A 1", "A 2", "B 1", "B 2", "B 3", "D 1", "E 1", "E 2")
    cs["A 2"]["prereqs"] = [["A 1"]]
    cs["B 2"]["prereqs"] = [["B 1"]]
    cs["B 3"]["prereqs"] = [["B 2"]]
    cs["Z 1"] = c(majors_only=["made"])
    return cs


def major(choice=False):
    a = opt("a", "A 1", "A 2", **({"choice": "x"} if choice else {}))
    b = opt("b", "B 1", "B 2", "B 3", **({"choice": "y"} if choice else {}))
    s = asked("s", ["x", "y"], a, b) if choice else seq("s", a, b)
    # b is listed first in the path on purpose: the option is found by id, not by position
    path_seq = adm_seq("s", b=["B 1", "B 2", "B 3"], a=["A 1"])
    return data(catalog_courses(), [s, all_of("Z 1")], admission=admission(path_seq))


def go(content, done=(), **kw):
    kw.setdefault("max_credits", 5)
    return run(content, done, **kw)


def after_opening(plan, opens):
    assert plan.admission["opens"] == opens
    assert tkey(terms(plan)["Z 1"]) >= tkey(opens)


def test_ac8_default_option_and_its_opening_quarter():
    plan = go(major())
    assert plan.admission == {"path": "other", "assumed": True, "opens": "WI2027"}
    assert planned(plan) == ["A 1", "A 2", "Z 1"]
    assert terms(plan)["A 1"] == "AU2026"
    after_opening(plan, "WI2027")


def test_ac8_a_started_option_is_followed_in_the_admission_path():
    """B 1 done: A has 10 left, B has 10 left and more completed. B's path: B 2, B 3."""
    plan = go(major(), ["B 1"])
    assert planned(plan) == ["B 2", "B 3", "Z 1"]
    assert [terms(plan)[x] for x in ("B 2", "B 3")] == ["AU2026", "WI2027"]
    after_opening(plan, "SP2027")


def test_ac8_a_chosen_option_is_followed_in_the_admission_path():
    plan = go(major(choice=True), sequences={"s": "y"})
    assert planned(plan) == ["B 1", "B 2", "B 3", "Z 1"]
    after_opening(plan, "AU2027")


def test_ac8_a_choice_over_completed_courses_is_followed_too():
    """B's courses being done doesn't open the major when A was chosen: A's path needs A 1."""
    plan = go(major(choice=True), ["B 1", "B 2", "B 3"], sequences={"s": "x"})
    assert planned(plan) == ["A 1", "A 2", "Z 1"]
    after_opening(plan, "WI2027")


def test_ac8_path_courses_of_the_picked_option_done():
    """Finished before the start: the major opens in the first quarter after the plan's start."""
    plan = go(major(), ["A 1", "A 2"])
    assert planned(plan) == ["Z 1"] and terms(plan)["Z 1"] == "WI2027"
    after_opening(plan, "WI2027")


def test_ac8_the_admitted_path_has_no_sequence():
    plan = go(major(), admission="in")
    assert planned(plan) == ["A 1", "A 2", "Z 1"]
    assert plan.admission["path"] == "in"


@pytest.mark.parametrize("done,expected", [
    ([], ["E 1", "Z 1"]), (["E 2"], ["Z 1"]), (["E 1"], ["Z 1"])])
def test_ac8_a_slot_with_several_courses_in_an_admission_path(done, expected):
    content = data(catalog_courses(),
                   [seq("s", opt("a", ["E 1", "E 2"]), opt("b", "B 1")), all_of("Z 1")],
                   admission=admission(adm_seq("s", a=[["E 1", "E 2"]], b=["B 1"])))
    assert planned(go(content, done)) == expected


@pytest.mark.parametrize("done,expected", [([], ["A 1", "Z 1"]), (["B 1"], ["B 2", "Z 1"])])
def test_ac8_a_sequence_that_only_the_path_has_is_picked_by_the_same_rule(done, expected):
    """AMBIGUOUS: the spec only says what happens "if the degree has a sequence with that id".
    Literal reading of "picking the option happens before planning": the same rule."""
    content = data(catalog_courses(), [all_of("Z 1")],
                   admission=admission(adm_seq("t", a=["A 1"], b=["B 1", "B 2"])))
    assert planned(go(content, done)) == expected


def test_ac8_two_sequences_in_a_path():
    content = data(catalog_courses(), [
        seq("s", opt("a", "A 1", "A 2"), opt("b", "B 1", "B 2", "B 3")),
        seq("t", opt("c", "D 1"), opt("d", "E 1", "E 2")), all_of("Z 1")],
        admission=admission(adm_seq("s", a=["A 1"], b=["B 1"]),
                            adm_seq("t", c=["D 1"], d=["E 1"])))
    plan = go(content, ["E 2"])
    assert planned(plan) == ["A 1", "A 2", "E 1", "Z 1"]
    after_opening(plan, "SP2027")  # A 1 and E 1, one a quarter
