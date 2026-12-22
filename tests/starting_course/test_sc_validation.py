"""AC-18: every validation rule of section 2 raises CatalogError."""
import pytest

from advisor.planner import CatalogError, parse_catalog
from sc_helpers import course, start_data, two_point_data


def sp(d):
    return d["degree"]["starting_points"]


def point(d):
    return sp(d)[0]


def opt(d, i):
    return point(d)["options"][i]


def rec(value, cid="P 102"):
    def change(d):
        d["courses"][cid]["recommended"] = value
    return change


def setp(key, value):
    def change(d):
        point(d)[key] = value
    return change


def seto(i, key, value):
    def change(d):
        opt(d, i)[key] = value
    return change


def rejects(change, base=start_data):
    d = base()
    parse_catalog(base())  # the unmodified fixture is valid, so the change is what fails
    change(d)
    with pytest.raises(CatalogError):
        parse_catalog(d)


RECOMMENDED = {
    "not_a_list": rec("P 101"),
    "object": rec({"P 101": 1}),
    "null": rec(None),
    "group_not_a_list": rec(["P 101"]),
    "empty_group": rec([["P 101"], []]),
    "duplicate_in_group": rec([["P 101", "P 101"]]),
    "unknown_course": rec([["P 101"], ["NOPE 1"]]),
    "non_str_course": rec([["P 101", 5]]),
    "itself": rec([["P 101"], ["P 102"]]),
}


@pytest.mark.parametrize("name", RECOMMENDED)
def test_ac18_recommended_follows_prereq_group_rules(name):
    rejects(RECOMMENDED[name])


@pytest.mark.parametrize("value", ["x", {}, {"a": 1}, 5, None], ids=repr)
def test_ac18_starting_points_not_a_list(value):
    rejects(lambda d: d["degree"].__setitem__("starting_points", value))


def test_ac18_entry_not_an_object():
    rejects(lambda d: sp(d).append("prog2"))


@pytest.mark.parametrize("key", ["id", "question", "default", "options"])
def test_ac18_entry_missing_key(key):
    rejects(lambda d: point(d).pop(key))


def test_ac18_entry_extra_key():
    rejects(setp("note", "x"))


@pytest.mark.parametrize("key", ["id", "question"])
@pytest.mark.parametrize("value", ["", 5, None], ids=repr)
def test_ac18_id_and_question_are_non_empty_str(key, value):
    rejects(setp(key, value))


def test_ac18_repeated_id():
    rejects(lambda d: sp(d)[1].__setitem__("id", "prog"), two_point_data)


@pytest.mark.parametrize("value", ["P 101", {}, None], ids=repr)
def test_ac18_options_not_a_list(value):
    rejects(setp("options", value))


@pytest.mark.parametrize("n", [0, 1])
def test_ac18_fewer_than_two_options(n):
    rejects(lambda d: point(d).__setitem__("options", point(d)["options"][:n]))


def test_ac18_option_not_an_object():
    rejects(lambda d: point(d)["options"].__setitem__(2, "P 103"))


@pytest.mark.parametrize("key", ["course", "label", "done_by"])
def test_ac18_option_missing_key(key):
    rejects(lambda d: opt(d, 1).pop(key))


def test_ac18_option_extra_key():
    rejects(seto(1, "extra", 1))


@pytest.mark.parametrize("value", ["NOPE 1", 5, None], ids=repr)
def test_ac18_option_course_not_in_catalog(value):
    rejects(seto(0, "course", value))


def test_ac18_unknown_course_as_second_option():
    def change(d):
        # Drop the third option: its course could not name an unknown previous option.
        point(d)["options"] = point(d)["options"][:2]
        opt(d, 1)["course"] = "NOPE 1"
    rejects(change)


def test_ac18_unknown_course_as_third_option():
    rejects(seto(2, "course", "NOPE 1"))


def test_ac18_course_is_an_option_twice_in_one_point():
    def change(d):
        d["courses"]["P 101"]["recommended"] = [["P 103"]]
        d["courses"]["X 200"]["prereqs"] = [["P 113"]]
        point(d)["options"].append({"course": "P 102", "label": "again", "done_by": []})
    rejects(change)


def test_ac18_course_is_an_option_in_two_points():
    def change(d):
        lang = sp(d)[1]
        d["courses"]["P 101"]["recommended"] = [["Q 101"]]
        lang["options"][1] = {"course": "P 101", "label": "shared", "done_by": []}
    rejects(change, two_point_data)


@pytest.mark.parametrize("value", ["", 5, None], ids=repr)
def test_ac18_label_non_empty_str(value):
    rejects(seto(1, "label", value))


@pytest.mark.parametrize("value", ["P 110", None, {}, [5], ["NOPE 1"], ["P 110", "P 110"]], ids=repr)
def test_ac18_done_by_is_a_list_of_distinct_catalog_courses(value):
    rejects(seto(1, "done_by", value))


@pytest.mark.parametrize("own", ["P 101", "P 102", "P 103"])
def test_ac18_done_by_includes_own_option(own):
    rejects(seto(1, "done_by", [own]))


@pytest.mark.parametrize("value", ["P 110", "NOPE 1", "", None, 5], ids=repr)
def test_ac18_default_is_not_an_option_course(value):
    rejects(setp("default", value))


def test_ac18_option_does_not_name_the_previous_one():
    rejects(lambda d: d["courses"]["P 102"].pop("recommended"))


def test_ac18_option_names_only_an_earlier_but_not_the_previous_one():
    rejects(rec([["P 101"]], "P 103"))


def test_ac18_options_in_the_wrong_order():
    def change(d):
        o = point(d)["options"]
        o[0], o[1] = o[1], o[0]
    rejects(change)


def test_ac18_cycle_through_prereqs_and_option_links():
    rejects(lambda d: d["courses"]["P 101"].__setitem__("prereqs", [["P 103"]]))


def test_ac18_cycle_through_an_intermediate_course():
    def change(d):
        d["courses"]["P 110"]["prereqs"] = [["P 102"]]
        d["courses"]["P 101"]["prereqs"] = [["P 110"]]
    rejects(change)


# ---------------------------------------------------------------- what stays valid

def test_ac18_cycle_of_recommendations_only_is_allowed():
    d = start_data()
    d["courses"]["P 101"]["recommended"] = [["P 103"]]
    d["courses"]["P 110"]["recommended"] = [["P 113"]]
    d["courses"]["P 113"]["recommended"] = [["P 110"]]
    parse_catalog(d)


def test_ac18_previous_option_may_be_named_in_prereqs():
    d = start_data()
    del d["courses"]["P 102"]["recommended"]
    d["courses"]["P 102"]["prereqs"] = [["P 110", "P 101"]]
    parse_catalog(d)


def test_ac18_done_by_may_name_another_points_option():
    d = two_point_data()
    opt(d, 1)["done_by"] = ["Q 102"]
    parse_catalog(d)


def test_ac18_two_options_is_enough():
    d = start_data()
    point(d)["options"] = point(d)["options"][:2]
    parse_catalog(d)


def test_ac18_recommended_two_groups_and_or_is_valid():
    d = start_data()
    d["courses"]["Z 1"] = course(recommended=[["P 101", "P 102"], ["P 103"]])
    parse_catalog(d)
