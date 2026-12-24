"""AC-12: every bad value of the new fields is a CatalogError that names what is wrong."""
import copy

import pytest

from advisor.planner import CatalogError, parse_catalog
from mr_helpers import admission, all_of, c, data, gen_ed, n_of, und_path


def base():
    courses = {"PRE 101": c(gen_ed=["C"]), "ELE 200": c(), "ELE 201": c(),
               "MAJ 301": c(majors_only=["hcde"]), "OUT 900": c(majors_only=["cs"])}
    reqs = [all_of("MAJ 301", name="Core"),
            n_of(1, "ELE 200", "ELE 201", name="Electives", suggested=["ELE 201"])]
    und = und_path(all_of("PRE 101"), gen_ed=["C"])
    return data(courses, reqs, id="hcde", admission=admission(und),
                gen_ed=gen_ed([("C", 5), ("DIV", 0),
                               {"code": "AS", "name": "A or S", "credits": 5, "accepts": ["C"]}],
                              can_count_twice=["DIV"]))


def test_ac12_the_unbroken_catalog_loads():
    parse_catalog(base())


def put(*path):
    """put("courses", "ELE 200", "overlaps")(value) is a mutation of the catalog dict."""
    def make(value):
        def mutate(d):
            for key in path[:-1]:
                d = d[key]
            d[path[-1]] = copy.deepcopy(value)
        return mutate
    return make


def drop(*path):
    def mutate(d):
        for key in path[:-1]:
            d = d[key]
        del d[path[-1]]
    return mutate


OVERLAPS = put("courses", "ELE 200", "overlaps")
ONLY = put("courses", "ELE 200", "majors_only")
SUGG = put("degree", "requirements", 1, "suggested")
ADM = put("degree", "admission")
UND = ("degree", "admission", "paths", 1)

CASES = []


def bad(label, mutate, *names):
    CASES.append(pytest.param(mutate, names, id=label))


for label, value in [("str", "ELE 201"), ("null", None), ("int_item", [5]), ("unknown", ["NO 101"]),
                     ("repeated", ["ELE 201", "ELE 201"]), ("self", ["ELE 200"]),
                     ("dict", {"ELE 201": 1})]:
    bad("overlaps_" + label, OVERLAPS(value), "ELE 200", "overlaps")

for label, value in [("str", "hcde"), ("int_item", [5]), ("repeated", ["hcde", "hcde"]),
                     ("empty_id", [""])]:
    bad("majors_only_" + label, ONLY(value), "ELE 200", "majors_only")

for label, value in [("int", 5), ("empty", ""), ("list", ["hcde"])]:
    bad("degree_id_" + label, put("degree", "id")(value), "id")

for label, value in [("str", "ELE 201"), ("int_item", [5]), ("unknown", ["NO 101"]),
                     ("outside", ["PRE 101"]), ("repeated", ["ELE 201", "ELE 201"])]:
    bad("suggested_" + label, SUGG(value), "suggested", "Electives")

bad("path_suggested_outside",
    put(*UND, "requirements")([n_of(1, "PRE 101", suggested=["ELE 200"])]), "suggested")

for label, value in [("str", "x"), ("list", []), ("number", 5)]:
    bad("admission_" + label, ADM(value), "admission")

bad("question_int", put("degree", "admission", "question")(5), "question")
bad("question_empty", put("degree", "admission", "question")(""), "question")
bad("question_missing", drop("degree", "admission", "question"), "question")
bad("default_unknown", put("degree", "admission", "default")("nope"), "default")
bad("default_missing", drop("degree", "admission", "default"), "default")
bad("paths_not_a_list", put("degree", "admission", "paths")({}), "path")
bad("one_path", put("degree", "admission", "paths")(
    [{"id": "und", "label": "x"}]), "path")
bad("path_not_an_object", put("degree", "admission", "paths", 0)("in"), "path")
bad("path_id_repeated", put("degree", "admission", "paths", 0, "id")("oth"), "oth", "id")
bad("path_id_int", put("degree", "admission", "paths", 0, "id")(5), "id")
bad("path_label_missing", drop("degree", "admission", "paths", 0, "label"), "label")
bad("path_label_int", put("degree", "admission", "paths", 0, "label")(5), "label")
bad("requirements_not_a_list", put(*UND, "requirements")("PRE 101"), "requirements", "und")
bad("requirements_unknown_course", put(*UND, "requirements")([all_of("NO 101")]), "NO 101",
    "requirement", "und")
bad("requirements_bad_type", put(*UND, "requirements")([{"type": "x", "courses": ["PRE 101"]}]),
    "requirement", "type", "und")
# Literal reading: a path with `starts` must also have `requirements` (only gen_ed is optional).
bad("requirements_missing", drop(*UND, "requirements"), "requirements", "und")
bad("starts_missing", drop(*UND, "starts"), "starts", "und")
bad("starts_empty", put(*UND, "starts")([]), "starts", "und")
bad("starts_not_a_list", put(*UND, "starts")("AU"), "starts", "und")
bad("starts_item_not_object", put(*UND, "starts")(["AU"]), "starts", "und")
bad("starts_unknown_term", put(*UND, "starts")([{"starts": "FA", "done_by": "SP"}]),
    "starts", "und")
bad("done_by_unknown_term", put(*UND, "starts")([{"starts": "AU", "done_by": "AU2027"}]),
    "done_by", "starts", "und")
bad("done_by_missing", put(*UND, "starts")([{"starts": "AU"}]), "done_by", "starts", "und")
bad("path_gen_ed_str", put(*UND, "gen_ed")("C"), "gen_ed", "und")
bad("path_gen_ed_unknown", put(*UND, "gen_ed")(["ZZ"]), "gen_ed", "ZZ")

for label, value in [("str", "DIV"), ("null", None), ("unknown", ["ZZ"]),
                     ("repeated", ["DIV", "DIV"]), ("int_item", [5])]:
    bad("twice_" + label, put("gen_ed", "can_count_twice")(value), "can_count_twice")

for label, value in [("str", "C"), ("unknown", ["ZZ"]), ("repeated", ["C", "C"]),
                     ("int_item", [5])]:
    bad("accepts_" + label, put("gen_ed", "categories", 2, "accepts")(value), "accepts", "AS")

for label, value in [("negative", -1), ("float", 0.0), ("bool", False), ("str", "0")]:
    bad("category_credits_" + label, put("gen_ed", "categories", 1, "credits")(value),
        "credits", "DIV")

# A course limited to other majors, named by a requirement.
bad("required_limited_all_of", put("degree", "requirements", 0, "courses")(["OUT 900"]),
    "OUT 900")
bad("required_limited_n_of",
    put("degree", "requirements", 1)(n_of(1, "ELE 200", "OUT 900")), "OUT 900")
bad("required_limited_in_path", put(*UND, "requirements")([all_of("OUT 900")]), "OUT 900")
bad("required_limited_no_degree_id", drop("degree", "id"), "MAJ 301")


@pytest.mark.parametrize("mutate,names", CASES)
def test_ac12_bad_value_is_a_catalog_error(mutate, names):
    d = base()
    mutate(d)
    snapshot = copy.deepcopy(d)
    with pytest.raises(CatalogError) as e:
        parse_catalog(d)
    message = str(e.value).lower()
    assert any(n.lower() in message for n in names), (names, str(e.value))
    assert d == snapshot


@pytest.mark.parametrize("mutate", [
    OVERLAPS([]), put("courses", "ELE 201", "overlaps")(["ELE 200"]),
    ONLY(["hcde", "cs"]), put(*UND, "requirements")([]), drop(*UND, "gen_ed"),
    SUGG([]), put("gen_ed", "can_count_twice")([]),
], ids=["no_overlaps", "one_sided", "own_major", "no_requirements", "no_path_gen_ed",
        "no_suggested", "empty_twice"])
def test_ac12_valid_neighbours_load(mutate):
    d = base()
    mutate(d)
    parse_catalog(d)


def test_ac12_both_courses_may_list_each_other():
    d = base()
    d["courses"]["ELE 200"]["overlaps"] = ["ELE 201"]
    d["courses"]["ELE 201"]["overlaps"] = ["ELE 200"]
    parse_catalog(d)
