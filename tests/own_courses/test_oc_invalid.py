"""specs/own-courses.md: AC-14 to AC-16 and the Interface Contract's data rules."""
import copy
import inspect
import json

import pytest

from advisor.planner import CatalogError, load_catalog, make_plan, parse_catalog
from oc_helpers import P, all_of, courses, credits_of, data, n_of, run

NAME = "Zebra breadth"
MAKERS = {
    "all_of": lambda **kw: all_of(P(1, 2), **kw),
    "n_of": lambda **kw: n_of(1, P(1, 2), **kw),
    "credits": lambda **kw: credits_of(3, P(1, 2), **kw),
}


def with_value(kind, value):
    req = MAKERS[kind](name=NAME)
    req["own_courses"] = value
    return data(courses(4), [n_of(1, P(3), name="Other"), req])


@pytest.mark.parametrize("kind", MAKERS)
@pytest.mark.parametrize("value", ["yes", 1, None, 0, "true", "false", 1.0, [], {}])
def test_ac14_not_a_boolean_is_a_catalog_error_naming_the_requirement(kind, value):
    content = with_value(kind, value)
    before = copy.deepcopy(content)
    with pytest.raises(CatalogError) as error:
        parse_catalog(content)
    assert NAME in str(error.value)
    assert content == before


@pytest.mark.parametrize("kind", MAKERS)
@pytest.mark.parametrize("value", [True, False])
def test_contract_booleans_are_accepted_and_input_is_not_changed(kind, value, tmp_path):
    content = with_value(kind, value)
    before = copy.deepcopy(content)
    parse_catalog(content)
    assert content == before
    path = tmp_path / "major.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    load_catalog(path)


def admission_major(kind, **kw):
    admission = {"question": "In?", "default": "new", "paths": [
        {"id": "in", "label": "Yes"},
        {"id": "new", "label": "No", "requirements": [MAKERS[kind](name=NAME, **kw)],
         "starts": [{"starts": "AU", "done_by": "SP"}]}]}
    return data(courses(4), [all_of(P(3))], id="made", admission=admission)


@pytest.mark.parametrize("kind", MAKERS)
def test_ac15_control_the_admission_major_is_valid_without_the_field(kind):
    parse_catalog(admission_major(kind))


@pytest.mark.parametrize("kind", MAKERS)
@pytest.mark.parametrize("value", [True, False, None, "yes", 1])
def test_ac15_field_in_an_admission_requirement_is_a_catalog_error(kind, value):
    content = admission_major(kind)
    content["degree"]["admission"]["paths"][1]["requirements"][0]["own_courses"] = value
    with pytest.raises(CatalogError):
        parse_catalog(content)


def two_all_of(a_own, b_own, second=P(1, 3)):
    return data(courses(4), [all_of(P(1, 2), a_own), all_of(second, b_own)])


def test_ac16_two_labeled_all_of_with_the_same_course():
    with pytest.raises(CatalogError):
        parse_catalog(two_all_of(True, True))


def test_ac16_also_when_other_requirements_stand_between_them():
    content = data(courses(4), [all_of(P(1), True), n_of(1, P(2), True), all_of(P(3, 1), True)])
    with pytest.raises(CatalogError):
        parse_catalog(content)


@pytest.mark.parametrize("a_own,b_own", [(True, None), (None, True), (True, False), (None, None)])
def test_ac16_fine_if_one_of_them_is_unlabeled(a_own, b_own):
    assert sum(len(q.courses) for q in run(two_all_of(a_own, b_own)).quarters) == 3


def test_ac16_labeled_all_of_without_a_common_course_is_fine():
    assert sum(len(q.courses) for q in run(two_all_of(True, True, P(3, 4))).quarters) == 4


def test_contract_make_plan_signature_and_output_keys_are_unchanged():
    assert list(inspect.signature(make_plan).parameters) == [
        "catalog", "start", "graduate_by", "completed", "max_credits", "include_summer",
        "completed_credits", "starting_points", "admission", "sequences"]
    content = data(courses(4), [n_of(1, P(1, 2), True), n_of(1, P(1, 3), True)])
    out = run(content).to_dict()
    assert set(out) == {"degree_name", "quarters", "ignored_completed", "total_credits"}
    assert all(set(q) == {"term", "courses", "slots", "credits"} for q in out["quarters"])


def test_contract_planning_does_not_change_its_inputs():
    content = data(courses(4), [n_of(1, P(1, 2), True), n_of(1, P(1, 3), True)])
    catalog = parse_catalog(content)
    done = ["p 2", "P 1", "ENGL 131"]
    first = make_plan(catalog, "AU2026", "AU2027", completed=done)
    assert done == ["p 2", "P 1", "ENGL 131"]
    assert first == make_plan(catalog, "AU2026", "AU2027", completed=done)
