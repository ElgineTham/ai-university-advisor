"""AC-1, AC-2, AC-5 and the data-file rules of section 1, on the real files."""
import hashlib
import json
import re

import pytest

from advisor.catalog_files import read_catalog
from real_catalog import (COURSES_DIR, REAL_PATH, REPORT_PATH, ROOT, before_math_sequence,
                          cs_course_ids, cs_data, real_data, real_files)

# Both values come from specs/split-course-data.md and describe the OLD data file:
# the SHA-256 from AC-1, the indent (spaces per level) from section 1.
OLD_SHA256 = "28d32a78241022dcde1849a82a0c32559f0b1f304ee7e5c63689c8546b173f11"
OLD_INDENT = 1


def department(course_id):
    return course_id.rsplit(" ", 1)[0]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def course_files():
    return sorted(COURSES_DIR.glob("*.json"))


# ---------------------------------------------------------------- AC-1

def test_ac1_read_catalog_equals_old_file_exactly():
    # specs/hcde-data.md adds courses; the 103 that CS had are what must equal the old file.
    data = cs_data()
    # specs/planner-major-rules.md AC-21 added `overlaps`; everything else is the old data.
    for course in data["courses"].values():
        course.pop("overlaps", None)
        course.pop("counts_as", None)  # econ-physics.md 5b
        course.pop("min_credits", None)
    # specs/major-choice.md section 1 adds these to `degree`.
    for key in ("id", "short", "title", "audience", "adviser", "advising", "examples"):
        data["degree"].pop(key)
    data["gen_ed"].pop("foreign_language")  # specs/econ-physics.md section 5
    # specs/math-chem-bio.md: CS's mathematics requirement is now a sequence
    data["degree"]["requirements"] = before_math_sequence(data["degree"]["requirements"])
    text =json.dumps(data, ensure_ascii=False)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == OLD_SHA256


def test_ac1_relative_path_from_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert json.dumps(read_catalog("data/degrees/cs.json")) == json.dumps(real_data())


def test_ac1_top_level_keys_and_course_order():
    data = real_data()
    assert list(data) == ["source", "degree", "courses", "gen_ed"]
    assert list(data["courses"]) == sorted(data["courses"])


# ---------------------------------------------------------------- AC-2 and section 1

def test_ac2_degree_file_has_no_courses():
    degree = load(REAL_PATH)
    assert list(degree) == ["source", "degree", "gen_ed"]
    merged = real_data()
    assert {k: merged[k] for k in degree} == degree


def test_ac2_eleven_department_files_and_103_courses():
    old = set(cs_course_ids())
    assert len(old) == 103
    files = [f for f in course_files() if old & set(load(f))]
    assert len(files) == 11, [f.name for f in files]
    assert sum(len(old & set(load(f))) for f in files) == 103
    assert len(real_data()["courses"]) == sum(len(load(f)) for f in course_files())


def test_ac2_each_course_in_exactly_one_file_and_the_right_one():
    seen = {}
    for f in course_files():
        content = load(f)
        assert isinstance(content, dict) and content, f.name
        for cid, course in content.items():
            assert re.fullmatch(r"[A-Z]+( [A-Z]+)* \d{3}", cid), (f.name, cid)
            assert f.name == department(cid).lower().replace(" ", "_") + ".json", (f.name, cid)
            assert cid not in seen, (cid, f.name, seen[cid][0])
            seen[cid] = (f.name, course)
    merged = real_data()["courses"]
    assert set(seen) == set(merged)
    assert {cid: c for cid, (_, c) in seen.items()} == merged


def test_ac2_ids_are_sorted_in_each_file():
    for f in course_files():
        assert list(load(f)) == sorted(load(f)), f.name


def test_ac2_courses_folder_holds_only_the_department_files():
    names = sorted(p.name for p in COURSES_DIR.iterdir() if not p.name.startswith("."))
    assert names == [f.name for f in course_files()]


def test_section1_files_are_utf8_and_end_with_a_newline():
    old = set(cs_course_ids())
    # The degree file and the 11 files of the old courses; HCDE's new files are checked too.
    assert len([f for f in real_files()[1:] if old & set(load(f))]) == 11
    assert real_files() == [REAL_PATH, *course_files()]
    for f in real_files():
        raw = f.read_bytes()
        raw.decode("utf-8")
        assert not raw.startswith(b"\xef\xbb\xbf"), f.name
        assert raw.endswith(b"\n") and not raw.endswith(b"\n\n"), f.name


def test_section1_files_are_indented_like_the_old_one():
    for f in real_files():
        second = f.read_text(encoding="utf-8").split("\n")[1]
        assert len(second) - len(second.lstrip(" ")) == OLD_INDENT, (f.name, OLD_INDENT)


def test_section1_report_moved_with_file_names_updated():
    assert REPORT_PATH.is_file()
    assert "uw_cs_bs" not in REPORT_PATH.read_text(encoding="utf-8")


# ---------------------------------------------------------------- AC-5

def test_ac5_old_files_are_gone():
    assert not (ROOT / "data" / "uw_cs_bs.json").exists()
    assert not (ROOT / "data" / "uw_cs_bs.verification.md").exists()


def test_ac5_nothing_in_src_refers_to_the_old_file():
    checked, offenders = 0, []
    for path in sorted((ROOT / "src").rglob("*")):
        parts = path.relative_to(ROOT).parts
        if not path.is_file() or "__pycache__" in parts or any(p.endswith(".egg-info") for p in parts):
            continue
        checked += 1
        if b"uw_cs_bs" in path.read_bytes():
            offenders.append("/".join(parts))  # names only, never file contents
    assert checked > 0
    if offenders:
        pytest.fail(f"files in src/ that still name the old catalog: {offenders}")
