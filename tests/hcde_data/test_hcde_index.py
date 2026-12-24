"""Section 5 of specs/hcde-data.md (and AC-15): the index has only the courses its degree uses."""
import hashlib
import json

from advisor.knowledge.ingest import build_index

VECTOR = [1.0, 0.0, 0.0]


def course(prereqs=()):
    return {"title": "T", "credits": 5, "prereqs": [list(g) for g in prereqs],
            "offered": ["AU"], "offered_verified": True, "gen_ed": [],
            "source": "https://www.washington.edu/x"}


def fake(texts):
    return [[1.0, int(hashlib.sha256(t.encode()).hexdigest()[:4], 16) / 65536, 0.0] for t in texts]


def cards(tmp_path, data):
    catalog = tmp_path / "cat.json"
    catalog.write_text(json.dumps(data), encoding="utf-8")
    descriptions = tmp_path / "desc.json"
    descriptions.write_text("{}", encoding="utf-8")
    (tmp_path / "sources").mkdir()
    manifest = tmp_path / "chunks.jsonl"
    build_index(catalog, descriptions, tmp_path / "sources", tmp_path / "db", manifest,
                embed=fake, embedder_name="fake-hcde")
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    return {r["course_id"]: r["text"] for r in rows if r["type"] == "course_card"}


def test_contract_index_has_requirements_starting_points_admission_and_all_prerequisites(tmp_path):
    names = ["REQ 101", "PRE 101", "ALT 101", "DEEP 101", "START 101", "DONE 101", "APPLY 101",
             "BEFORE 101", "OTHER 101", "NEXT 101"]
    courses = {n: course() for n in names}
    courses["REQ 101"] = course([["PRE 101", "ALT 101"]])   # every alternative is indexed
    courses["PRE 101"] = course([["DEEP 101"]])             # and prerequisites of prerequisites
    courses["APPLY 101"] = course([["BEFORE 101"]])
    courses["NEXT 101"] = course([["REQ 101"]])             # unlocked by REQ 101, but not used
    data = {
        "source": {"urls": ["https://www.washington.edu/x"], "fetched": "2026-01-01"},
        "degree": {
            "id": "made", "name": "Made Up",
            "requirements": [{"type": "all_of", "name": "Core", "courses": ["REQ 101"]}],
            "starting_points": [{"id": "s", "question": "Where?", "default": "START 101",
                                 "options": [{"course": "START 101", "label": "New",
                                              "done_by": ["DONE 101"]}]}],
            "admission": {"question": "In?", "default": "no", "paths": [
                {"id": "yes", "label": "Yes"},
                {"id": "no", "label": "No",
                 "requirements": [{"type": "all_of", "name": "Apply", "courses": ["APPLY 101"]}],
                 "starts": [{"starts": "AU", "done_by": "SP"}]}]},
        },
        "courses": dict(sorted(courses.items())),
        "gen_ed": {"slot_credits": 5, "total_credits": 5,
                   "categories": [{"code": "RSN", "name": "Reasoning", "credits": 5}]},
    }
    # START 101 has to count toward a requirement for the starting point to be valid.
    data["degree"]["requirements"].append(
        {"type": "n_of", "n": 1, "name": "Start", "courses": ["START 101"]})
    got = cards(tmp_path, data)
    assert sorted(got) == ["ALT 101", "APPLY 101", "BEFORE 101", "DEEP 101", "DONE 101",
                           "PRE 101", "REQ 101", "START 101"]
    assert not any("NEXT 101" in text for text in got.values()), "Unlocks names an unused course"
