"""AC-7: the real data file has exactly the section 1 additions."""
import json

import pytest

from advisor.planner import load_catalog
from real_catalog import cs_data
from sc_helpers import (DESCRIPTIONS, REAL_PATH, REAL_RECOMMENDED, REAL_STARTING_POINTS,
                        real_data)

RAW = real_data()
DESCS = json.loads(DESCRIPTIONS.read_text(encoding="utf-8"))


def test_ac7_recommended_is_exactly_the_five_courses():
    got = {cid: c["recommended"] for cid, c in RAW["courses"].items() if "recommended" in c}
    assert got == REAL_RECOMMENDED


def test_ac7_starting_point_is_exactly_the_spec_one():
    assert RAW["degree"]["starting_points"] == REAL_STARTING_POINTS
    assert load_catalog(REAL_PATH).starting_points == REAL_STARTING_POINTS


@pytest.mark.parametrize("cid", sorted(REAL_RECOMMENDED))
def test_ac7_recommended_courses_are_named_in_the_catalog_text(cid):
    groups = RAW["courses"][cid].get("recommended", [])
    assert groups
    for group in groups:
        for named in group:
            assert named in DESCS[cid]["description"], (cid, named)


def test_ac7_no_other_new_keys():
    # Structural check only; the tester cannot compare with the file's previous revision.
    assert set(RAW["degree"]) == {"name", "requirements", "starting_points",
                                  # specs/major-choice.md, section 1
                                  "id", "short", "title", "audience", "adviser", "advising",
                                  "examples"}
    known = {"title", "credits", "prereqs", "offered", "offered_verified", "gen_ed",
             "source", "notes", "recommended",
             "overlaps",  # specs/planner-major-rules.md, section 6
             "counts_as", "min_credits"}  # specs/econ-physics.md, section 5b
    # Only the courses CS had: specs/hcde-data.md adds others, with fields such as `majors_only`.
    old = cs_data()["courses"]
    assert {k for c in old.values() for k in c} <= known
    assert len(old) == 103
