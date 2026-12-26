"""The CS major stays the same: AC-20, AC-21, and get_course on the real catalog.

AC-21: "before" is the real catalog with `overlaps` stripped, pinned to the SHA-256 of the catalog
before this change. specs/hcde-data.md adds courses to the same folder, so both the hash and the
list of overlaps look only at the 103 courses CS had.

AC-20: old_cs_plans.json was recorded from the planner and tool as they were before this change:
400 requests in which no two completed or planned courses overlap."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.planner import InfeasiblePlanError, load_catalog, make_plan
from advisor.tools import Toolbox
from mc_helpers import LANGUAGE_NOTE
from mr_helpers import CALCULUS_PAIRS, OVERLAP_PAIRS, real_overlaps
from real_catalog import REAL_PATH, before_math_sequence, cs_course_ids, cs_data

REAL_OVERLAPS = real_overlaps()
# The same value as OLD_SHA256 in tests/catalog_files/test_cf_real_data.py.
OLD_SHA256 = "28d32a78241022dcde1849a82a0c32559f0b1f304ee7e5c63689c8546b173f11"


def stripped():
    content = cs_data()
    for course in content["courses"].values():
        course.pop("overlaps", None)
        course.pop("counts_as", None)  # econ-physics.md 5b
        course.pop("min_credits", None)
    # specs/major-choice.md section 1 adds these to `degree`.
    for key in ("id", "short", "title", "audience", "adviser", "advising", "examples"):
        content["degree"].pop(key)
    content["gen_ed"].pop("foreign_language")  # specs/econ-physics.md section 5
    # specs/math-chem-bio.md section 4: the mathematics requirement is a sequence now
    content["degree"]["requirements"] = before_math_sequence(content["degree"]["requirements"])
    return content


def test_ac21_data_without_overlaps_is_the_old_data():
    text = json.dumps(stripped(), ensure_ascii=False)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == OLD_SHA256


def test_ac21_overlaps_is_exactly_the_20_pairs_on_both_courses():
    """Among the 103: the 20 pairs, and the 2 calculus pairs of specs/hcde-data.md."""
    assert len(OVERLAP_PAIRS) == len({frozenset(p) for p in OVERLAP_PAIRS}) == 20
    assert len({frozenset(p) for p in OVERLAP_PAIRS + CALCULUS_PAIRS}) == 22
    courses = cs_data()["courses"]
    assert all(len(v.get("overlaps", [])) == len(set(v.get("overlaps", [])))
               for v in courses.values())
    got = {cid: sorted(o for o in v.get("overlaps", []) if o in courses)
           for cid, v in courses.items()}
    assert {k: v for k, v in got.items() if v} == REAL_OVERLAPS


RECORDED = json.loads((Path(__file__).parent / "old_cs_plans.json").read_text(encoding="utf-8"))
WITH_TOOL = [e for e in RECORDED if "tool" in e]


def as_json(value):
    return json.loads(json.dumps(value))


def check(mismatches, total):
    """Report how many differ, and the first one in full."""
    if mismatches:
        kw, expected, actual = mismatches[0]
        pytest.fail(f"{len(mismatches)} of {total} differ. First input: {json.dumps(kw)}\n"
                    f"expected: {json.dumps(expected)}\nactual:   {json.dumps(actual)}")


def test_ac20_the_recording_is_complete():
    assert len(RECORDED) == 400
    assert len(WITH_TOOL) == 80
    assert sum("plan" in e["planner"] for e in RECORDED) >= 150
    assert sum("infeasible" in e["planner"] for e in RECORDED) >= 150


def test_ac20_planner_results_are_unchanged():
    catalog = load_catalog(REAL_PATH)
    bad = []
    for entry in RECORDED:
        kw = entry["input"]
        try:
            got = {"plan": make_plan(catalog, **copy.deepcopy(kw)).to_dict()}
        except InfeasiblePlanError as e:
            got = {"infeasible": [str(e), list(e.unscheduled), list(e.unscheduled_slots)]}
        if as_json(got) != entry["planner"]:
            bad.append((kw, entry["planner"], as_json(got)))
    check(bad, len(RECORDED))


def test_ac20_api_results_are_unchanged():
    client = TestClient(create_app(REAL_PATH))
    bad = []
    for entry in RECORDED:
        kw, expected = entry["input"], entry["planner"]
        response = client.post("/plan", json=kw)
        assert response.status_code == 200, (kw, response.text)
        body = response.json()
        if body["feasible"]:
            got = {"plan": body["plan"]}
        else:
            got = {"infeasible": [body["message"], body["unscheduled"], body["unscheduled_slots"]]}
        if got != expected:
            bad.append((kw, expected, got))
    check(bad, len(RECORDED))


def test_ac20_tool_results_are_unchanged():
    box = Toolbox()
    bad = []
    for entry in WITH_TOOL:
        kw = entry["tool_input"]
        result = box.run("make_plan", copy.deepcopy(kw))
        got = {"ok": result.ok, "content": as_json(result.content)}
        # specs/econ-physics.md section 5: CS results with a plan now have the language note.
        content = got["content"]
        has_plan = bool(content.get("plan")) or any(
            o.get("plan") for o in content.get("options", []))
        if "notes" in content:
            assert content["notes"].count(LANGUAGE_NOTE) == int(has_plan), kw
            content["notes"] = [n for n in content["notes"] if n != LANGUAGE_NOTE]
        if got != entry["tool"]:
            bad.append((kw, entry["tool"], got))
    check(bad, len(WITH_TOOL))


@pytest.mark.parametrize("cid", sorted(REAL_OVERLAPS))
def test_contract_get_course_on_real_catalog(cid):
    res = Toolbox().run("get_course", {"course_id": cid})
    assert res.ok is True
    old = set(cs_course_ids())
    assert [o for o in res.content["overlaps"] if o in old] == REAL_OVERLAPS[cid]
    assert res.content["overlaps"] == sorted(set(res.content["overlaps"]))
