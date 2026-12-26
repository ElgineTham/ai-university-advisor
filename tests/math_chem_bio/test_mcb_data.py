"""AC-16 of specs/math-chem-bio.md (AC-1 to AC-4 of specs/econ-physics.md for the three new
majors): degree files, courses, reports, descriptions, source pages and what must not change.
Expected values are the tables of section 4; nothing is taken from what the code returns."""
import datetime
import json
import re
from functools import lru_cache
from urllib.parse import urlparse

import pytest

from advisor.knowledge.chunks import load_source
from advisor.planner import load_catalog

from hcde_helpers import DESCRIPTIONS, allowed_url, load, urls_in
from mc_helpers import SOURCES
from mcb_helpers import (ADMISSION_PATHS, DEFAULT_PATH, NEW, SHORT, all_courses, degree_file,
                         department, git_files, git_show, level, listed, span, used_ids)
from real_catalog import COURSES_DIR, REAL_PATH

DEGREES = REAL_PATH.parent
ALL_QUARTERS = {"AU", "WI", "SP", "SU"}
LABELS = {"C", "RSN", "W", "A&H", "SSc", "NSc", "AoI", "DIV"}


def requirements(major):
    return degree_file(major)["degree"]["requirements"]


def plain(major):
    return [r for r in requirements(major) if r["type"] != "sequence"]


def rule(major, kind, amount, courses):
    """The one requirement with this type, number and exactly these courses."""
    key = {"n_of": "n", "credits": "min"}.get(kind)
    found = [r for r in plain(major)
             if r["type"] == kind and set(r["courses"]) == set(courses)
             and (key is None or r[key] == amount)]
    if len(found) != 1:
        near = max(plain(major), key=lambda r: len(set(r["courses"]) & set(courses)))
        pytest.fail(f"{major}: {len(found)} rules are {kind} {amount} of {sorted(courses)}. "
                    f"The closest is {near.get('name')!r}: {near['type']} "
                    f"{near.get('n', near.get('min'))}; only in the data: "
                    f"{sorted(set(near['courses']) - set(courses))}; only in the spec: "
                    f"{sorted(set(courses) - set(near['courses']))}", pytrace=False)
    return found[0]


def one(slots):
    """Slots given as ids or lists."""
    return [[s] if isinstance(s, str) else list(s) for s in slots]


def math_slots(*numbers):
    return one(span("MATH", *numbers))


def chem(*slots):
    return one([f"CHEM {s}" if isinstance(s, int) else [f"CHEM {n}" for n in s] for s in slots])


def phys(*slots):
    return one([f"PHYS {s}" if isinstance(s, int) else [f"PHYS {n}" for n in s] for s in slots])


ORGANIC = [[237, 257], [238, 258], [239, 259]]

# {major: {sequence id: (name, labeled, [(option id, choice, slots)])}}
SEQUENCES = {
    "math": {
        "calculus": ("Calculus", False, [
            ("regular", None, math_slots(124, 125, 126, 207, 208)),
            ("honors", None, math_slots(134, 135, 136))]),
    },
    "chemistry": {
        "math": ("Math", True, [
            ("regular", None, one([*span("MATH", 124, 125, 126),
                                   ["MATH 208", "MATH 207", "AMATH 351", "AMATH 352"]])),
            ("honors", None, math_slots(134, 135, 136))]),
        "physics": ("Physics", True, [
            ("calculus", None, phys(121, 122, 123)),
            ("algebra", None, phys(114, 115, 116, [117, 118, 119])),
            ("honors", None, phys(141, 142, 143))]),
        "general": ("General chemistry", True, [
            ("regular", None, chem(142, 152, 162)),
            ("accelerated", None, chem(143, 153)),
            ("honors", None, chem(145, 155, 165))]),
    },
    "biology": {
        "chemistry": ("Chemistry", False, [
            ("full-regular", "full", chem(142, 152, 162, *ORGANIC)),
            ("full-accelerated", "full", chem(143, 153, *ORGANIC)),
            ("full-honors", "full", chem(145, 155, 165, *ORGANIC)),
            ("middle-regular", "middle", chem(142, 152, 223, 224)),
            ("middle-accelerated", "middle", chem(143, 153, 223, 224)),
            ("middle-honors", "middle", chem(145, 155, 223, 224)),
            ("short", "short", chem(120, 220, 221))]),
        "physics": ("Physics", False, [
            ("algebra", None, phys(114, 115)),
            ("calculus", None, phys(121, 122)),
            ("honors", None, phys(141, 142))]),
    },
}
CHOICE_LABELS = [
    ("full", "Full organic series: 6 courses, keeps most options open"),
    ("middle", "Shorter organic series: CHEM 223 and 224"),
    ("short", "Short series: CHEM 120, 220 and 221"),
]


def seqs(major):
    return {r["id"]: r for r in requirements(major) if r["type"] == "sequence"}


# ---------------------------------------------------------------- the degree files

FIELDS = {
    "biology": {"id": "biology", "short": "Biology", "title": "Biology",
                "audience": "Biology B.S.", "adviser": "a Biology academic adviser"},
    "chemistry": {"id": "chemistry", "short": "Chemistry", "title": "Chemistry",
                  "audience": "Chemistry B.S.", "adviser": "a Chemistry academic adviser"},
    "math": {"id": "math", "short": "Mathematics", "title": "Mathematics",
             "audience": "Mathematics B.A.", "adviser": "a Mathematics academic adviser"},
}
ADVISING_HOST = {"biology": "biology.washington.edu", "chemistry": "chem.washington.edu",
                 "math": "math.washington.edu"}


@pytest.mark.parametrize("major", NEW)
def test_ac16_degree_file_loads(major):
    assert (DEGREES / f"{major}.json").is_file()
    load_catalog(DEGREES / f"{major}.json")


@pytest.mark.parametrize("major", NEW)
def test_ac16_fields(major):
    data = degree_file(major)
    degree = data["degree"]
    for key, value in FIELDS[major].items():
        assert degree.get(key) == value, key
    assert degree["draft"] is True
    assert degree["advising"]["label"] == f"Contact {SHORT[major]} advising"
    url = degree["advising"]["url"]
    assert url.startswith("https://") and urlparse(url).hostname.endswith(ADVISING_HOST[major]), url
    examples = degree["examples"]
    assert len(examples) == 3 and len(set(examples)) == 3
    assert all(isinstance(e, str) and len(e) > 15 for e in examples), examples
    assert not any(re.search(r"\bCS\b|HCDE|CSE \d|Economics|Physics B", e) for e in examples), examples
    assert data["source"]["urls"] and all(allowed_url(u) for u in data["source"]["urls"])
    assert datetime.date.fromisoformat(data["source"]["fetched"]) <= datetime.date.today()


@pytest.mark.parametrize("major,page", [("math", "Mathematics-206"), ("chemistry", "Chemistry-117"),
                                        ("biology", "Biology-112")])
def test_ac16_the_general_catalog_page_is_a_source(major, page):
    data = degree_file(major)
    report = (DEGREES / f"{major}.verification.md").read_text(encoding="utf-8")
    assert page in report or any(page in u for u in data["source"]["urls"]), page


@pytest.mark.parametrize("major,count", [("math", 4), ("chemistry", 9), ("biology", 12)])
def test_ac16_number_of_requirements(major, count):
    names = [r.get("name") for r in requirements(major)]
    assert len(names) == count, names
    assert all(isinstance(n, str) and n.strip() for n in names), names
    assert len(set(names)) == len(names), names


@pytest.mark.parametrize("major", NEW)
def test_ac16_exactly_these_sequences(major):
    assert set(seqs(major)) == set(SEQUENCES[major]) | ({"organic"} if major == "chemistry" else set())


SEQ_CASES = [(m, s) for m in NEW for s in SEQUENCES[m]]


@pytest.mark.parametrize("major,sid", SEQ_CASES, ids=[f"{m}-{s}" for m, s in SEQ_CASES])
def test_ac16_sequence_options_and_slots(major, sid):
    name, labeled, options = SEQUENCES[major][sid]
    req = seqs(major)[sid]
    assert req["name"] == name
    assert bool(req.get("own_courses")) is labeled
    assert [o["id"] for o in req["options"]] == [o[0] for o in options], "option order matters"
    for opt, (oid, choice, slots) in zip(req["options"], options):
        assert opt["slots"] == slots, (oid, opt["slots"], slots)
        assert opt.get("choice") == choice, oid
        assert isinstance(opt["label"], str) and opt["label"].strip(), oid


def test_ac16_chemistry_organic_sequence():
    """Settled during the work: the honors option is CHEM 257, 258, 259, 261."""
    req = seqs("chemistry")["organic"]
    assert req["name"] == "Organic chemistry" and req["own_courses"] is True
    assert [o["id"] for o in req["options"]] == ["regular", "honors"]
    regular, honors = req["options"]
    assert regular["slots"] == chem(237, 238, 239, 241)
    assert honors["slots"] == chem(257, 258, 259, 261)


@pytest.mark.parametrize("major", NEW)
def test_ac16_only_biology_has_a_question(major):
    for sid, req in seqs(major).items():
        asks = major == "biology" and sid == "chemistry"
        assert ("question" in req) is asks, (major, sid)
        assert ("choices" in req) is asks, (major, sid)


def test_ac16_biology_chemistry_question_and_choices():
    """AMBIGUITY: section 4 gives the choice labels but not the question; section 1's example has
    "Which chemistry sequence do you want?". Only that it is a question about chemistry is
    asserted."""
    req = seqs("biology")["chemistry"]
    assert req["question"].endswith("?") and "chemistry" in req["question"].lower()
    assert [(c["id"], c["label"]) for c in req["choices"]] == CHOICE_LABELS


def mathematics_400():
    return [c for c in all_courses() if department(c) == "MATH" and 400 <= level(c) < 500
            and level(c) not in (420, 480, 497, 498, 499)]


def mathematics_electives():
    return [c for c in all_courses() if department(c) == "MATH" and 300 <= level(c) < 500
            and level(c) not in (300, 380, 382, 397, 398, 399, 480, 497, 498, 499)]


MATH_SUGGESTED_400 = span("MATH", 407, 411, 412)
MATH_SUGGESTED = [*MATH_SUGGESTED_400, *span("MATH", 318, 327, 394, 395)]


def test_ac16_math_core():
    core = rule("math", "all_of", 0, span("MATH", 200, 224, 300))
    assert not core.get("own_courses")


def test_ac16_math_400_level_electives():
    req = rule("math", "n_of", 3, mathematics_400())
    assert sorted(req["suggested"]) == MATH_SUGGESTED_400
    assert set(MATH_SUGGESTED_400) <= set(req["courses"])
    assert "MATH 420" not in req["courses"]


def test_ac16_math_seven_electives():
    req = rule("math", "n_of", 7, mathematics_electives())
    assert sorted(req["suggested"]) == sorted(MATH_SUGGESTED)
    assert "MATH 420" in req["courses"], "MATH 420 counts for the seven"
    assert set(mathematics_400()) <= set(req["courses"]), "the three are part of the seven"


def test_ac16_math_has_the_named_courses_and_leaves_variable_ones_out():
    courses = all_courses()
    used = used_ids("math")
    missing = [c for c in [*MATH_SUGGESTED, "MATH 420"] if c not in courses]
    assert not missing, missing
    assert not [c for c in ("MATH 380", "MATH 480") if c in used]
    assert not [r for r in requirements("math") if r.get("own_courses")], "math has no labels"


def chem_science_electives():
    # CHEM 462 is in the data as a "More labs" course, but its catalog credits vary (2 or 3), and
    # section 4 wants "fixed credits" here
    return [c for c in all_courses()
            if department(c) in ("CHEM", "BIOC") and 400 <= level(c) < 500
            and c not in ("CHEM 498", "CHEM 462")
            ] + ["MATH 207", "AMATH 351", "STAT 311"]


def test_ac16_chemistry_all_requirements_are_labeled():
    unlabeled = [r["name"] for r in requirements("chemistry") if r.get("own_courses") is not True]
    assert not unlabeled, unlabeled


def test_ac16_chemistry_inorganic_physical_and_labs():
    inorganic = rule("chemistry", "n_of", 1, ["CHEM 312", "CHEM 416"])
    assert inorganic["suggested"] == ["CHEM 312"]
    rule("chemistry", "all_of", 0, span("CHEM", 455, 456, 457))
    labs = rule("chemistry", "n_of", 2, span("CHEM", 317, 321, 461))
    assert labs["suggested"] == ["CHEM 321", "CHEM 317"]


def test_ac16_chemistry_more_labs():
    (req,) = [r for r in plain("chemistry") if r["type"] == "credits" and r["min"] == 5]
    assert req["suggested"] == ["CHEM 242", "CHEM 426"]
    assert {"CHEM 242", "CHEM 426"} <= set(req["courses"])
    assert all(department(c) in ("CHEM", "BIOC") for c in req["courses"]), req["courses"]


def test_settled_math_382_counts_for_nothing():
    """"MATH 382 counts for nothing in Mathematics ... It isn't in the electives.\""""
    for r in requirements("math"):
        assert "MATH 382" not in listed(r), r["name"]


def test_settled_chem_262_is_an_additional_lab():
    """AMBIGUITY: "CHEM 262 counts as an additional lab" is read as: on the "More labs" list."""
    (req,) = [r for r in plain("chemistry") if r["type"] == "credits" and r["min"] == 5]
    assert "CHEM 262" in req["courses"]
    assert not [c for c in (335, 336, 337, 346, 347) if f"CHEM {c}" in all_courses()]


def test_settled_biology_courses_missing_from_the_catalog_are_left_out():
    degree_file("biology")
    there = [c for c in span("BIOL", 305, 415, 419, 455, 472) if c in all_courses()]
    assert not there, there


def test_settled_chemistry_report_says_the_one_of_rule_is_not_modeled():
    text = "\n".join(section("chemistry", "## Not modeled"))
    for number in ("207", "351", "311"):
        assert number in text, number


def test_ac16_chemistry_science_electives():
    rule("chemistry", "credits", 11, chem_science_electives())


def test_ac16_chemistry_named_courses_exist():
    missing = [c for c in [*span("CHEM", 312, 317, 321, 416, 461, 242, 426, 455, 456, 457),
                           "MATH 207", "AMATH 351", "STAT 311"] if c not in all_courses()]
    assert not missing, missing


STATISTICS = ["Q SCI 381", "BIOST 310", "STAT 220", "STAT 311", "BIOL 359"]
CALCULUS = ["MATH 124", "MATH 134", "Q SCI 291"]
GENETICS = ["GENOME 361", "GENOME 371", "BIOL 340", "FISH 340"]
FOUNDATIONS = span("BIOL", 350, 354, 355, 356)


def bio_areas():
    found = [r for r in plain("biology") if r["type"] == "credits" and r["min"] == 6]
    assert len(found) == 3, [r["name"] for r in found]
    return found


def bio_electives():
    (found,) = [r for r in plain("biology") if r["type"] == "credits" and r["min"] == 18]
    return found


def bio_labs():
    lists = [set(CALCULUS), set(STATISTICS), set(GENETICS), set(FOUNDATIONS),
             {"BIOL 180", "BIOL 200", "BIOL 220"}]
    found = [r for r in plain("biology")
             if r["type"] == "n_of" and r["n"] == 2 and set(r["courses"]) not in lists]
    assert len(found) == 1, "one rule of two lab courses"
    return found[0]


def test_ac16_biology_fixed_rules():
    rule("biology", "all_of", 0, span("BIOL", 180, 200, 220))
    stats = rule("biology", "n_of", 1, STATISTICS)
    assert stats["suggested"] == ["Q SCI 381"]
    calculus = rule("biology", "n_of", 1, CALCULUS)
    assert calculus["suggested"] == ["MATH 124"]
    genetics = rule("biology", "n_of", 1, GENETICS)
    # "suggested GENOME 361 if its prerequisites fit, else the first that does"
    assert genetics["suggested"] and genetics["suggested"][0] in GENETICS, genetics["suggested"]


def test_ac16_biology_labels():
    foundations = rule("biology", "n_of", 1, FOUNDATIONS)
    assert foundations["own_courses"] is True
    assert all(r.get("own_courses") is True for r in [*bio_areas(), bio_electives()])
    labeled = [r["name"] for r in requirements("biology") if r.get("own_courses")]
    assert len(labeled) == 5, labeled
    assert not bio_labs().get("own_courses"), "a lab also counts above"


def test_ac16_biology_electives_hold_the_three_lists():
    electives = set(bio_electives()["courses"])
    missing = {r["name"]: sorted(set(r["courses"]) - electives) for r in bio_areas()
               if set(r["courses"]) - electives}
    assert not missing, ("on a list but not among the electives", missing)


def test_ac16_biology_labs_are_upper_level_courses_of_the_lists():
    labs = bio_labs()["courses"]
    assert labs and all(300 <= level(c) < 500 for c in labs), labs
    above = set(bio_electives()["courses"]) | set(FOUNDATIONS) | set(GENETICS)
    above |= {c for r in bio_areas() for c in r["courses"]}
    assert set(labs) <= above, sorted(set(labs) - above)


def suggestions(major):
    return {c for r in plain(major) for c in r.get("suggested", [])}


def test_ac16_biology_suggested_electives_have_two_labs_and_no_overlap():
    """"Two of them are labs" is about all of Biology's suggestions together (section 5)."""
    suggested = suggestions("biology")
    courses = all_courses()
    assert len(suggested & set(bio_labs()["courses"])) >= 2, sorted(suggested)
    # "None overlap" doesn't apply to alternatives within one requirement that needs one course.
    alternatives = [set(r.get("suggested", [])) for r in plain("biology")
                    if r["type"] == "n_of" and r["n"] == 1]
    clashes = sorted((a, b) for a in suggested for b in courses[a].get("overlaps", [])
                     if b in suggested and not any({a, b} <= group for group in alternatives))
    assert not clashes, clashes
    electives = bio_electives()["suggested"]
    assert sum(courses[c]["credits"] for c in electives) >= 18


def test_settled_biol_359_is_not_a_suggested_elective():
    assert "BIOL 359" not in bio_electives()["suggested"]


def test_settled_chemistry_suggests_only_math_207_of_the_outside_courses():
    outside = {"MATH 207", "AMATH 351", "STAT 311"}
    assert suggestions("chemistry") & outside == {"MATH 207"}


# ---------------------------------------------------------------- starting questions

MATH_POINT = ("math", "Where are you starting in math?", "MATH 124",
              [("MATH 120", "Precalculus", []), ("MATH 124", "Calculus", ["MATH 134"])])
CHEM_POINT = ("chemistry", "Where are you starting in chemistry?", "CHEM 142",
              [("CHEM 110", "Preparation for general chemistry", []),
               ("CHEM 142", "General chemistry", ["CHEM 143", "CHEM 145"])])


@pytest.mark.parametrize("major", NEW)
def test_ac16_starting_questions(major):
    points = {p["id"]: p for p in degree_file(major)["degree"]["starting_points"]}
    want = [MATH_POINT] + ([] if major == "math" else [CHEM_POINT])
    assert sorted(points) == sorted(w[0] for w in want)
    for pid, question, default, options in want:
        point = points[pid]
        assert (point["question"], point["default"], point.get("placement")) == (
            question, default, True)
        got = [(o["course"], o["label"], sorted(o.get("done_by", []))) for o in point["options"]]
        assert got == [(c, label, sorted(d)) for c, label, d in options]


# ---------------------------------------------------------------- admission

def paths(major):
    return {p["id"]: p for p in degree_file(major)["degree"]["admission"]["paths"]}


@pytest.mark.parametrize("major", NEW)
def test_ac16_admission_question_paths_and_default(major):
    admission = degree_file(major)["degree"]["admission"]
    assert admission["question"] == f"Are you already admitted to the {SHORT[major]} major?"
    assert admission["default"] == DEFAULT_PATH[major]
    assert [p["id"] for p in admission["paths"]] == ADMISSION_PATHS[major]
    assert set(paths(major)["admitted"]) == {"id", "label"}


@pytest.mark.parametrize("major,path,label", [
    ("math", "admitted", "Yes"), ("math", "standard", "Not yet"),
    ("math", "early", "Not yet, declaring early (grades of 3.8 or higher)"),
    ("chemistry", "admitted", "Yes"), ("chemistry", "other", "Not yet"),
    ("biology", "admitted", "Yes"), ("biology", "other", "Not yet"),
])
def test_ac16_admission_label(major, path, label):
    assert paths(major)[path]["label"] == label


@pytest.mark.parametrize("major,path,starts", [
    ("math", "standard", [("WI", "AU"), ("SP", "WI"), ("AU", "SU")]),
    ("math", "early", [("WI", "AU"), ("SP", "WI"), ("AU", "SU")]),
    ("chemistry", "other", [("WI", "AU"), ("SP", "WI"), ("AU", "SU")]),
    ("biology", "other", [("WI", "SU"), ("SP", "AU"), ("AU", "WI")]),
])
def test_ac16_admission_starts(major, path, starts):
    got = sorted((s["starts"], s["done_by"]) for s in paths(major)[path]["starts"])
    assert got == sorted(starts)


def admission_sequences(major, path):
    return {r["id"]: r for r in paths(major)[path].get("requirements", [])
            if r["type"] == "sequence"}


@pytest.mark.parametrize("major,path,sid,options", [
    ("math", "standard", "calculus", {
        "regular": one([*span("MATH", 124, 125, 126, 208), ["MATH 300", "MATH 200"]]),
        "honors": math_slots(134, 135, 136)}),
    ("chemistry", "other", "general", {
        "regular": chem(142, 152, 162), "accelerated": chem(143, 153),
        "honors": chem(145, 155, 165)}),
    ("chemistry", "other", "physics", {
        "calculus": phys(121, 122), "algebra": phys(114, 115), "honors": phys(141, 142)}),
    ("chemistry", "other", "math", {
        "regular": math_slots(124, 125), "honors": math_slots(134, 135)}),
], ids=["math-calculus", "chem-general", "chem-physics", "chem-math"])
def test_ac16_admission_sequences(major, path, sid, options):
    req = admission_sequences(major, path)[sid]
    got = {o["id"]: o["slots"] for o in req["options"]}
    assert got == options
    assert all(set(o) == {"id", "slots"} for o in req["options"]), "only `id` and `slots`"


def test_ac16_chemistry_admission_is_only_the_three_sequences():
    reqs = paths("chemistry")["other"]["requirements"]
    assert sorted(r["id"] for r in reqs if r["type"] == "sequence") == ["general", "math", "physics"]
    assert len(reqs) == 3


def test_ac16_math_early_path_is_208_and_one_of_300_200():
    reqs = paths("math")["early"]["requirements"]
    assert all(r["type"] != "sequence" for r in reqs)
    all_of = [c for r in reqs if r["type"] == "all_of" for c in r["courses"]]
    choice = [(r["n"], sorted(r["courses"])) for r in reqs if r["type"] == "n_of"]
    assert all_of == ["MATH 208"] and choice == [(1, ["MATH 200", "MATH 300"])], reqs


def test_ac16_biology_admission_is_the_intro_series():
    (req,) = paths("biology")["other"]["requirements"]
    assert req["type"] == "all_of" and sorted(req["courses"]) == span("BIOL", 180, 200, 220)


# ---------------------------------------------------------------- gen-ed

@pytest.mark.parametrize("major,dept", [("biology", "BIOL"), ("chemistry", "CHEM"),
                                        ("math", "MATH")])
def test_ac16_gen_ed_is_that_of_economics_with_its_own_department(major, dept):
    want = json.loads(json.dumps(degree_file("econ")["gen_ed"]))
    want["department_limit"]["department"] = dept
    got = degree_file(major)["gen_ed"]
    assert got["foreign_language"] == 15
    assert got["department_limit"]["credits"] == 15
    assert sorted(got["department_limit"]["categories"]) == sorted(["A&H", "SSc", "NSc", "AoI"])
    assert got == want


# ---------------------------------------------------------------- courses (AC-2)

@pytest.mark.parametrize("major", NEW)
def test_ac16_every_course_has_every_field(major):
    courses = all_courses()
    bad = []
    for cid in sorted(used_ids(major)):
        c = courses[cid]
        wrong = []
        if not (isinstance(c.get("title"), str) and c["title"].strip()):
            wrong.append("title")
        if type(c.get("credits")) is not int or not 1 <= c["credits"] <= 10:
            wrong.append("credits")
        groups = c.get("prereqs")
        if not (isinstance(groups, list) and all(isinstance(g, list) and g for g in groups)):
            wrong.append("prereqs")
        offered = c.get("offered")
        if not (isinstance(offered, list) and offered and len(set(offered)) == len(offered)
                and set(offered) <= ALL_QUARTERS):
            wrong.append("offered")
        if type(c.get("offered_verified")) is not bool:
            wrong.append("offered_verified")
        labels = c.get("gen_ed")
        if not (isinstance(labels, list) and set(labels) <= LABELS
                and len(set(labels)) == len(labels)):
            wrong.append("gen_ed")
        if not allowed_url(c.get("source")):
            wrong.append("source")
        if wrong:
            bad.append((cid, wrong))
    assert not bad, bad


@lru_cache(maxsize=None)
def old_courses():
    out = {}
    for name in git_files("data/courses"):
        out.update(json.loads(git_show(name)))
    assert len(out) > 250
    return out


def new_course_ids():
    return sorted(set(all_courses()) - set(old_courses()))


def test_ac16_every_new_course_is_used_by_one_of_the_three():
    for major in NEW:
        degree_file(major)
    used = set().union(*(used_ids(m) for m in NEW))
    assert new_course_ids(), "no course was added"
    assert not sorted(set(new_course_ids()) - used), "new courses no major uses"


@pytest.mark.parametrize("major", NEW)
def test_ac16_every_course_has_a_description(major):
    descriptions = load(DESCRIPTIONS)
    ids = sorted(used_ids(major))
    missing = [c for c in ids if c not in descriptions]
    assert not missing, ("no description", missing)
    empty = [c for c in ids if not descriptions[c].get("description", "").strip()]
    assert not empty, empty
    bad = [c for c in ids if not allowed_url(descriptions[c].get("source"))]
    assert not bad, ("source", bad)


def test_ac16_no_unknown_ids_no_duplicate_keys_and_right_files():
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
            unknown += [(r.get("name") or r.get("id"), n)
                        for n in list(listed(r)) + r.get("suggested", []) if n not in courses]
            if "courses" in r:
                assert len(r["courses"]) == len(set(r["courses"])), r.get("name")
                assert set(r.get("suggested", [])) <= set(r["courses"]), r.get("name")
    assert not unknown, unknown
    for path in COURSES_DIR.glob("*.json"):
        for cid in load(path):
            assert path.name == department(cid).lower().replace(" ", "_") + ".json", (cid, path.name)


@pytest.mark.parametrize("major", NEW)
def test_ac16_every_url_is_uw(major):
    bad = sorted({u for u in urls_in(degree_file(major)) if not allowed_url(u)})
    assert not bad, bad


def test_ac16_new_unverified_courses_have_the_default_quarters():
    courses = all_courses()
    bad = {c: courses[c]["offered"] for c in new_course_ids()
           if courses[c]["offered_verified"] is False and courses[c]["offered"] != ["AU", "WI", "SP"]}
    assert not bad, bad


def test_ac16_overlaps_of_new_courses_are_on_both_courses():
    courses = all_courses()
    new = set(new_course_ids())
    bad = [(a, b) for a, c in courses.items() for b in c.get("overlaps", [])
           if (a in new or b in new) and a not in courses[b].get("overlaps", [])]
    assert not bad, bad


def test_ac16_majors_only_of_a_new_course_names_a_real_major():
    courses = all_courses()
    majors = {"biology", "chemistry", "cs", "econ", "hcde", "math", "physics"}
    bad = {c: courses[c]["majors_only"] for c in new_course_ids()
           if "majors_only" in courses[c] and not set(courses[c]["majors_only"]) <= majors}
    assert not bad, bad


# ---------------------------------------------------------------- what must not change

# section 5 (changed 2026-12-25): the one exception to "counts_as is not added"
CHEM_LABELS = {"CHEM 143": "CHEM 142", "CHEM 145": "CHEM 142"}


def test_ac16_old_courses_change_only_by_added_overlaps():
    """And CHEM 143 and 145 by `counts_as` (AC-26)."""
    now, bad = all_courses(), []
    for cid, before in old_courses().items():
        if cid not in now:
            bad.append((cid, "removed"))
            continue
        a, b = dict(before), dict(now[cid])
        old_overlaps, new_overlaps = a.pop("overlaps", []), b.pop("overlaps", [])
        if cid in CHEM_LABELS and b.get("counts_as") == CHEM_LABELS[cid]:
            del b["counts_as"]
        if a != b:
            bad.append((cid, sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))))
        if not set(old_overlaps) <= set(new_overlaps):
            bad.append((cid, "overlaps removed"))
    assert not bad, bad


def test_ac16_counts_as_is_not_added_by_the_developers():
    now = all_courses()
    added = {c for c, v in now.items() if "counts_as" in v} - {
        c for c, v in old_courses().items() if "counts_as" in v}
    assert {c: now[c]["counts_as"] for c in added} == CHEM_LABELS, sorted(added)


def test_ac16_old_descriptions_are_unchanged():
    before = json.loads(git_show("data/knowledge/course_descriptions.json"))
    now = load(DESCRIPTIONS)
    changed = [c for c, v in before.items() if now.get(c) != v]
    assert not changed, changed


@pytest.mark.parametrize("major", ["econ", "hcde", "physics"])
def test_ac16_other_degree_files_do_not_change(major):
    assert git_show(f"data/degrees/{major}.json") == (DEGREES / f"{major}.json").read_text("utf-8")


def test_contract_cs_mathematics_becomes_a_sequence_and_nothing_else_changes():
    before = json.loads(git_show("data/degrees/cs.json"))
    now = degree_file("cs")
    old_reqs, new_reqs = before["degree"]["requirements"], now["degree"]["requirements"]
    old = next(r for r in old_reqs if r["type"] == "all_of"
               and set(r["courses"]) == set(span("MATH", 124, 125, 126, 208)))
    (seq,) = [r for r in new_reqs if r["type"] == "sequence"]
    assert seq["id"] == "mathematics" and seq["name"] == old["name"]
    assert "question" not in seq and "choices" not in seq and not seq.get("own_courses")
    assert [(o["id"], o["slots"]) for o in seq["options"]] == [
        ("regular", math_slots(124, 125, 126, 208)), ("honors", math_slots(134, 135, 136))]
    assert len(new_reqs) == len(old_reqs)
    assert new_reqs.index(seq) == old_reqs.index(old)
    assert [r for r in new_reqs if r is not seq] == [r for r in old_reqs if r is not old]
    rest = lambda d: {**d, "degree": {k: v for k, v in d["degree"].items() if k != "requirements"}}
    assert rest(now) == rest(before)


# ---------------------------------------------------------------- reports (AC-3, section 5)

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
def test_ac16_report_has_exactly_one_row_for_every_used_course(major):
    ids = [r[0] for r in rows(major)]
    wanted = used_ids(major)
    assert not sorted({c for c in ids if ids.count(c) > 1}), "duplicate rows"
    assert not sorted(wanted - set(ids)), ("missing rows", sorted(wanted - set(ids)))


@pytest.mark.parametrize("major", NEW)
def test_ac16_report_has_nothing_unchecked(major):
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
def test_ac16_report_has_the_section(major, heading):
    assert any(ln.strip() for ln in section(major, heading)), f"{heading} is empty"


@pytest.mark.parametrize("major", NEW)
def test_ac16_report_requirement_lines_and_corrections(major):
    lines = [ln for ln in section(major, "## Requirements") if ln.startswith("- ")]
    data = degree_file(major)
    assert len(lines) >= len(data["degree"]["requirements"])
    for code in [c["code"] for c in data["gen_ed"]["categories"]]:
        assert [ln for ln in lines if ln.startswith(f"- Gen-ed {code} (")], code
    text = "\n".join(section(major, "## Corrections")).strip()
    assert text.startswith(("None", "- None")) or "http" in text, text[:200]


def test_ac16_chemistry_report_quotes_the_one_use_rule():
    text = " ".join(report("chemistry").split())
    assert "Each course can only be used to fulfill one requirement" in text


# Courses of a sequence that another option has a different version of: {regular: other versions}
OTHER_VERSIONS = {
    "PHYS 121": {"PHYS 141", "PHYS 114"}, "PHYS 122": {"PHYS 142", "PHYS 115"},
    "PHYS 114": {"PHYS 121", "PHYS 141"}, "PHYS 115": {"PHYS 122", "PHYS 142"},
    "CHEM 142": {"CHEM 143", "CHEM 145"}, "CHEM 152": {"CHEM 153", "CHEM 155"},
}
PHYSICS_AND_GENERAL_CHEMISTRY = set(span("PHYS", 115, 116, 117, 118, 119, 122, 123, 142, 143)
                                    + span("CHEM", 152, 153, 155, 162, 165))


@pytest.mark.parametrize("major", ["biology", "chemistry"])
def test_ac16_report_lists_courses_that_name_only_the_regular_prerequisite(major):
    """"Physics and general chemistry courses that name only a regular course as a prerequisite,
    where a sequence allows another version, are listed in the report." AMBIGUITY: read as: every
    such course of a physics or general chemistry sequence that the major uses has its id in the
    report's text outside the Courses table (the table names every course anyway)."""
    courses = all_courses()
    text = report(major)
    outside = re.sub(r"(?s)\n## Courses\n.*?(?=\n## |\Z)", "\n", text)
    own = PHYSICS_AND_GENERAL_CHEMISTRY & used_ids(major)
    wanted = sorted(cid for cid in own for group in courses[cid]["prereqs"]
                    for regular, others in OTHER_VERSIONS.items()
                    if regular in group and not set(group) & others)
    missing = sorted({c for c in wanted if c not in outside})
    assert not missing, ("not listed in the report", missing)


# ---------------------------------------------------------------- source pages (section 5)

def address(url):
    parsed = urlparse(url)
    return (parsed.netloc.removeprefix("www.") + parsed.path).rstrip("/")


def pages(major):
    return {p.name: load_source(p) for p in sorted(SOURCES.glob("*.md"))
            if load_source(p).degrees == (major,)}


@pytest.mark.parametrize("major", NEW)
def test_ac16_source_pages_of_a_new_major(major):
    found = pages(major)
    assert len(found) >= 2, ("degree, admission and advising pages", sorted(found))
    assert all(d.source.startswith("https://") and allowed_url(d.source) and len(d.body) > 200
               for d in found.values())
    addresses = [address(d.source) for d in found.values()]
    advising = address(degree_file(major)["degree"]["advising"]["url"])
    assert advising in addresses, (advising, addresses)
    hosts = {a.split("/")[0] for a in addresses}
    assert ADVISING_HOST[major] in hosts, hosts


def test_ac16_biology_elective_lists_page_is_there():
    addresses = [address(d.source) for d in pages("biology").values()]
    assert any(a.startswith("biology.washington.edu") and a.endswith("elective-lists")
               for a in addresses), addresses


def test_ac16_chemistry_has_the_degree_and_the_admission_page():
    titles = [address(d.source) for d in pages("chemistry").values()]
    assert any("admission" in a for a in titles), titles
    assert len([a for a in titles if a.startswith("chem.washington.edu")]) >= 2, titles


def test_ac16_the_gen_ed_page_is_tagged_for_all_six_college_majors():
    assert sorted(load_source(SOURCES / "uw-gen-ed.md").degrees) == [
        "biology", "chemistry", "cs", "econ", "math", "physics"]


@pytest.mark.parametrize("major", NEW)
def test_ac16_source_pages_hold_no_personal_email(major):
    from test_mc_sources import EMAIL

    assert pages(major), "no pages"
    shared = re.compile(r"bio|chem|math|advis|ugrad|undergrad|admi|office|info|^dso$", re.I)
    for name, doc in pages(major).items():
        personal = [e for e in EMAIL.findall(doc.body) if not shared.search(e.split("@")[0])]
        assert personal == [], (name, personal)


# ---------------------------------------------------------------- settled: routes and notes

GRADE_ROUTES = span("BIOL", 421, 423, 433, 439, 480)


def test_settled_biol_480_has_only_the_route_without_a_grade():
    groups = all_courses()["BIOL 480"]["prereqs"]
    assert ["BIOL 356"] in groups, groups
    assert not [g for g in groups if "BIOL 356" in g and "BIOL 180" in g], groups


def test_settled_biology_report_lists_the_left_out_grade_routes():
    outside = re.sub(r"(?s)\n## Courses\n.*?(?=\n## |\Z)", "\n", report("biology"))
    missing = [c for c in GRADE_ROUTES
               if c in used_ids("biology") and c.split()[1] not in outside]
    assert not missing, ("not listed in the report", missing)


def test_settled_biology_report_has_the_two_math_notes():
    text = " ".join(section("biology", "## Not modeled")) + " ".join(
        section("math", "## Not modeled"))
    assert re.search(r"(?i)two MATH courses", text), "no more than two MATH courses per quarter"
    assert "402" in text and "411" in text, "only one of the algebra sequences counts"
