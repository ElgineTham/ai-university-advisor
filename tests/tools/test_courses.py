"""get_course / get_unlocks: AC-3, 4, 5, 6, 18, 19, 26 (course_id), 28."""
import copy
from urllib.parse import quote

import pytest

from advisor.tools import Toolbox
from real_catalog import cs_course_ids
from tools_helpers import (call, expect_err, expected_unlocks, load_catalog,
                           load_descriptions, mini_data, write_json)

COURSES = load_catalog()
# specs/major-choice.md: get_unlocks splits the direct unlocks into `unlocks` (courses the major
# uses) and `other_unlocks` (the ids of the rest), with a `note` if there are any of those.
CS_USED = set(cs_course_ids())
DESCS = load_descriptions()
GET_COURSE_KEYS = {"id", "title", "credits", "prereqs", "offered", "offered_verified",
                   "gen_ed", "unlocks", "description", "source", "recommended"}
SHARED = ("id", "title", "credits", "prereqs", "offered", "gen_ed", "unlocks", "recommended")


def expected_keys(cid):
    """specs/planner-major-rules.md: get_course has `overlaps` and `credit_note` only for a course
    that overlaps one, whichever of the two lists the other, and `majors_only` and `majors_note`
    only for a course limited to some majors."""
    overlapping = COURSES[cid].get("overlaps") or any(
        cid in c.get("overlaps", []) for c in COURSES.values())
    keys = set(GET_COURSE_KEYS)
    if overlapping:
        keys |= {"overlaps", "credit_note"}
    if COURSES[cid].get("majors_only"):
        keys |= {"majors_only", "majors_note"}
    if has_honors_note(cid):
        keys |= {"honors_note"}
    return keys


def has_honors_note(cid):
    """specs/econ-physics.md, section 5b: the course has `counts_as`, or one of its prerequisite
    groups names a regular course but not its honors version."""
    course = COURSES[cid]
    if course.get("counts_as"):
        return True
    return any(v["counts_as"] in group and honors not in group
               for group in course["prereqs"]
               for honors, v in COURSES.items() if v.get("counts_as"))


def api_course(client, cid):
    r = client.get("/courses/" + quote(cid))
    assert r.status_code == 200
    return r.json()


def test_ac3_get_course_cse332(tb, client):
    res = call(tb, "get_course", {"course_id": "CSE 332"})
    assert res.ok is True
    c = res.content
    assert set(c) == expected_keys("CSE 332")
    api = api_course(client, "CSE 332")
    for k in SHARED:
        assert c[k] == api[k], k
    assert c["id"] == "CSE 332"
    assert c["description"] == DESCS["CSE 332"]["description"]
    assert c["source"] == DESCS["CSE 332"]["source"]
    assert c["offered_verified"] is True
    assert c["prereqs"] == [["CSE 311"]]
    assert c["credits"] == 4 and isinstance(c["credits"], int)


@pytest.mark.parametrize("cid", sorted(COURSES))
def test_ac4_every_course_matches_api(tb, client, cid):
    res = call(tb, "get_course", {"course_id": cid})
    assert res.ok is True, res.content
    c = res.content
    assert set(c) == expected_keys(cid)
    api = api_course(client, cid)
    for k in SHARED:
        assert c[k] == api[k], (cid, k)
    gu = call(tb, "get_unlocks", {"course_id": cid})
    assert c["unlocks"] == sorted([u["id"] for u in gu.content["unlocks"]]
                                  + gu.content.get("other_unlocks", []))
    raw = COURSES[cid]
    assert c["offered_verified"] is raw.get("offered_verified", False)
    assert c["recommended"] == raw.get("recommended", [])
    assert c["gen_ed"] == raw.get("gen_ed", [])
    if cid in DESCS:
        assert c["description"] == DESCS[cid]["description"]
        assert c["source"] == DESCS[cid]["source"]
    else:
        assert c["description"] is None and c["source"] is None


def test_get_course_offered_is_ordered_subset(tb):
    for cid in COURSES:
        off = call(tb, "get_course", {"course_id": cid}).content["offered"]
        order = ["AU", "WI", "SP", "SU"]
        assert off == [t for t in order if t in off]


@pytest.mark.parametrize("variant,canon", [
    ("cse 332", "CSE 332"),
    ("  CSE   332 ", "CSE 332"),
    ("cse332", "CSE 332"),
    ("CSE-332", "CSE 332"),
    ("cse-332", "CSE 332"),
    ("cse\t332", "CSE 332"),
    ("ee271", "E E 271"),
    ("e e 271", "E E 271"),
    ("E E 271", "E E 271"),
    ("e-e-271", "E E 271"),
    ("cheme476", "CHEM E 476"),
    ("chem e 476", "CHEM E 476"),
    ("CHEM E 476", "CHEM E 476"),
])
def test_ac5_id_variants(tb, variant, canon):
    for tool in ("get_course", "get_unlocks"):
        res = call(tb, tool, {"course_id": variant})
        assert res.ok is True, (tool, variant, res.content)
        assert res.content["id"] == canon


def test_ac5_ambiguous_compact_form_requires_exact_match(tmp_path):
    x = {"title": "x", "credits": 3, "prereqs": [], "offered": ["AU"], "offered_verified": True}
    y = dict(x, title="y")
    cat = write_json(tmp_path / "c.json", mini_data({"EE 271": x, "E E 271": y}))
    d = write_json(tmp_path / "d.json", {})
    t = Toolbox(catalog_path=cat, descriptions_path=d)
    assert call(t, "get_course", {"course_id": "EE 271"}).content["title"] == "x"
    assert call(t, "get_course", {"course_id": "e e 271"}).content["title"] == "y"
    # exact step-1 matches still work after case/space normalization
    assert call(t, "get_course", {"course_id": "  ee   271 "}).content["id"] == "EE 271"
    # compact form is shared, so step 2 is skipped
    expect_err(call(t, "get_course", {"course_id": "ee271"}), "unknown_course")
    expect_err(call(t, "get_course", {"course_id": "EE-271"}), "unknown_course")


@pytest.mark.parametrize("cid", sorted(COURSES))
def test_ac6_unlocks_every_course(tb, cid):
    res = call(tb, "get_unlocks", {"course_id": cid})
    assert res.ok is True
    keys = {"id", "unlocks", "recommended_for"}
    if COURSES[cid].get("counts_as"):  # specs/econ-physics.md, section 5b
        keys.add("honors_note")
    assert set(res.content) - {"other_unlocks", "note"} == keys
    assert res.content["id"] == cid
    exp = expected_unlocks(COURSES, cid)
    got = res.content["unlocks"]
    assert [u["id"] for u in got] == [c for c in exp if c in CS_USED]
    assert res.content.get("other_unlocks", []) == [c for c in exp if c not in CS_USED]
    assert ("note" in res.content) is any(c not in CS_USED for c in exp)
    for u in got:
        assert set(u) == {"id", "title"}
        assert u["title"] == COURSES[u["id"]]["title"]
    recommenders = sorted(c for c, v in COURSES.items()
                          if any(cid in g for g in v.get("recommended", [])) and c not in exp)
    assert res.content["recommended_for"] == [
        {"id": c, "title": COURSES[c]["title"]} for c in recommenders]


def test_ac6_known_values(tb):
    res = call(tb, "get_unlocks", {"course_id": "CSE 312"})
    assert [u["id"] for u in res.content["unlocks"]] == [
        "CSE 421", "CSE 422", "CSE 426", "CSE 427", "CSE 428", "CSE 431", "CSE 434",
        "CSE 438", "CSE 446", "CSE 447", "CSE 473", "CSE 481", "STAT 391"]
    # CSE 421 unlocks nothing for CS; MATH 462 (specs/math-chem-bio.md) is another major's course
    last = call(tb, "get_unlocks", {"course_id": "CSE 421"}).content
    assert last.pop("other_unlocks") == ["MATH 462"]
    assert last.pop("note") == ("Say in one sentence that it also unlocks 1 other course that isn't "
                                "part of the CS degree, naming at most three.")
    assert last == {"id": "CSE 421", "unlocks": [], "recommended_for": []}
    # direct only: CSE 421 is two steps from CSE 311 and must not appear
    ids = [u["id"] for u in call(tb, "get_unlocks", {"course_id": "CSE 311"}).content["unlocks"]]
    assert "CSE 332" in ids and "CSE 421" not in ids


def test_ac6_some_course_unlocks_nothing(tb):
    empties = [c for c in COURSES if not expected_unlocks(COURSES, c)]
    assert empties
    for c in empties:
        got = call(tb, "get_unlocks", {"course_id": c}).content
        assert got["unlocks"] == [] and got.get("other_unlocks", []) == []
        assert call(tb, "get_course", {"course_id": c}).content["unlocks"] == []


@pytest.mark.parametrize("tool", ["get_course", "get_unlocks"])
@pytest.mark.parametrize("bad", ["", "   ", "\t\n", "X" * 21, " " + "X" * 21 + " "])
def test_ac18_bad_length_is_invalid_input(tb, tool, bad):
    expect_err(call(tb, tool, {"course_id": bad}), "invalid_input")


@pytest.mark.parametrize("tool", ["get_course", "get_unlocks"])
def test_ac18_ac26_boundary_20_chars_is_unknown_course(tb, tool):
    expect_err(call(tb, tool, {"course_id": "X" * 20}), "unknown_course")
    expect_err(call(tb, tool, {"course_id": "  " + "X" * 20 + "  "}), "unknown_course")
    expect_err(call(tb, tool, {"course_id": "X"}), "unknown_course")
    # 19 chars
    expect_err(call(tb, tool, {"course_id": "X" * 19}), "unknown_course")


@pytest.mark.parametrize("tool", ["get_course", "get_unlocks"])
@pytest.mark.parametrize("bad", ["CSE 999", "CSE 33", "CSE 3321", "CSE", "332"])
def test_ac19_unknown_course_message_contains_input(tb, tool, bad):
    res = call(tb, tool, {"course_id": bad})
    expect_err(res, "unknown_course")
    assert bad in res.content["message"]


def test_ac19_message_contains_raw_input_with_odd_case(tb):
    res = call(tb, "get_course", {"course_id": "xyz 99"})
    expect_err(res, "unknown_course")
    assert "xyz 99" in res.content["message"]


def test_ac28_missing_description_gives_null(tmp_path):
    descs = {k: v for k, v in DESCS.items() if k != "CSE 332"}
    d = write_json(tmp_path / "d.json", descs)
    t = Toolbox(descriptions_path=d)
    res = call(t, "get_course", {"course_id": "CSE 332"})
    assert res.ok is True
    assert res.content["description"] is None
    assert res.content["source"] is None
    assert set(res.content) == expected_keys("CSE 332")
    other = call(t, "get_course", {"course_id": "CSE 311"})
    assert other.content["description"] == DESCS["CSE 311"]["description"]


def test_ac28_mini_catalog_empty_descriptions(tmp_path):
    cat = write_json(tmp_path / "c.json", mini_data())
    d = write_json(tmp_path / "d.json", {})
    t = Toolbox(catalog_path=cat, descriptions_path=d)
    for cid in ("CSE 142", "CSE 143", "CSE 311"):
        c = call(t, "get_course", {"course_id": cid}).content
        assert c["description"] is None and c["source"] is None


def test_gen_ed_default_when_missing(tmp_path):
    # parse_catalog requires offered_verified, so only the gen_ed default is testable here.
    data = mini_data()
    for v in data["courses"].values():
        v.pop("gen_ed", None)
    cat = write_json(tmp_path / "c.json", data)
    d = write_json(tmp_path / "d.json", {})
    t = Toolbox(catalog_path=cat, descriptions_path=d)
    c = call(t, "get_course", {"course_id": "CSE 143"}).content
    assert c["offered_verified"] is True
    assert c["gen_ed"] == []
    assert c["prereqs"] == [["CSE 142"]]
    assert c["unlocks"] == ["CSE 311"]
    u = call(t, "get_unlocks", {"course_id": "CSE 142"}).content
    assert u.pop("other_unlocks", []) == []
    assert u =={"id": "CSE 142", "unlocks": [{"id": "CSE 143", "title": "Intro II"}],
                 "recommended_for": []}


def test_unlocks_include_course_listing_id_in_any_group(tmp_path):
    data = mini_data({"CSE 400": {"title": "Capstone", "credits": 3,
                                  "prereqs": [["CSE 311"], ["CSE 142", "CSE 143"]],
                                  "offered": ["AU"], "offered_verified": True}})
    # specs/major-choice.md: `unlocks` has only courses the degree uses.
    data["degree"]["requirements"][0]["courses"].append("CSE 400")
    cat = write_json(tmp_path / "c.json", data)
    d = write_json(tmp_path / "d.json", {})
    t = Toolbox(catalog_path=cat, descriptions_path=d)
    for pre in ("CSE 311", "CSE 142", "CSE 143"):
        ids = [u["id"] for u in call(t, "get_unlocks", {"course_id": pre}).content["unlocks"]]
        assert "CSE 400" in ids, pre
    assert [u["id"] for u in call(t, "get_unlocks", {"course_id": "CSE 142"}).content["unlocks"]] == ["CSE 143", "CSE 400"]


def test_get_course_results_are_independent_copies(tb):
    a = call(tb, "get_course", {"course_id": "CSE 311"}).content
    snapshot = copy.deepcopy(a)
    a["prereqs"].append(["JUNK 1"])
    a["unlocks"].clear()
    a["gen_ed"].append("zzz")
    b = call(tb, "get_course", {"course_id": "CSE 311"}).content
    assert b == snapshot
