"""AC-1 to AC-4 of specs/econ-physics.md: degree files, courses, reports, and what must not change.
Expected values are the tables of section 3; nothing is taken from what the code returns."""
import datetime
import json
import re
from urllib.parse import urlparse

import pytest

from advisor.planner import load_catalog

from ep_helpers import (ADMISSION_PATHS, DEFAULT_PATH, DEGREES, NEW, all_courses, degree_file,
                        department, git_files, git_show, level, span, used_ids)
from hcde_helpers import DESCRIPTIONS, allowed_url, load, urls_in
from real_catalog import COURSES_DIR, REAL_PATH, before_math_sequence

ALL_QUARTERS = {"AU", "WI", "SP", "SU"}
LABELS = {"C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"}


def requirements(major):
    return degree_file(major)["degree"]["requirements"]


def rule(major, kind, amount, courses):
    """The one requirement with this type, number and exactly these courses."""
    key = {"n_of": "n", "credits": "min"}.get(kind)
    found = [r for r in requirements(major)
             if r["type"] == kind and set(r["courses"]) == set(courses)
             and (key is None or r[key] == amount)]
    if len(found) != 1:
        near = max(requirements(major), key=lambda r: len(set(r["courses"]) & set(courses)))
        pytest.fail(f"{major}: {len(found)} rules are {kind} {amount} of {sorted(courses)}. "
                    f"The closest is {near.get('name')!r}: {near['type']} "
                    f"{near.get('n', near.get('min'))}; only in the data: "
                    f"{sorted(set(near['courses']) - set(courses))}; only in the spec: "
                    f"{sorted(set(courses) - set(near['courses']))}", pytrace=False)
    return found[0]


# ---------------------------------------------------------------- the tables of section 3

ECON_CORE = span("ECON", 200, 201, 300, 301)
ECONOMETRICS = span("ECON", 382, 424, 482, 483, 484)


def econ_400():
    return [c for c in all_courses() if department(c) == "ECON" and 400 <= level(c) < 500
            and level(c) not in (496, 497, 498, 499)]


def econ_all():
    return [c for c in all_courses() if department(c) == "ECON"
            and level(c) not in (396, 399, 496, 497, 498, 499)]


def econ_rules():
    return [
        ("n_of", 1, span("MATH", 124, 134)),
        ("n_of", 1, ["STAT 311", "STAT 390", "Q SCI 381"]),
        ("all_of", 0, ECON_CORE),
        ("n_of", 1, ECONOMETRICS),
        ("n_of", 5, econ_400()),
        ("credits", 50, econ_all()),
    ]


MORE_PHYSICS = [*span("PHYS", 323, 325, 328, 329), *span("ASTR", 321, 322, 323)]
MORE_MATH = [*span("MATH", 207, 208, 209, 224, 334, 335, 336),
             *span("AMATH", 351, 352, 353, 401)]
LABS = [*span("PHYS", 331, 335, 417, 431, 432, 433, 434), *span("ASTR", 480, 481)]
CAPSTONE = [*span("PHYS", 401, 402, 403, 485, 486, 487, 494, 495, 496, 498, 499), *span("ASTR", 481, 499)]
PHYS_CORE = span("PHYS", 224, 225, 226, 227, 228, 294, 321, 322, 324, 334)
INTRO = [span("PHYS", 121, 141), span("PHYS", 122, 142), span("PHYS", 123, 143)]
CALCULUS = [span("MATH", 124, 134), span("MATH", 125, 135), span("MATH", 126, 136)]
PHYSICS_FIXED = ([("n_of", 1, pair) for pair in INTRO + CALCULUS]
                 + [("all_of", 0, PHYS_CORE), ("n_of", 3, MORE_PHYSICS), ("n_of", 2, MORE_MATH),
                    ("n_of", 2, LABS), ("credits", 3, CAPSTONE)])


def electives():
    found = [r for r in requirements("physics") if r["type"] == "credits" and r["min"] == 6]
    assert len(found) == 1, "Physics needs one rule of 6 elective credits"
    return found[0]


# ---------------------------------------------------------------- AC-1

FIELDS = {
    "econ": {"id": "econ", "short": "Economics", "title": "Economics",
             "audience": "Economics B.A.", "adviser": "an Economics academic adviser"},
    "physics": {"id": "physics", "short": "Physics", "title": "Physics",
                "audience": "Physics B.S.", "adviser": "a Physics academic adviser"},
}


@pytest.mark.parametrize("major", NEW)
def test_ac1_degree_file_loads(major):
    assert (DEGREES / f"{major}.json").is_file()
    load_catalog(DEGREES / f"{major}.json")


@pytest.mark.parametrize("major", NEW)
def test_ac1_fields(major):
    data = degree_file(major)
    degree = data["degree"]
    for key, value in FIELDS[major].items():
        assert degree.get(key) == value, key
    assert degree["draft"] is True
    assert degree["advising"]["label"] == f"Contact {FIELDS[major]['short']} advising"
    url = degree["advising"]["url"]
    if major == "physics":
        assert url == "https://phys.washington.edu/advising-student-services"
    else:
        assert url.startswith("https://") and urlparse(url).hostname.endswith(
            "econ.washington.edu"), url
    examples = degree["examples"]
    assert len(examples) == 3 and len(set(examples)) == 3
    assert all(isinstance(e, str) and len(e) > 15 for e in examples), examples
    assert not any(re.search(r"\bCS\b|HCDE|CSE \d", e) for e in examples), examples
    assert data["source"]["urls"] and all(allowed_url(u) for u in data["source"]["urls"])
    assert datetime.date.fromisoformat(data["source"]["fetched"]) <= datetime.date.today()


def test_ac1_economics_has_exactly_the_six_rules():
    assert len(requirements("econ")) == 6


@pytest.mark.parametrize("index", range(6), ids=[
    "calculus", "statistics", "core", "econometrics", "five_400_level", "fifty_credits"])
def test_ac1_economics_rule(index):
    rule("econ", *econ_rules()[index])


def test_ac1_economics_has_no_labels():
    assert not [r for r in requirements("econ") if r.get("own_courses")]


def test_ac1_physics_has_exactly_the_twelve_rules_and_all_are_labeled():
    assert len(requirements("physics")) == 12
    unlabeled = [r.get("name") for r in requirements("physics") if r.get("own_courses") is not True]
    assert not unlabeled, unlabeled


@pytest.mark.parametrize("kind,amount,courses", PHYSICS_FIXED,
                         ids=[f"{k}{n}-{c[0]}" for k, n, c in PHYSICS_FIXED])
def test_ac1_physics_rule(kind, amount, courses):
    rule("physics", kind, amount, courses)


def test_ac1_physics_electives():
    """The department's list itself isn't in the spec. PHYS 324 may be on it: AC-7 is about what
    counts, and is checked on the plans (test_ep_plans.py)."""
    listed = set(electives()["courses"])
    assert {"PHYS 329", "PHYS 419", "PHYS 423"} <= listed
    # AC-30: a lab that the department also lists as an elective
    assert "PHYS 417" in listed


def test_ac1_admission_admitted_majors_and_requirement_names():
    for major in NEW:
        names = [r.get("name") for r in requirements(major)]
        assert all(isinstance(n, str) and n.strip() for n in names), names
        assert len(set(names)) == len(names), names


def suggested_of(major, kind, amount, courses):
    return rule(major, kind, amount, courses).get("suggested")


def test_ac1_economics_suggested():
    calc, stat, _, metrics = econ_rules()[:4]
    assert suggested_of("econ", *calc) == ["MATH 124"]
    assert suggested_of("econ", *stat) == ["STAT 311"]
    assert suggested_of("econ", *metrics) == ["ECON 382"]


def test_ac1_economics_suggested_400_level_courses():
    """"400-level courses that are on the 2026-2027 offerings page and need only ECON 300 or 301,
    those planned for the most quarters first, then by number." AMBIGUITY: "planned for the most
    quarters" is read as the number of quarters in `offered`; whether a course is on the offerings
    page can't be told from the data beyond `offered_verified`."""
    suggested = suggested_of("econ", *econ_rules()[4])
    assert suggested and len(suggested) >= 5, suggested
    assert "ECON 409" not in suggested, "it has no prerequisite, so it isn't one of them"
    courses = all_courses()
    for cid in suggested:
        assert cid in econ_400(), cid
        assert courses[cid]["offered_verified"] is True, cid
        groups = courses[cid]["prereqs"]
        assert all({"ECON 300", "ECON 301"} & set(g) for g in groups), (cid, groups)
    assert suggested == sorted(suggested,
                               key=lambda c: (-len(courses[c]["offered"]), level(c))), suggested


PHYSICS_SUGGESTED = [
    *[(("n_of", 1, pair), [pair[0]]) for pair in INTRO + CALCULUS],
    (("n_of", 3, MORE_PHYSICS), span("PHYS", 323, 325, 328)),
    (("n_of", 2, MORE_MATH), span("MATH", 207, 208)),
    (("n_of", 2, LABS), span("PHYS", 331, 335)),
    (("credits", 3, CAPSTONE), span("PHYS", 494, 495, 496)),
]


@pytest.mark.parametrize("which,want", PHYSICS_SUGGESTED, ids=[w[0] for _, w in PHYSICS_SUGGESTED])
def test_ac1_physics_suggested(which, want):
    assert suggested_of("physics", *which) == want


def test_ac1_physics_suggested_electives():
    assert electives().get("suggested") == span("PHYS", 329, 419, 423)


@pytest.mark.parametrize("major", NEW)
def test_ac1_starting_point(major):
    (point,) = degree_file(major)["degree"]["starting_points"]
    assert point["id"] == "math"
    assert point["question"] == "Where are you starting in math?"
    assert point["default"] == "MATH 124"
    assert point["placement"] is True
    first, second = point["options"]
    assert (first["course"], first["label"]) == ("MATH 120", "Precalculus")
    assert first.get("done_by", []) == []
    assert (second["course"], second["label"], second["done_by"]) == (
        "MATH 124", "Calculus", ["MATH 134"])


def paths(major):
    return {p["id"]: p for p in degree_file(major)["degree"]["admission"]["paths"]}


@pytest.mark.parametrize("major", NEW)
def test_ac1_admission_question_paths_and_default(major):
    admission = degree_file(major)["degree"]["admission"]
    assert admission["question"] == f"Are you already admitted to the {FIELDS[major]['short']} major?"
    assert admission["default"] == DEFAULT_PATH[major]
    assert [p["id"] for p in admission["paths"]] == ADMISSION_PATHS[major]
    assert set(paths(major)["admitted"]) == {"id", "label"}


@pytest.mark.parametrize("major,path,label", [
    ("econ", "admitted", "Yes"), ("econ", "other", "Not yet"),
    ("physics", "admitted", "Yes"),
    ("physics", "standard", "Not yet, applying after the first-year series"),
    ("physics", "early", "Not yet, applying early (grades of about 3.2 or higher)"),
])
def test_ac1_admission_label(major, path, label):
    assert paths(major)[path]["label"] == label


def pairs_of(starts):
    return sorted((s["starts"], s["done_by"]) for s in starts)


@pytest.mark.parametrize("major,path,starts", [
    ("econ", "other", [("WI", "SU"), ("SP", "AU"), ("AU", "WI")]),
    ("physics", "standard", [("WI", "SU"), ("AU", "WI")]),
    ("physics", "early", [("WI", "SU"), ("AU", "WI")]),
])
def test_ac1_admission_starts(major, path, starts):
    assert pairs_of(paths(major)[path]["starts"]) == sorted(starts)


def path_met(major, path, have):
    courses = all_courses()
    out = True
    for req in paths(major)[path].get("requirements", []):
        got = [c for c in req["courses"] if c in have]
        if req["type"] == "all_of":
            out = out and len(got) == len(req["courses"])
        elif req["type"] == "n_of":
            out = out and len(got) >= req["n"]
        else:
            out = out and sum(courses[c]["credits"] for c in got) >= req["min"]
    return out


def test_ac1_economics_admission_courses_and_credits():
    path = paths("econ")["other"]
    assert path["min_credits"] == 45
    for calculus in span("MATH", 124, 134):
        for statistics in ("STAT 311", "STAT 390", "Q SCI 381"):
            have = {"ECON 200", "ECON 201", calculus, statistics}
            assert path_met("econ", "other", have), have
            for cid in have:
                assert not path_met("econ", "other", have - {cid}), ("not asked for", cid)


@pytest.mark.parametrize("path,regular", [
    ("standard", [*span("PHYS", 121, 122, 123), *span("MATH", 124, 125, 126)]),
    ("early", [*span("PHYS", 121, 122), *span("MATH", 124, 125)]),
])
def test_ac1_physics_admission_courses_or_honors(path, regular):
    honors = [c.replace("PHYS 12", "PHYS 14").replace("MATH 12", "MATH 13") for c in regular]
    assert path_met("physics", path, set(regular))
    assert path_met("physics", path, set(honors))
    for i, cid in enumerate(regular):
        assert path_met("physics", path, set(regular) - {cid} | {honors[i]}), honors[i]
        assert not path_met("physics", path, set(regular) - {cid}), ("not asked for", cid)
    assert "min_credits" not in paths("physics")[path]


@pytest.mark.parametrize("major", NEW)
def test_ac1_gen_ed_is_cs_plus_the_two_new_fields(major):
    cs = json.loads(REAL_PATH.read_text(encoding="utf-8"))["gen_ed"]
    got = dict(degree_file(major)["gen_ed"])
    assert got.pop("foreign_language", None) == 15
    cs.pop("foreign_language", None)
    limit = got.pop("department_limit", None)
    assert limit is not None, "no department_limit: the major's courses would fill Social Sciences"
    assert limit["department"] == {"econ": "ECON", "physics": "PHYS"}[major]
    assert limit["credits"] == 15
    assert sorted(limit["categories"]) == sorted(["A&H", "SSc", "NSc", "AoI"])
    assert set(limit) == {"department", "credits", "categories"}
    assert got == cs


def test_ac1_cs_gets_the_language_and_hcde_does_not():
    assert degree_file("cs")["gen_ed"]["foreign_language"] == 15
    assert "foreign_language" not in degree_file("hcde")["gen_ed"]
    assert "department_limit" not in degree_file("cs")["gen_ed"]
    assert "department_limit" not in degree_file("hcde")["gen_ed"]


# ---------------------------------------------------------------- AC-2 and section 4

@pytest.mark.parametrize("major", NEW)
def test_ac2_every_course_has_every_field(major):
    courses = all_courses()
    bad = []
    for cid in sorted(used_ids(major)):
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
                and set(offered) <= ALL_QUARTERS):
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


@pytest.mark.parametrize("major", NEW)
def test_ac2_every_course_has_a_description(major):
    descriptions = load(DESCRIPTIONS)
    ids = sorted(used_ids(major))
    missing = [c for c in ids if c not in descriptions]
    assert not missing, ("no description", missing)
    short = {c: len(descriptions[c].get("description", "").strip()) for c in ids
             if len(descriptions[c].get("description", "").strip()) < 40
             and c != "ECON 493"}  # the catalog's own text has 38 characters
    assert not short, ("descriptions shorter than 40 characters (length)", short)
    bad = [c for c in ids if not allowed_url(descriptions[c].get("source"))]
    assert not bad, ("source", bad)


def test_ac2_no_unknown_ids_no_duplicate_keys_and_right_files():
    for major in NEW:
        degree_file(major)
    courses = all_courses()  # raises on a duplicate key or a course in two files
    load(DESCRIPTIONS)
    unknown = []
    for cid, c in courses.items():
        named = [p for key in ("prereqs", "recommended") for g in c.get(key, []) for p in g]
        named += c.get("overlaps", [])
        unknown += [(cid, n) for n in named if n not in courses]
    for major in NEW:
        data = degree_file(major)["degree"]
        rules = data["requirements"] + [r for p in data["admission"]["paths"]
                                        for r in p.get("requirements", [])]
        for r in rules:
            unknown += [(r.get("name"), n) for n in r["courses"] + r.get("suggested", [])
                        if n not in courses]
            assert len(r["courses"]) == len(set(r["courses"])), r.get("name")
    assert not unknown, unknown
    for path in COURSES_DIR.glob("*.json"):
        for cid in load(path):
            assert path.name == department(cid).lower().replace(" ", "_") + ".json", (cid, path.name)


@pytest.mark.parametrize("major", NEW)
def test_ac2_every_url_is_uw(major):
    bad = sorted({u for u in urls_in(degree_file(major)) if not allowed_url(u)})
    assert not bad, bad


def test_ac2_named_courses_are_there_with_the_given_credits():
    courses = all_courses()
    used_ids("physics")
    missing = [c for c in [*CAPSTONE, *LABS, *MORE_PHYSICS, *MORE_MATH, "MATH 120"]
               if c not in courses]
    assert not missing, missing
    assert courses["PHYS 499"]["credits"] == 3
    assert courses["ASTR 481"]["credits"] == 5
    assert courses["ASTR 499"]["credits"] == 3


def test_ac2_economics_courses():
    courses = all_courses()
    missing = [c for c in [*ECON_CORE, *ECONOMETRICS] if c not in courses]
    assert not missing, missing
    assert not [c for c in ("ECON 396", "ECON 496", "ECON 497", "ECON 498",
                        "ECON 499") if c in courses]
    for cid in ECON_CORE:
        assert set(courses[cid]["offered"]) == ALL_QUARTERS, cid
    assert courses["ECON 382"].get("majors_only") == ["econ"]


def test_ac2_new_unverified_courses_have_the_default_quarters():
    courses = all_courses()
    new = set().union(*(used_ids(m) for m in NEW))
    bad = {c: courses[c]["offered"] for c in new
           if courses[c]["offered_verified"] is False and courses[c]["offered"] != ["AU", "WI", "SP"]}
    assert not bad, bad


def test_ac2_overlaps_of_new_courses_are_on_both_courses():
    courses = all_courses()
    new = set().union(*(used_ids(m) for m in NEW))
    bad = [(a, b) for a, c in courses.items() for b in c.get("overlaps", [])
           if (a in new or b in new) and a not in courses[b].get("overlaps", [])]
    assert not bad, bad


# ---------------------------------------------------------------- AC-3 and section 7

STATUSES = {"OK", "FIXED", "UNVERIFIABLE"}


def report(major):
    path = DEGREES / f"{major}.verification.md"
    assert path.is_file(), f"the {major} verification report does not exist"
    return path.read_text(encoding="utf-8")


def section(major, heading):
    out, inside = [], False
    assert heading in [ln.strip() for ln in report(major).splitlines()], f"no {heading}"
    for line in report(major).splitlines():
        if line.strip() == heading:
            inside = True
        elif inside and line.startswith("## "):
            break
        elif inside:
            out.append(line)
    return out


def rows(major):
    found, header = [], False
    for line in section(major, "## Courses"):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not header:
            assert cells == ["Course", "Status", "Notes", "Source"], cells
            header = True
        elif not all(re.fullmatch(r":?-+:?", c) for c in cells):
            assert len(cells) == 4, line
            found.append(cells)
    assert found, "the Courses table is empty"
    return found


@pytest.mark.parametrize("major", NEW)
def test_ac3_exactly_one_row_for_every_used_course(major):
    listed = [r[0] for r in rows(major)]
    wanted = used_ids(major)
    assert not sorted({c for c in listed if listed.count(c) > 1}), "duplicate rows"
    assert not sorted(wanted - set(listed)), ("missing rows", sorted(wanted - set(listed)))


@pytest.mark.parametrize("major", NEW)
def test_ac3_nothing_unchecked_and_every_row_is_final(major):
    bad = {r[0]: r[1] for r in rows(major) if r[1] not in STATUSES}
    assert not bad, bad
    left = [ln for ln in report(major).splitlines()
            if "UNCHECKED" in ln and ln.lstrip().startswith(("|", "- "))]
    assert not left, left
    assert not [r[0] for r in rows(major) if r[1] != "OK" and not r[2]]
    assert not {r[0]: r[3] for r in rows(major) if not allowed_url(r[3])}


@pytest.mark.parametrize("major", NEW)
@pytest.mark.parametrize("heading", ["## Courses", "## Requirements", "## Not modeled",
                                     "## Suggested", "## Found in existing data",
                                     "## Corrections"])
def test_ac3_report_has_the_section(major, heading):
    assert any(ln.strip() for ln in section(major, heading)), f"{heading} is empty"


@pytest.mark.parametrize("major", NEW)
def test_ac3_requirement_lines_and_corrections(major):
    lines = [ln for ln in section(major, "## Requirements") if ln.startswith("- ")]
    data = degree_file(major)
    assert len(lines) >= len(data["degree"]["requirements"])
    for code in [c["code"] for c in data["gen_ed"]["categories"]]:
        assert [ln for ln in lines if ln.startswith(f"- Gen-ed {code} (")], code
    text = "\n".join(section(major, "## Corrections")).strip()
    assert text.startswith(("None", "- None")) or "http" in text, text[:200]


# ---------------------------------------------------------------- AC-4

def old_courses():
    out = {}
    for name in git_files("data/courses"):
        out.update(json.loads(git_show(name)))
    assert len(out) > 150
    return out


def test_ac4_old_courses_change_only_by_added_overlaps():
    now, bad = all_courses(), []
    for cid, before in old_courses().items():
        if cid not in now:
            bad.append((cid, "removed"))
            continue
        a, b = dict(before), dict(now[cid])
        old_overlaps, new_overlaps = a.pop("overlaps", []), b.pop("overlaps", [])
        for key in ("counts_as", "min_credits"):  # section 5b
            a.pop(key, None)
            b.pop(key, None)
        if a != b:
            bad.append((cid, sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))))
        if not set(old_overlaps) <= set(new_overlaps):
            bad.append((cid, "overlaps removed"))
    assert not bad, bad


def test_ac4_old_descriptions_are_unchanged():
    before = json.loads(git_show("data/knowledge/course_descriptions.json"))
    now = load(DESCRIPTIONS)
    changed = [c for c, v in before.items() if now.get(c) != v]
    assert not changed, changed


def test_ac4_cs_json_changes_only_by_foreign_language():
    before = json.loads(git_show("data/degrees/cs.json"))
    now = degree_file("cs")
    assert now["gen_ed"].get("foreign_language") == 15
    changed = dict(before, gen_ed=dict(before["gen_ed"], foreign_language=15))
    # specs/math-chem-bio.md: CS's mathematics requirement is now a sequence
    now = dict(now, degree=dict(now["degree"], requirements=before_math_sequence(
        now["degree"]["requirements"])))
    differ = [k for k in set(changed) | set(now) if changed.get(k) != now.get(k)]
    assert not differ, differ


def test_ac4_hcde_json_does_not_change_at_all():
    assert git_show("data/degrees/hcde.json") == (DEGREES / "hcde.json").read_text(encoding="utf-8")
