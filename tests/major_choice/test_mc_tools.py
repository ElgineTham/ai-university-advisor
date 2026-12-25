"""Section 3: make_plan, the draft note and get_unlocks (AC-6, 8, 12, 24)."""
import copy
import json
from pathlib import Path

import pytest

from advisor.planner import load_catalog
from advisor.tools import Toolbox

from hcde_helpers import cs_ids, hcde_ids
from mc_helpers import (CS_PATH, HCDE_PATH, INPUTS, LANGUAGE_NOTE, PLAN_INPUT, client, course,
                        draft_note, mini, recorded, write)
from mr_helpers import major_data

RECORDED_PLANS = json.loads(
    (Path(__file__).resolve().parents[1] / "major_rules" / "old_cs_plans.json")
    .read_text(encoding="utf-8"))
UNLOCKS = recorded("before_unlocks.json")


def courses_added_since():
    """specs/econ-physics.md adds courses, which show up in unlock lists. UNLOCKS has every course
    as of then, so anything not in it is one of the new majors' courses."""
    now = set()
    for path in sorted((CS_PATH.parents[1] / "courses").glob("*.json")):
        now |= set(json.loads(path.read_text(encoding="utf-8")))
    return now - set(UNLOCKS)


ADDED = courses_added_since()


@pytest.fixture(scope="module")
def boxes():
    return {"cs": Toolbox(catalog_path=CS_PATH), "hcde": Toolbox(catalog_path=HCDE_PATH)}


def run(box, name, inp):
    before = copy.deepcopy(inp)
    res = box.run(name, inp)
    assert inp == before
    return res


def ok(box, name, inp):
    res = run(box, name, inp)
    assert res.ok is True, res.content
    return res.content


# ---------------------------------------------------------------- make_plan and the major

@pytest.mark.parametrize("mid,other", [("cs", "hcde"), ("hcde", "cs")])
@pytest.mark.parametrize("field", ["major", "degree", "catalog_path"])
def test_contract_make_plan_refuses_a_major_field(boxes, mid, other, field):
    for value in (other, mid, None):
        res = run(boxes[mid], "make_plan", dict(INPUTS[mid], **{field: value}))
        assert res.ok is False, res.content
        assert res.content["error"] == "invalid_input"
        assert set(res.content) == {"error", "message"}


@pytest.mark.parametrize("mid", ["cs", "hcde"])
def test_contract_make_plan_schema_has_no_major(boxes, mid):
    (schema,) = [s for s in boxes[mid].schemas() if s["name"] == "make_plan"]
    assert schema["input_schema"]["additionalProperties"] is False
    assert not {"major", "degree"} & set(schema["input_schema"]["properties"])


def test_contract_make_plan_uses_its_own_major(boxes):
    cs = ok(boxes["cs"], "make_plan", dict(PLAN_INPUT))["plan"]
    hcde = ok(boxes["hcde"], "make_plan", dict(INPUTS["hcde"]))["plan"]
    assert cs["degree_name"] == load_catalog(CS_PATH).degree_name
    assert hcde["degree_name"] == load_catalog(HCDE_PATH).degree_name
    assert hcde["degree_name"] != cs["degree_name"]
    courses = lambda p: {c for q in p["quarters"] for c in q["courses"]}
    assert "HCDE 302" in courses(hcde) and "CSE 332" in courses(cs)
    assert not {c for c in courses(cs) if c.startswith("HCDE")}
    assert courses(hcde) <= hcde_ids() and courses(cs) <= cs_ids()


# ---------------------------------------------------------------- AC-12

def test_ac12_cs_plans_through_the_two_major_app():
    c = client()
    bad = []
    for entry in RECORDED_PLANS:
        r = c.post("/plan", json=dict(entry["input"], major="cs"))
        assert r.status_code == 200, (entry["input"], r.text)
        body = r.json()
        got = ({"plan": body["plan"]} if body["feasible"] else
               {"infeasible": [body["message"], body["unscheduled"], body["unscheduled_slots"]]})
        if got != entry["planner"]:
            bad.append(entry["input"])
    assert len(RECORDED_PLANS) == 400
    assert not bad, f"{len(bad)} of 400 differ, first: {bad[0]}"


def test_ac12_ac8_cs_tool_results_are_todays_and_have_no_draft_note(boxes):
    with_tool = [e for e in RECORDED_PLANS if "tool" in e]
    assert len(with_tool) == 80
    bad = []
    for entry in with_tool:
        res = run(boxes["cs"], "make_plan", copy.deepcopy(entry["tool_input"]))
        got = json.loads(json.dumps({"ok": res.ok, "content": res.content}))
        # specs/econ-physics.md section 5: CS results with a plan now have the language note.
        content = got["content"]
        has_plan = bool(content.get("plan")) or any(
            o.get("plan") for o in content.get("options", []))
        if "notes" in content:
            assert content["notes"].count(LANGUAGE_NOTE) == int(has_plan), entry["tool_input"]
            content["notes"] = [n for n in content["notes"] if n != LANGUAGE_NOTE]
        if got != entry["tool"]:
            bad.append(entry["tool_input"])
        assert "draft" not in json.dumps(res.content.get("notes", []))
    assert not bad, f"{len(bad)} of 80 differ, first: {bad[0]}"


# ---------------------------------------------------------------- AC-8

HCDE_INPUTS = [
    dict(INPUTS["hcde"]),
    dict(INPUTS["hcde"], max_credits=20),
    dict(INPUTS["hcde"], include_summer=True),
    dict(INPUTS["hcde"], max_credits=15),
    dict(INPUTS["hcde"], max_credits=12),
    dict(INPUTS["hcde"], max_credits=10),
    dict(INPUTS["hcde"], graduate_by="SP2029", max_credits=15),
    dict(INPUTS["hcde"], graduate_by="AU2029", max_credits=16),
]


def test_ac8_every_hcde_result_with_a_plan_has_the_draft_note(boxes):
    direct, options = 0, 0
    for inp in HCDE_INPUTS:
        content = ok(boxes["hcde"], "make_plan", copy.deepcopy(inp))
        has_plan = bool(content.get("plan"))
        has_option_plan = any(o.get("plan") for o in content.get("options", []))
        direct += has_plan
        options += has_option_plan and not has_plan
        if has_plan or has_option_plan:
            assert content["notes"].count(draft_note("HCDE")) == 1, (inp, content["notes"])
    assert direct and options, "the inputs no longer cover both a plan and option plans"


def one_course(**degree):
    return mini({"A 101": course(), "B 101": course(), "C 101": course()},
                required=["A 101", "B 101", "C 101"], **degree)


SHORT = {"start": "AU2026", "graduate_by": "SP2027", "total_credits_earned": None}


@pytest.mark.parametrize("draft", [True, False])
def test_ac8_the_note_follows_draft_and_uses_short(tmp_path, draft):
    box = Toolbox(catalog_path=write(tmp_path, one_course(short="ZZ", draft=draft)))
    fits = ok(box, "make_plan", dict(SHORT, max_credits=15))
    assert fits["feasible"] is True
    assert fits["notes"].count(draft_note("ZZ")) == (1 if draft else 0)
    tight = ok(box, "make_plan", dict(SHORT, graduate_by="WI2027", max_credits=5))
    assert tight["feasible"] is False and any(o["plan"] for o in tight["options"]), tight
    assert tight["notes"].count(draft_note("ZZ")) == (1 if draft else 0)
    if not draft:
        assert "draft" not in json.dumps(fits["notes"] + tight["notes"])


# ---------------------------------------------------------------- AC-6 and get_unlocks

def unlock_ids(content):
    return [u["id"] for u in content["unlocks"]]


def note(n, short):
    what = "1 other course that isn't" if n == 1 else f"{n} other courses that aren't"
    return (f"Say in one sentence that it also unlocks {what} part of the {short} degree, "
            "naming at most three.")


def test_ac6_math_126_for_cs(boxes):
    content = ok(boxes["cs"], "get_unlocks", {"course_id": "MATH 126"})
    full, used = UNLOCKS["MATH 126"], cs_ids()
    rest = sorted(set(full) - used)
    assert unlock_ids(content) == sorted(set(full) & used)
    # The new majors' courses are never CS courses; they are listed and counted with the others.
    others = content["other_unlocks"]
    assert sorted(set(others) - ADDED) == rest
    assert rest and "E E 215" in full
    assert sorted(set(unlock_ids(content) + others) - ADDED) == sorted(full)
    assert content["note"] == note(len(others), "CS")


@pytest.mark.parametrize("mid,short,used", [("cs", "CS", cs_ids), ("hcde", "HCDE", hcde_ids)])
def test_ac6_every_course_splits_todays_list(boxes, mid, short, used):
    used, bad = used(), []
    for cid, full in UNLOCKS.items():
        content = ok(boxes[mid], "get_unlocks", {"course_id": cid})
        rest = sorted(set(full) - used)
        others = content.get("other_unlocks", [])
        got = (unlock_ids(content), sorted(set(others) - ADDED), content.get("note"))
        want = (sorted(set(full) & used), rest, note(len(others), short) if others else None)
        if got != want:
            bad.append((cid, want, got))
    assert not bad, f"{len(bad)} differ, first: {bad[0]}"


def test_ac6_the_course_page_still_lists_everything():
    c = client()
    for cid in ("MATH 126", "CSE 143", "CSE 332"):
        got = c.get(f"/courses/{cid}").json()["unlocks"]
        ids = {u if isinstance(u, str) else u["id"] for u in got}
        assert sorted(ids - ADDED) == sorted(UNLOCKS[cid])


def unlock_box(tmp_path, unused, **degree):
    courses = {"A 100": course(), "R 100": course([["A 100"]])}
    for i in range(unused):
        courses[f"U 10{i}"] = course([["A 100"]])
    return Toolbox(catalog_path=write(tmp_path, mini(courses, required=["R 100"], **degree)))


def test_ac24_no_other_unlocks_no_note(tmp_path):
    content = ok(unlock_box(tmp_path, 0), "get_unlocks", {"course_id": "A 100"})
    assert unlock_ids(content) == ["R 100"]
    # AMBIGUITY: the spec doesn't say if the key is left out or an empty list.
    assert content.get("other_unlocks", []) == []
    assert "note" not in content


@pytest.mark.parametrize("unused", [1, 2, 4])
def test_ac24_singular_and_plural(tmp_path, unused):
    content = ok(unlock_box(tmp_path, unused, short="ZZ"), "get_unlocks", {"course_id": "A 100"})
    assert unlock_ids(content) == ["R 100"]
    assert content["other_unlocks"] == [f"U 10{i}" for i in range(unused)]
    assert content["note"] == note(unused, "ZZ")
    if unused == 1:
        assert content["note"] == ("Say in one sentence that it also unlocks 1 other course that "
                                   "isn't part of the ZZ degree, naming at most three.")


def test_ac6_used_includes_admission_starting_points_and_prerequisites(tmp_path):
    data = major_data(courses={
        "PRE 101": course(), "PRE 102": course([["PRE 101"]]), "PRE 103": course([["PRE 102"]]),
        "MAJ 301": course([["DEEP 101"]], majors_only=["hcde"]), "DEEP 101": course([["PRE 101"]]),
        "NOT 101": course([["PRE 101"]])})
    box = Toolbox(catalog_path=write(tmp_path, data))
    content = ok(box, "get_unlocks", {"course_id": "PRE 101"})
    assert unlock_ids(content) == ["DEEP 101", "PRE 102"]
    assert content["other_unlocks"] == ["NOT 101"]

    courses = {"S 100": course(), "DONE 100": course([["S 100"]]),
               "OPT 100": course([["S 100"]]), "OPT 200": course([["OPT 100"]]),
               "NOT 100": course([["S 100"]])}
    data = mini(courses, required=["OPT 100", "OPT 200"], starting_points=[{
        "id": "p", "question": "Where?", "default": "OPT 100",
        "options": [{"course": "OPT 100", "label": "New", "done_by": ["DONE 100"]},
                    {"course": "OPT 200", "label": "Some", "done_by": []}]}])
    box = Toolbox(catalog_path=write(tmp_path, data, "sp.json"))
    content = ok(box, "get_unlocks", {"course_id": "S 100"})
    assert unlock_ids(content) == ["DONE 100", "OPT 100"]
    assert content["other_unlocks"] == ["NOT 100"]
