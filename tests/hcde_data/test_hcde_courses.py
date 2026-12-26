"""AC-2, AC-6, AC-7, AC-8, AC-11 and the overlap rules of section 3 (specs/hcde-data.md)."""
import hashlib
import json
import re

import pytest

pytest.register_assert_rewrite("hcde_helpers")  # readable failures from the recount
from hcde_helpers import (CALCULUS, DESCRIPTIONS, HCDE_PATH, LEFT_OUT, REPORT_PATH, all_courses,
                          all_requirements, allowed_url, course_files, cs_ids, hcde, hcde_ids,
                          load, overlap_map, urls_in)
from real_catalog import REAL_PATH, before_math_sequence, closure, listed

# specs/split-course-data.md: the SHA-256 of the CS data before specs/planner-major-rules.md.
OLD_SHA256 = "28d32a78241022dcde1849a82a0c32559f0b1f304ee7e5c63689c8546b173f11"
LABELS = {"C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"}


def used_ids(major):
    """The courses a major uses: requirements, admission paths, starting points, prerequisites."""
    degree = load(REAL_PATH.parent / f"{major}.json")["degree"]
    rules = list(degree["requirements"])
    for path in degree.get("admission", {}).get("paths", []):
        rules += path.get("requirements", [])
    named = [c for r in rules for c in listed(r)]
    for point in degree.get("starting_points", []):
        for option in point["options"]:
            named += [option["course"], *option.get("done_by", [])]
    return closure(all_courses(), named)


def new_ids():
    ids = sorted(set(all_courses()) - cs_ids())
    assert ids, "no HCDE courses have been added"
    return ids


# ---------------------------------------------------------------- AC-2

def test_ac2_hcde_courses_have_been_added():
    assert len(new_ids()) >= 60  # the spec says "about 100" courses in the degree


def test_ac2_every_course_hcde_uses_has_every_field():
    courses = all_courses()
    bad = []
    for cid in sorted(hcde_ids()):
        c = courses[cid]
        problems = []
        if not (isinstance(c.get("title"), str) and c["title"].strip()):
            problems.append("title")
        if type(c.get("credits")) is not int or not 1 <= c["credits"] <= 10:
            problems.append("credits")
        groups = c.get("prereqs")
        if not (isinstance(groups, list) and all(isinstance(g, list) and g for g in groups)):
            problems.append("prereqs")
        offered = c.get("offered")
        if not (isinstance(offered, list) and offered and len(set(offered)) == len(offered)
                and set(offered) <= {"AU", "WI", "SP", "SU"}):
            problems.append("offered")
        if type(c.get("offered_verified")) is not bool:
            problems.append("offered_verified")
        labels = c.get("gen_ed")
        if not (isinstance(labels, list) and set(labels) <= LABELS
                and len(set(labels)) == len(labels)):
            problems.append("gen_ed")
        if not allowed_url(c.get("source")):
            problems.append("source")
        if problems:
            bad.append((cid, problems))
    assert not bad, bad


def test_ac2_every_course_hcde_uses_has_a_description():
    descriptions = load(DESCRIPTIONS)
    ids = sorted(hcde_ids())
    missing = [c for c in ids if c not in descriptions]
    assert not missing, missing
    short = [c for c in ids if len(descriptions[c].get("description", "").strip()) < 40]
    assert not short, short
    bad = [c for c in ids if not allowed_url(descriptions[c].get("source"))]
    assert not bad, bad


def test_ac2_aoi_label_rule_holds_on_new_courses():
    """specs/uw-cs-catalog-data.md, "Gen-ed transcription": AoI for A&H, SSc or NSc, and last."""
    courses = all_courses()
    bad = []
    for cid in new_ids():
        tags = courses[cid]["gen_ed"]
        if bool(set(tags) & {"A&H", "SSc", "NSc"}) != ("AoI" in tags) or (
                "AoI" in tags and tags[-1] != "AoI"):
            bad.append((cid, tags))
    assert not bad, bad


def test_contract_hcde_313_counts_toward_writing():
    course = all_courses()["HCDE 313"]
    assert "W" in course["gen_ed"]
    assert course["credits"] == 5  # "meets 5 of the 7 W credits"


# ---------------------------------------------------------------- AC-6

def test_ac6_no_unknown_course_ids():
    courses = all_courses()
    unknown = []
    for cid, c in courses.items():
        named = [p for key in ("prereqs", "recommended") for g in c.get(key, []) for p in g]
        named += c.get("overlaps", [])
        unknown += [(cid, n) for n in named if n not in courses]
    for rule in all_requirements(hcde()):
        named = rule["courses"] + rule.get("suggested", [])
        unknown += [(rule.get("name"), n) for n in named if n not in courses]
    assert not unknown, unknown


def test_ac6_every_course_is_in_its_departments_file():
    bad = []
    for path in course_files():
        for cid in load(path):
            assert re.fullmatch(r"[A-Z]+( [A-Z]+)* \d{3}", cid), cid
            expected = cid.rsplit(" ", 1)[0].lower().replace(" ", "_") + ".json"
            if path.name != expected:
                bad.append((cid, path.name))
    assert not bad, bad


def test_ac6_no_duplicate_keys():
    for path in [HCDE_PATH, REAL_PATH, DESCRIPTIONS, *course_files()]:
        load(path)  # raises on a duplicate key in one object
    all_courses()  # and on a course in two files


def test_ac6_hcde_requirement_lists_do_not_repeat_a_course():
    for rule in all_requirements(hcde()):
        assert len(rule["courses"]) == len(set(rule["courses"])), rule.get("name")


def test_ac6_every_url_is_uw():
    courses, descriptions = all_courses(), load(DESCRIPTIONS)
    values = [load(HCDE_PATH), {c: courses[c] for c in new_ids()},
              {c: descriptions.get(c) for c in new_ids()},
              REPORT_PATH.read_text(encoding="utf-8")]
    bad = sorted({u for u in urls_in(values) if not allowed_url(u)})
    assert not bad, bad


# ---------------------------------------------------------------- AC-7

def test_ac7_no_course_that_no_degree_needs():
    # specs/econ-physics.md adds two more majors' courses to the same folder,
    # specs/math-chem-bio.md three more.
    extra = sorted(set(all_courses()) - cs_ids() - hcde_ids() - used_ids("econ")
                   - used_ids("physics") - used_ids("math") - used_ids("chemistry")
                   - used_ids("biology"))
    assert not extra, extra


@pytest.mark.parametrize("cid", LEFT_OUT)
def test_ac7_left_out_courses_are_not_in_the_data(cid):
    hcde()  # fails until the data is there
    assert cid not in all_courses()


def test_ac7_left_out_courses_are_listed_under_not_modeled():
    text = REPORT_PATH.read_text(encoding="utf-8")
    section = text.split("\n## Not modeled", 1)[1].split("\n## ", 1)[0]
    for subject, number in (("BIOL", "161"), ("BIOL", "162"), ("STAT", "290"), ("ESS", "211"),
                            ("OCEAN", "250")):
        assert subject in section and number in section, f"{subject} {number}"


# ---------------------------------------------------------------- AC-8

def test_ac8_old_courses_and_cs_json_are_unchanged_except_for_overlaps():
    courses, degree = all_courses(), load(REAL_PATH)
    old = {}
    for cid in sorted(cs_ids()):
        old[cid] = {k: v for k, v in courses[cid].items() if k not in ("overlaps", "counts_as", "min_credits")}
    assert len(old) == 103
    # specs/major-choice.md section 1 adds these to `degree`.
    for key in ("id", "short", "title", "audience", "adviser", "advising", "examples"):
        degree["degree"].pop(key)
    degree["gen_ed"].pop("foreign_language")  # specs/econ-physics.md section 5
    # specs/math-chem-bio.md: CS's mathematics requirement is now a sequence
    degree["degree"]["requirements"] = before_math_sequence(degree["degree"]["requirements"])
    data ={"source": degree["source"], "degree": degree["degree"], "courses": old,
            "gen_ed": degree["gen_ed"]}
    assert list(degree) == ["source", "degree", "gen_ed"]
    text = json.dumps(data, ensure_ascii=False)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == OLD_SHA256


# ---------------------------------------------------------------- AC-11

def test_ac11_unverified_courses_have_the_default_quarters():
    courses = all_courses()
    new_ids()
    bad = {c: v["offered"] for c, v in courses.items()
           if v.get("offered_verified") is False and v["offered"] != ["AU", "WI", "SP"]}
    assert not bad, bad


# ---------------------------------------------------------------- section 3: overlaps, majors_only

def test_contract_overlaps_are_on_both_courses():
    courses = all_courses()
    new_ids()
    bad = []
    for cid, c in courses.items():
        listed = c.get("overlaps", [])
        assert len(listed) == len(set(listed)), cid
        assert cid not in listed, cid
        bad += [(cid, o) for o in listed if cid not in courses[o].get("overlaps", [])]
    assert not bad, bad


@pytest.mark.parametrize("regular, honors", CALCULUS)
def test_contract_honors_calculus_overlaps(regular, honors):
    overlaps = overlap_map(all_courses())
    assert honors in overlaps.get(regular, set())
    assert regular in overlaps.get(honors, set())


def test_contract_names_of_one_statistics_course_overlap():
    courses = all_courses()
    overlaps = overlap_map(courses)
    names = ["STAT 221", "CSSS 221", "SOC 221"]
    for cid in names:
        assert cid in courses, f"{cid} has no entry of its own"
        assert set(names) - {cid} <= overlaps.get(cid, set()), (cid, overlaps.get(cid))


def test_contract_only_302_and_303_are_majors_only():
    got = {c: v["majors_only"] for c, v in all_courses().items() if "majors_only" in v}
    # specs/econ-physics.md section 3 adds ECON 382.
    assert got == {"ECON 382": ["econ"], "HCDE 302": ["hcde"], "HCDE 303": ["hcde"]}
