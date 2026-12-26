"""AC-11: every CatalogError of section 1 and every InputError of section 2."""
import copy

import pytest

from advisor.planner import parse_catalog
from sq_helpers import (adm_seq, all_of, asked, choices, courses, data, n_of, opt, planned,
                        rejects_catalog, rejects_input, run, seq)

IDS = [f"{x} {i}" for x in "ABDE" for i in range(1, 5)]


def base():
    s = asked("s", ["x", "y"], opt("a", "A 1", ["A 2", "A 3"], choice="x"),
              opt("b", "B 1", choice="y"), own=True)
    t = seq("t", opt("c", "D 1"), opt("d", "D 2", "D 3"))
    admission = {"question": "Already in?", "default": "other", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "other", "label": "Not yet", "requirements": [adm_seq("s", a=["A 1"], b=["B 1"])],
         "starts": [{"starts": "AU", "done_by": "SP"}]}]}
    return data(courses(*IDS), [s, t, n_of(1, "E 1", "E 2")], admission=admission)


def test_ac11_the_unbroken_catalog_loads_and_plans():
    content = base()
    before = copy.deepcopy(content)
    parse_catalog(content)
    assert content == before
    assert planned(run(content)) == ["A 1", "A 2", "D 1", "E 1"]


def S(d):
    return d["degree"]["requirements"][0]


def T(d):
    return d["degree"]["requirements"][1]


def O(d, i=0):
    return S(d)["options"][i]


def CH(d, i=0):
    return S(d)["choices"][i]


def ADM(d):
    return d["degree"]["admission"]["paths"][1]["requirements"][0]


def ADM_O(d):
    return ADM(d)["options"][0]


BAD = {}


def bad(fn):
    BAD[fn.__name__] = fn
    return fn


def put(target, key, value):
    def fn(d):
        target(d)[key] = copy.deepcopy(value)
    return fn


def drop(target, key):
    def fn(d):
        del target(d)[key]
    return fn


# unknown keys
for _name, _target, _key, _value in [
        ("requirement_foo", S, "foo", 1), ("requirement_courses", S, "courses", ["A 1"]),
        ("requirement_n", S, "n", 1), ("requirement_min", S, "min", 5),
        ("requirement_suggested", S, "suggested", ["A 1"]),
        ("option_foo", O, "foo", 1), ("option_courses", O, "courses", ["A 1"]),
        ("option_suggested", O, "suggested", ["A 2"]), ("option_own_courses", O, "own_courses", True),
        ("choice_foo", CH, "foo", 1), ("admission_foo", ADM, "foo", 1),
        ("admission_question", ADM, "question", "Which?"),
        ("admission_choices", ADM, "choices", choices("x", "y")),
        ("admission_own_courses_true", ADM, "own_courses", True),
        ("admission_own_courses_false", ADM, "own_courses", False),
        ("admission_option_label", ADM_O, "label", "L"),
        ("admission_option_choice", ADM_O, "choice", "x"),
        ("admission_option_foo", ADM_O, "foo", 1)]:
    BAD["unknown_key_" + _name] = put(_target, _key, _value)

# missing or empty (and the wrong type)
for _what, _target, _key, _values in [
        ("sequence_id", S, "id", ["", None, 5]), ("options", S, "options", [[], None, {}, "a"]),
        ("option_id", O, "id", ["", None, 5]), ("option_label", O, "label", ["", None, 5]),
        ("slots", O, "slots", [[], None, "A 1", {}]),
        ("choice_id", CH, "id", ["", None, 5]), ("choice_label", CH, "label", ["", None, 5]),
        ("admission_sequence_id", ADM, "id", ["", None]),
        ("admission_options", ADM, "options", [[], None]),
        ("admission_option_id", ADM_O, "id", ["", None]),
        ("admission_slots", ADM_O, "slots", [[], None])]:
    BAD[f"missing_{_what}"] = drop(_target, _key)
    for _i, _value in enumerate(_values):
        BAD[f"bad_{_what}_{_i}"] = put(_target, _key, _value)

# slots
for _name, _value in [("empty_slot", [[]]), ("second_slot_empty", [["A 1"], []]),
                      ("slot_is_a_string", ["A 1"]), ("slot_item_not_a_string", [[5]]),
                      ("slot_item_null", [[None]]), ("unknown_course", [["NO 101"]]),
                      ("unknown_alternative", [["A 1", "NO 101"]]),
                      ("course_twice_in_a_slot", [["A 2", "A 2"]]),
                      ("course_twice_in_two_slots", [["A 1"], ["A 1"]]),
                      ("course_twice_slot_and_alternative", [["A 1"], ["A 2", "A 1"]])]:
    BAD[_name] = put(O, "slots", _value)
    BAD["admission_" + _name] = put(ADM_O, "slots", _value)


@bad
def unknown_course_in_a_non_default_option(d):
    O(d, 1)["slots"] = [["NO 101"]]


@bad
def duplicate_sequence_ids(d):
    T(d)["id"] = "s"


@bad
def duplicate_option_ids(d):
    T(d)["options"][1]["id"] = "c"


@bad
def duplicate_choice_ids(d):
    S(d)["choices"].append({"id": "x", "label": "Again"})


@bad
def duplicate_admission_option_ids(d):
    ADM(d)["options"].append({"id": "a", "slots": [["A 1"]]})


@bad
def one_option(d):
    del T(d)["options"][1]


@bad
def one_choice(d):
    S(d)["choices"] = choices("x")
    O(d, 1)["choice"] = "x"


@bad
def choice_without_options(d):
    S(d)["choices"] = choices("x", "y", "z")


@bad
def admission_option_missing_for_a_degree_option(d):
    del ADM(d)["options"][1]


@bad
def admission_option_with_another_id(d):
    ADM(d)["options"][1]["id"] = "zz"


BAD["question_without_choices"] = drop(S, "choices")
BAD["choices_without_question"] = drop(S, "question")
BAD["question_on_a_sequence_without_choices"] = put(T, "question", "Which?")
BAD["choices_on_a_sequence_without_question"] = put(T, "choices", choices("x", "y"))
BAD["empty_question"] = put(S, "question", "")
BAD["question_not_a_string"] = put(S, "question", 5)
BAD["no_choices"] = put(S, "choices", [])
BAD["choices_not_a_list"] = put(S, "choices", {"x": "X"})
BAD["option_with_unknown_choice"] = put(O, "choice", "z")
BAD["option_without_choice"] = drop(O, "choice")
BAD["option_choice_null"] = put(O, "choice", None)
BAD["choice_on_an_option_of_a_sequence_without_choices"] = put(
    lambda d: T(d)["options"][0], "choice", "x")
BAD["own_courses_not_a_boolean"] = put(S, "own_courses", "yes")


@pytest.mark.parametrize("name", sorted(BAD))
def test_ac11_catalog_error(name):
    content = base()
    BAD[name](content)
    rejects_catalog(content)


# ---------------------------------------------------------------- the labeled one-course rule

def two_labeled(first, second, own1=True, own2=True):
    """Two requirements; `first` and `second` build them from an `own` flag."""
    return data(courses(*IDS), [first(own1 or None), second(own2 or None)])


def s_with(*first_slots, other=("B 1",), sid="s"):
    return lambda own: seq(sid, opt(sid + "a", *first_slots), opt(sid + "b", *other), own=own)


def a_all(*ids):
    return lambda own: all_of(*ids, **({"own_courses": own} if own else {}))


T_E1 = s_with("E 1", other=("B 2",), sid="t")


@pytest.mark.parametrize("first,second", [
    (s_with("E 1"), a_all("E 1")),
    (a_all("E 1"), s_with("E 1")),
    (s_with("A 1"), a_all("B 1")),                  # in the non-default option
    (s_with("A 1", "E 1"), a_all("D 1", "E 1")),
    (s_with("E 1"), T_E1),
    (s_with("A 1", other=("E 1",)), s_with("B 2", other=("E 1",), sid="t")),
], ids=["all_of", "all_of_first", "other_option", "second_slot", "sequence", "both_non_default"])
def test_ac11_two_labeled_requirements_naming_a_course_in_one_course_slots(first, second):
    rejects_catalog(two_labeled(first, second))


@pytest.mark.parametrize("first,second,own1,own2", [
    (s_with("E 1"), a_all("E 1"), True, False),
    (s_with("E 1"), a_all("E 1"), False, True),
    (s_with("E 1"), a_all("E 1"), False, False),
    (s_with("E 1"), T_E1, True, False),
    (s_with(["E 1", "A 1"]), a_all("E 1"), True, True),
    (s_with(["E 1", "A 1"]), T_E1, True, True),
    (s_with(["E 1", "A 1"]), s_with(["E 1", "A 2"], sid="t", other=("B 2",)), True, True),
    (s_with("E 1"), lambda own: n_of(1, "E 1", "D 1", own_courses=True), True, True),
    (s_with("E 1", other=("E 1", "B 1")), a_all("D 1"), True, True),
], ids=["all_of_unlabeled", "sequence_unlabeled", "both_unlabeled", "other_sequence_unlabeled",
        "slot_with_alternatives_and_all_of", "alternatives_and_one_course_slot",
        "alternatives_both", "n_of_is_allowed", "same_course_in_two_options_of_one_sequence"])
def test_ac11_boundaries_of_the_labeled_rule(first, second, own1, own2):
    parse_catalog(two_labeled(first, second, own1, own2))


# ---------------------------------------------------------------- InputError

def plain_and_asked():
    return data(courses(*IDS), [
        asked("s", ["x", "y"], opt("a", "A 1", choice="x"), opt("b", "B 1", choice="y")),
        seq("t", opt("c", "D 1"), opt("d", "D 2"))])


@pytest.mark.parametrize("value", [
    [], ["x"], "x", "", 0, 5, True, False, [("s", "x")],
    {"nope": "x"}, {"s": "z"}, {"s": ""}, {"s": "a"}, {"s": "Choice x"}, {"s": None}, {"s": 1},
    {"s": True}, {"s": ["x"]}, {"s": {"x": 1}}, {1: "x"}, {"t": "c"}, {"t": "x"},
    {"s": "x", "nope": "x"}, {"s": "x", "t": "c"},
], ids=repr)
def test_ac11_input_error(value):
    before = copy.deepcopy(value)
    rejects_input(plain_and_asked(), sequences=value)
    assert value == before


@pytest.mark.parametrize("content", [
    data(courses(*IDS), [all_of("A 1")]),
    data(courses(*IDS), [seq("s", opt("a", "A 1"), opt("b", "B 1"))])],
    ids=["no_sequence", "no_question"])
def test_ac11_a_choice_for_a_catalog_without_a_question(content):
    rejects_input(content, sequences={"s": "a"})
    assert planned(run(content, sequences={})) == ["A 1"]
    assert planned(run(content, sequences=None)) == ["A 1"]


def test_ac11_a_bad_choice_is_an_error_even_when_everything_is_completed():
    rejects_input(plain_and_asked(), ["A 1", "B 1", "D 1"], sequences={"s": "z"})
