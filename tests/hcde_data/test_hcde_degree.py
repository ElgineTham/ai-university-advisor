"""AC-1: hcde.json loads and has the values of section 4 of specs/hcde-data.md."""
import datetime

import pytest

from advisor.planner import load_catalog
pytest.register_assert_rewrite("hcde_helpers")  # readable failures from the recount
from hcde_helpers import (CALCULUS, CORE, CORE_CHOICE, GEN_ED, HCDE_PATH, PATHS, PROGRAMMING,
                          all_courses, allowed_url, hcde, overlap_map, paths_by_id)


def requirements():
    return hcde()["degree"]["requirements"]


def only(predicate, what):
    found = [r for r in requirements() if predicate(r)]
    assert len(found) == 1, (what, [r.get("name") for r in found])
    return found[0]


def credit_rule(minimum):
    return only(lambda r: r["type"] == "credits" and r["min"] == minimum, f"{minimum} credits")


def mathematics():
    return only(lambda r: r["type"] == "credits" and r["min"] == 5 and "MATH 124" in r["courses"],
                "Mathematics")


def statistics():
    return only(lambda r: r["type"] == "credits" and r["min"] == 5 and "STAT 220" in r["courses"],
                "Statistics")


def math_and_statistics():
    return only(lambda r: r["type"] == "credits" and r["min"] == 15
                and {"MATH 124", "STAT 220"} <= set(r["courses"]), "Math and statistics together")


def sciences():
    return only(lambda r: r["type"] == "credits" and r["min"] == 15
                and not {"MATH 124", "STAT 220"} & set(r["courses"]), "Sciences")


def test_ac1_load_catalog():
    assert HCDE_PATH.is_file()
    load_catalog(HCDE_PATH)
    load_catalog(str(HCDE_PATH))


def test_ac1_degree_id_name_and_source():
    data = hcde()
    assert data["degree"]["id"] == "hcde"
    name = data["degree"]["name"]
    assert "Human Centered Design" in name or "HCDE" in name, name
    assert data["source"]["urls"] and all(allowed_url(u) for u in data["source"]["urls"])
    assert datetime.date.fromisoformat(data["source"]["fetched"]) <= datetime.date.today()


def test_ac1_there_are_exactly_the_twelve_rules_of_the_table():
    got = sorted((r["type"], r.get("min", r.get("n", 0))) for r in requirements())
    assert got == sorted([
        ("credits", 5),    # Mathematics
        ("credits", 5),    # Statistics
        ("credits", 15),   # Math and statistics together
        ("credits", 15),   # Sciences
        ("credits", 50),   # Math, statistics and sciences together
        ("n_of", 1),       # Programming
        ("credits", 12),   # Engineering fundamentals
        ("all_of", 0),     # Core
        ("n_of", 1),       # Core choice
        ("credits", 20),   # Engineering electives: 15, and 5 for the core choice
        ("credits", 28),   # All electives: 23, and 5 for the core choice
        ("credits", 2),    # Experiential learning
    ])


def test_ac1_every_rule_has_its_own_readable_name():
    names = [r.get("name") for r in requirements()]
    assert all(isinstance(n, str) and len(n.strip()) >= 4 for n in names), names
    assert len(set(names)) == len(names), names


def test_ac1_math_statistics_and_science_rules_nest():
    math, stat, both, science, total = (set(rule["courses"]) for rule in (
        mathematics(), statistics(), math_and_statistics(), sciences(), credit_rule(50)))
    assert math | stat <= both
    assert both | science <= total
    assert not math & stat
    assert not science & both


def test_ac1_programming():
    rule = only(lambda r: r["type"] == "n_of" and "CSE 121" in r["courses"], "Programming")
    assert rule["n"] == 1
    assert sorted(rule["courses"]) == PROGRAMMING


def test_ac1_core_and_core_choice():
    core = only(lambda r: r["type"] == "all_of", "Core")
    assert sorted(core["courses"]) == CORE
    choice = only(lambda r: r["type"] == "n_of" and "HCDE 315" in r["courses"], "Core choice")
    assert choice["n"] == 1
    assert sorted(choice["courses"]) == CORE_CHOICE


def test_ac1_elective_rules_include_the_core_choice():
    engineering, every = credit_rule(20), credit_rule(28)
    assert set(CORE_CHOICE) <= set(engineering["courses"])
    assert set(engineering["courses"]) <= set(every["courses"])
    assert not set(CORE) & set(every["courses"])


def test_ac1_experiential_learning():
    assert "HCDE 496" in credit_rule(2)["courses"]
    assert all_courses()["HCDE 496"]["credits"] == 2


def test_ac1_first_statistics_course_is_stat_220():
    stats = statistics()["courses"]
    for rule in (statistics(), math_and_statistics(), credit_rule(50)):
        suggested = rule.get("suggested", [])
        assert [c for c in suggested if c in stats][:1] == ["STAT 220"], (rule["name"], suggested)


def test_ac1_fifty_credit_rule_suggests_calculus_3_and_the_science_series():
    wanted = {"MATH 126", "CHEM 142", "CHEM 152", "CHEM 162", "PHYS 121", "PHYS 122", "PHYS 123"}
    missing = wanted - set(credit_rule(50).get("suggested", []))
    assert not missing, sorted(missing)


def test_ac1_every_suggested_list_can_meet_its_whole_requirement():
    courses = all_courses()
    overlaps = overlap_map(courses)
    checked = 0
    for rule in requirements():
        if "suggested" not in rule:
            continue
        checked += 1
        suggested = rule["suggested"]
        assert len(suggested) == len(set(suggested)), rule["name"]
        assert set(suggested) <= set(rule["courses"]), rule["name"]
        counted = []
        for cid in suggested:
            if not overlaps.get(cid, set()) & set(counted):
                counted.append(cid)
        if rule["type"] == "credits":
            got = sum(courses[c]["credits"] for c in counted)
            assert got >= rule["min"], (rule["name"], got, rule["min"])
        else:
            assert len(counted) >= rule["n"], rule["name"]
    assert checked >= 2  # at least Statistics and the 50 credits, which the spec names


def test_ac1_admission_question_paths_and_default():
    admission = hcde()["degree"]["admission"]
    assert admission["question"] == "Are you already admitted to HCDE?"
    assert admission["default"] == "other"
    assert [(p["id"], p["label"]) for p in admission["paths"]] == [
        ("admitted", "Yes"),
        ("engineering", "Not yet, I'm Engineering Undeclared"),
        ("other", "Not yet, I'm in another major or undecided"),
    ]
    assert tuple(p["id"] for p in admission["paths"]) == PATHS


def test_ac1_admitted_path_has_nothing_to_finish():
    assert set(paths_by_id(hcde())["admitted"]) == {"id", "label"}


@pytest.mark.parametrize("path_id, done_by", [("engineering", "SP"), ("other", "WI")])
def test_ac1_applying_paths(path_id, done_by):
    path = paths_by_id(hcde())[path_id]
    assert path["starts"] == [{"starts": "AU", "done_by": done_by}]
    assert path["gen_ed"] == ["C"]  # English composition
    assert path["requirements"], "the path has no courses"


@pytest.mark.parametrize("path_id", ["engineering", "other"])
def test_ac1_honors_calculus_is_a_choice_with_the_regular_course_first(path_id):
    seen = 0
    for rule in paths_by_id(hcde())[path_id]["requirements"]:
        listed = rule["courses"]
        for regular, honors in CALCULUS:
            if regular not in listed and honors not in listed:
                continue
            seen += 1
            assert regular in listed and honors in listed, (path_id, listed)
            assert listed.index(regular) < listed.index(honors), (path_id, listed)
            assert rule["type"] in ("n_of", "credits"), (path_id, rule)
    assert seen, f"{path_id} asks for no calculus"


def test_ac1_gen_ed_settings():
    gen_ed = hcde()["gen_ed"]
    assert gen_ed["total_credits"] == 180
    assert gen_ed["slot_credits"] == 5
    assert sorted(gen_ed["can_count_twice"]) == ["DIV", "W"]


def test_ac1_gen_ed_rows():
    rows = hcde()["gen_ed"]["categories"]
    assert sorted(r["code"] for r in rows) == sorted(GEN_ED)
    assert {r["code"]: r["credits"] for r in rows} == GEN_ED
    assert {r["code"]: sorted(r["accepts"]) for r in rows if "accepts" in r} == {
        "AoI": ["A&H", "SSc"]}
    assert all(r.get("name") for r in rows)
