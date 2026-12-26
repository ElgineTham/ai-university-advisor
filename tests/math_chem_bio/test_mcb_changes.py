"""The changes of 2026-12-25 to specs/math-chem-bio.md on the real files: the second try (AC-25, the
CS example), CHEM 143 and 145 counting as CHEM 142 (AC-26, and `honors_note` of
specs/econ-physics.md section 5b), Biology's chemistry set through the API (AC-27), the chat note
(AC-28), and two cases the reviewer found (BIOL 359; PHYS 141 with PHYS 115)."""
import json
from functools import lru_cache

import pytest
from fastapi.testclient import TestClient

import ep_helpers as ep
from mcb_helpers import (ADMISSION_PATHS, ALL_PATHS, CHEM_STARTS, CHOICES, END, START, all_courses,
                         build, degree_file, expand, planned, problems, removable)

NEW_LABELS = {"CHEM 143": "CHEM 142", "CHEM 145": "CHEM 142"}
GENERAL = {f"CHEM {n}" for n in (110, 142, 143, 145, 152, 153, 155, 162, 165)}


def made(major, completed, path=None, choice=None, **kw):
    return build(major, path, completed=completed, choice=choice, **kw).to_dict()


def recount(major, plan, completed, path=None, choice=None):
    return problems(major, plan, completed=completed, path=path,
                    choice={"chemistry": choice} if choice else None)


def overlap_pairs(plan):
    return {(o["course"], o["with"]) for o in plan.get("overlaps", [])}


@lru_cache(maxsize=None)
def client():
    from advisor.api import create_app

    return TestClient(create_app(ALL_PATHS))


@lru_cache(maxsize=None)
def box(major):
    from advisor.tools import Toolbox

    return Toolbox(catalog_path=ep.PATHS_BY_MAJOR[major])


BODY = {"start": START, "graduate_by": END, "max_credits": 18}


def biology_post(completed, **extra):
    r = client().post("/plan", json=dict(BODY, major="biology", completed=completed, **extra))
    assert r.status_code == 200, r.text
    assert r.json()["feasible"] is True, r.text
    return r.json()


def tool_input(major, **extra):
    given = dict(BODY, total_credits_earned=None, **extra)
    if major in ADMISSION_PATHS or major == "physics":
        given["admission"] = "admitted"
    return given


def biology_tool(**extra):
    result = box("biology").run("make_plan", tool_input("biology", **extra))
    assert result.ok is True, result.content
    return result.content


# ---------------------------------------------------------------- AC-25: the CS example

CS_DONE = ["MATH 134", "MATH 135"]


def test_ac25_cs_honors_that_does_not_fit_uses_math_126_and_208():
    plan = made("cs", CS_DONE, start="WI2027")
    ids = set(planned(plan))
    assert {"MATH 126", "MATH 208"} <= ids, sorted(ids)
    assert not ids & {"MATH 124", "MATH 125", "MATH 136"}, sorted(ids)
    data = degree_file("cs")
    whole = expand(data, {"mathematics": "regular"}, CS_DONE, all_courses())
    assert ep.problems(whole, all_courses(), plan, completed=CS_DONE, path=None,
                       max_credits=18) == []


def test_ac25_cs_honors_that_fits_is_kept():
    """The same student a quarter earlier: MATH 136 (spring) fits, so nothing changes."""
    ids = set(planned(made("cs", CS_DONE)))
    assert "MATH 136" in ids and not ids & {"MATH 126", "MATH 208"}, sorted(ids)


def test_ac25_cs_example_through_the_api():
    r = client().post("/plan", json=dict(BODY, major="cs", start="WI2027", completed=CS_DONE))
    assert r.status_code == 200 and r.json()["feasible"] is True, r.text
    ids = set(planned(r.json()["plan"]))
    assert {"MATH 126", "MATH 208"} <= ids and "MATH 136" not in ids


# ---------------------------------------------------------------- AC-26: the label itself

def test_ac26_exactly_chem_143_and_145_got_the_label():
    courses = all_courses()
    assert {c: v.get("counts_as") for c, v in courses.items()
            if c.startswith("CHEM ") and "counts_as" in v} == NEW_LABELS
    for cid in ("CHEM 120", "CHEM 153", "CHEM 155", "CHEM 165"):
        assert "counts_as" not in courses[cid], cid


# ---------------------------------------------------------------- AC-26: no credit twice

DONE = {"145": ["CHEM 145", "CHEM 152", "CHEM 162"], "143": ["CHEM 143", "CHEM 152", "CHEM 162"]}
CHEMISTRY_PLANNED = {None: set(), "full": set(), "middle": {"CHEM 223", "CHEM 224"},
                     "short": {"CHEM 120", "CHEM 220", "CHEM 221"}}


@pytest.mark.parametrize("chem", CHEM_STARTS)
@pytest.mark.parametrize("path", ADMISSION_PATHS["biology"])
@pytest.mark.parametrize("choice", CHOICES, ids=str)
@pytest.mark.parametrize("first", DONE)
def test_ac26_biology_plans_no_chem_142(first, choice, path, chem):
    done = DONE[first]
    plan = made("biology", done, path=path, choice=choice, chem=chem)
    ids = set(planned(plan))
    assert not ids & {"CHEM 142", "CHEM 110"}, sorted(ids)
    if choice in (None, "full"):
        assert not ids & GENERAL, sorted(ids & GENERAL)
        assert {"CHEM 237", "CHEM 238", "CHEM 239"} <= ids
    else:
        assert ids & (GENERAL | {f"CHEM {n}" for n in (120, 220, 221, 223, 224)}) == (
            CHEMISTRY_PLANNED[choice])
    assert recount("biology", plan, done, path=path, choice=choice) == []


@pytest.mark.parametrize("chem", CHEM_STARTS)
@pytest.mark.parametrize("path", ADMISSION_PATHS["chemistry"])
@pytest.mark.parametrize("first", DONE)
def test_ac26_chemistry_plans_no_chem_142(first, path, chem):
    done = DONE[first]
    plan = made("chemistry", done, path=path, chem=chem)
    ids = set(planned(plan))
    assert not ids & GENERAL, sorted(ids & GENERAL)
    assert recount("chemistry", plan, done, path=path) == []


@pytest.mark.parametrize("first", ["CHEM 143", "CHEM 145"])
@pytest.mark.parametrize("major", ["biology", "chemistry", "hcde"])
def test_ac26_the_first_course_alone_already_counts(major, first):
    plan = build(major, completed=[first]).to_dict()
    assert "CHEM 142" not in planned(plan), planned(plan)


@pytest.mark.parametrize("path", ADMISSION_PATHS["biology"])
def test_ac26_chem_120_with_full_chosen_still_plans_chem_142_with_the_overlap_note(path):
    plan = made("biology", ["CHEM 120"], path=path, choice="full")
    assert "CHEM 142" in planned(plan)
    assert ("CHEM 142", "CHEM 120") in overlap_pairs(plan), plan.get("overlaps")
    assert recount("biology", plan, ["CHEM 120"], path=path, choice="full") == []


def test_ac26_the_overlap_note_reaches_the_chat():
    result = biology_tool(completed=["CHEM 120"], sequences={"chemistry": "full"})
    note = ("Say that CHEM 142 and CHEM 120 overlap, that UW doesn't give full credit for both, "
            "and to check with an adviser whether they need CHEM 142.")
    assert result["notes"].count(note) == 1, result["notes"]


# ---------------------------------------------------------------- honors_note (econ-physics 5b)

def stand_in_sentence(cid):
    return f"{cid} counts as CHEM 142 wherever CHEM 142 is needed as a prerequisite."


@pytest.mark.parametrize("tool", ["get_course", "get_unlocks"])
@pytest.mark.parametrize("cid", sorted(NEW_LABELS))
def test_ac26_honors_note_of_chem_143_and_145(tool, cid):
    result = box("chemistry").run(tool, {"course_id": cid})
    assert result.ok is True, result.content
    note = result.content["honors_note"]
    assert note.startswith(stand_in_sentence(cid)), note
    courses = all_courses()
    pairs = tool == "get_course" and any("CHEM 142" in g for g in courses[cid]["prereqs"])
    if not pairs:
        assert note == stand_in_sentence(cid)


@pytest.mark.parametrize("tool", ["get_course", "get_unlocks"])
@pytest.mark.parametrize("cid", ["CHEM 120", "CHEM 142", "CHEM 153", "CHEM 155", "CHEM 165"])
def test_ac26_no_stand_in_sentence_for_the_other_general_courses(tool, cid):
    result = box("chemistry").run(tool, {"course_id": cid})
    assert result.ok is True, result.content
    assert "counts as CHEM 142" not in result.content.get("honors_note", "")


def pair_sentences(cid):
    """[{sentences for one regular course of a prerequisite group}], in the order of the
    prerequisites. AMBIGUOUS: two honors courses (CHEM 143 and 145) now stand for one regular
    course, and the spec doesn't order their two sentences; either order is accepted."""
    courses = all_courses()
    out = []
    for group in courses[cid]["prereqs"]:
        for regular in group:
            found = {f"{h} also meets the {regular} prerequisite."
                     for h, v in courses.items()
                     if v.get("counts_as") == regular and h not in group and h != cid}
            if found:
                out.append(found)
    return out


def names_chem_142():
    return sorted(c for c, v in all_courses().items()
                  if any("CHEM 142" in g and not {"CHEM 143", "CHEM 145"} <= set(g)
                         for g in v["prereqs"]))


def test_ac26_courses_that_name_only_the_regular_course_say_that_143_and_145_meet_it():
    courses, bad = all_courses(), []
    assert names_chem_142(), "no course to check"
    for cid in names_chem_142():
        result = box("chemistry").run("get_course", {"course_id": cid})
        assert result.ok is True, (cid, result.content)
        left = result.content.get("honors_note", "")
        own = courses[cid].get("counts_as")
        if own:
            first = f"{cid} counts as {own} wherever {own} is needed as a prerequisite."
            left = left.removeprefix(first).strip()
        for sentences in pair_sentences(cid):
            remaining = set(sentences)
            while remaining:
                found = next((s for s in remaining if left.startswith(s)), None)
                if found is None:
                    break
                remaining.discard(found)
                left = left[len(found):].removeprefix(" ")
            if remaining:
                bad.append((cid, result.content.get("honors_note"), sorted(remaining)))
                break
        else:
            if left:
                bad.append((cid, result.content.get("honors_note"), "extra text"))
    assert not bad, bad[:5]


# ---------------------------------------------------------------- AC-27 through the API

SHORT_DONE = ["CHEM 120", "CHEM 220"]


def test_ac27_nothing_sent_continues_the_short_set():
    body = biology_post(SHORT_DONE)
    ids = set(planned(body["plan"]))
    assert "CHEM 221" in ids and "CHEM 142" not in ids, sorted(ids)
    (entry,) = body["sequences"]
    assert (entry["choice"], entry["option"], entry["assumed"]) == ("short", "short", True)


def test_ac27_full_gives_chem_142_and_organic_chemistry():
    body = biology_post(SHORT_DONE, sequences={"chemistry": "full"})
    ids = set(planned(body["plan"]))
    assert {"CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 239"} <= ids, (
        sorted(ids))
    assert "CHEM 221" not in ids
    (entry,) = body["sequences"]
    assert (entry["choice"], entry["option"], entry["assumed"]) == ("full", "full-regular", False)


# ---------------------------------------------------------------- AC-28 with the real labels

def chemistry_req():
    (req,) = [r for r in degree_file("biology")["degree"]["requirements"] if r.get("question")]
    return req


def assumption(option_id):
    req = chemistry_req()
    (opt,) = [o for o in req["options"] if o["id"] == option_id]
    others = [c["label"] for c in req["choices"] if c["id"] != opt["choice"]]
    assert len(others) == 2
    start = (f'Say that the plan assumes "{opt["label"]}" for the chemistry sequence, and that '
             "the student can choose instead: ")
    return start, others


@pytest.mark.parametrize("done,option_id", [
    ([], "full-regular"), (["CHEM 143"], "full-accelerated"), (SHORT_DONE, "short"),
    (["CHEM 223"], "middle-regular"),
], ids=["new", "143", "short", "223"])
def test_ac28_biology_note(done, option_id):
    """AMBIGUOUS: how the other choices' labels are joined isn't said; the labels hold commas."""
    notes = biology_tool(completed=done)["notes"]
    (found,) = [n for n in notes if "the plan assumes \"" in n]
    start, (one, two) = assumption(option_id)
    assert found in {f"{start}{one}{sep}{two}." for sep in (", ", "; ", " or ", ", or ")}, found


@pytest.mark.parametrize("choice", ["full", "middle", "short"])
def test_ac28_biology_no_note_with_a_given_choice(choice):
    notes = biology_tool(sequences={"chemistry": choice})["notes"]
    assert not [n for n in notes if "the plan assumes \"" in n or "choose instead" in n], notes


@pytest.mark.parametrize("major", ["chemistry", "math", "cs", "physics"])
def test_ac28_no_note_for_majors_without_a_question(major):
    result = box(major).run("make_plan", tool_input(major))
    assert result.ok is True and result.content["feasible"] is True, result.content
    assert "choose instead" not in json.dumps(result.content)


# ---------------------------------------------------------------- BIOL 359 completed

STATISTICS = {"Q SCI 381", "BIOST 310", "STAT 220", "STAT 311", "BIOL 359"}


def biology_electives():
    (found,) = [r for r in degree_file("biology")["degree"]["requirements"]
                if r["type"] == "credits" and r["min"] == 18]
    return found


def test_edge_biol_359_is_on_the_labeled_electives_list_and_statistics_is_not_labeled():
    reqs = degree_file("biology")["degree"]["requirements"]
    (stats,) = [r for r in reqs if r["type"] == "n_of" and set(r["courses"]) == STATISTICS]
    assert not stats.get("own_courses")
    assert biology_electives().get("own_courses") is True
    assert "BIOL 359" in biology_electives()["courses"]


@pytest.mark.parametrize("path", ADMISSION_PATHS["biology"])
def test_edge_biol_359_completed_counts_for_statistics_and_as_an_elective(path):
    """The label rule (specs/own-courses.md): an unlabeled requirement shares with a labeled one."""
    done = ["BIOL 359"]
    plan = made("biology", done, path=path)
    ids = set(planned(plan))
    assert not ids & STATISTICS, sorted(ids & STATISTICS)
    assert recount("biology", plan, done, path=path) == []
    assert removable("biology", plan, completed=done, path=path) == []


def labeled_met(have):
    """1 foundations course and 6 + 6 + 6 + 18 credits, no course used twice; and two labs."""
    reqs = degree_file("biology")["degree"]["requirements"]
    courses = all_courses()
    (labs,) = [r for r in reqs if r["type"] == "n_of" and r["n"] == 2]
    labeled = [r for r in reqs if r.get("own_courses") and r["type"] != "sequence"]
    assert len(labeled) == 5
    return (len(set(have) & set(labs["courses"])) >= 2
            and ep.labeled_assignment(labeled, set(have), courses, ep.overlap_map(courses)))


def decisive(rest, listed):
    """(left out, added): a student who has `rest` without one planned elective, plus another,
    smaller elective, meets the labeled rules with BIOL 359 and not without it. BIOL 359 has 3
    credits, so it can't stand in for a whole planned elective."""
    others = sorted(listed - set(rest) - {"BIOL 359"})
    for gone in [c for c in rest if c in listed]:
        for added in others:
            left = [c for c in rest if c != gone] + [added]
            if labeled_met([*left, "BIOL 359"]) and not labeled_met(left):
                return gone, added
    return None


def test_edge_biol_359_can_be_the_elective_that_is_still_missing():
    """A student whose completed courses are short of the electives by no more than BIOL 359: with
    it done, nothing from the elective lists is planned."""
    fresh = planned(made("biology", []))
    listed = set(biology_electives()["courses"])
    rest = [c for c in fresh if c != "Q SCI 381"]
    found = decisive(rest, listed)
    assert found, "no case in which BIOL 359 decides"
    gone, added = found
    done = [c for c in rest if c != gone] + [added, "BIOL 359"]
    plan = made("biology", done)
    assert not set(planned(plan)) & (listed | STATISTICS), (found, planned(plan))
    assert recount("biology", plan, done) == []
    without = made("biology", [c for c in done if c != "BIOL 359"])
    assert set(planned(without)) & listed, planned(without)


# ---------------------------------------------------------------- PHYS 141 and PHYS 115 completed

MIXED = ["PHYS 141", "PHYS 115"]


@pytest.mark.parametrize("path", ["admitted", "other"])
@pytest.mark.parametrize("major", ["chemistry", "biology"])
def test_edge_phys_141_and_115_give_a_valid_plan_with_the_overlap_note(major, path):
    plan = made(major, MIXED, path=path)
    assert recount(major, plan, MIXED, path=path) == []
    pairs = {(a, b) for a, b in overlap_pairs(plan) if a in planned(plan) and b in MIXED}
    assert pairs, (planned(plan), plan.get("overlaps"))
    assert all(a.startswith("PHYS ") for a, _ in pairs), pairs
