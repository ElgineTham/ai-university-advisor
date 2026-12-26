"""AC-28 .. AC-32: real data under data/ (fake embedder, temp db and manifest)."""
import json
import re
from urllib.parse import urlparse

import pytest

from advisor.knowledge.chunks import load_source
from advisor.knowledge.ingest import build_index
from real_catalog import cs_course_ids, real_data
from corpus_helpers import (REAL_CATALOG, REAL_DESC, REAL_MANIFEST, REAL_SOURCES,
                            REAL_VERIFICATION, fake_embed)

REQUIRED = ["allen-degree-requirements.md", "allen-admissions.md",
            "allen-advising.md", "uw-gen-ed.md"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("real")
    manifest = base / "chunks.jsonl"
    # specs/major-choice.md: one index for all majors.
    # specs/math-chem-bio.md: seven degree files.
    degrees = [REAL_CATALOG.parent / f"{m}.json"
               for m in ("biology", "chemistry", "cs", "econ", "hcde", "math", "physics")]
    report = build_index(degrees, REAL_DESC,
                         REAL_SOURCES, base / "db", manifest,
                         embed=fake_embed, embedder_name="fake-real")
    return report, manifest


def _cards(manifest):
    rows = [json.loads(ln) for ln in manifest.read_text(encoding="utf-8").splitlines()]
    return rows, {r["id"]: r for r in rows}


def test_ac28_build_index_real(built):
    report, manifest = built
    # specs/hcde-data.md section 5: the index has only the courses its degree uses.
    rows = _cards(manifest)[0]
    assert sorted(r["course_id"] for r in rows
                  if r["type"] == "course_card" and r["degrees"] == ["cs"]) == cs_course_ids()
    assert report.course_cards == sum(r["type"] == "course_card" for r in rows)
    assert sum(r["type"] == "requirement" and r["degrees"] == ["cs"] for r in rows) == 8
    assert report.requirements > 8
    assert report.gen_ed == 7  # one per major
    assert report.prose >= 10
    assert report.sources >= 4
    assert report.total == (report.course_cards + report.requirements
                            + report.gen_ed + report.prose)
    assert len(manifest.read_text(encoding="utf-8").splitlines()) == report.total


def test_ac29_descriptions_cover_catalog():
    cat = real_data()
    desc = json.loads(REAL_DESC.read_text(encoding="utf-8"))
    assert len(cs_course_ids(cat)) == 103
    assert set(desc) == set(cat["courses"])
    for cid, entry in desc.items():
        if cid != "ECON 493":  # specs/econ-physics.md: the catalog's text has 38 characters
            assert len(entry["description"]) >= 40, cid
        assert entry["source"].startswith("https://"), cid


def test_ac29_required_sources_load_with_degrees():
    for name in REQUIRED:
        assert (REAL_SOURCES / name).is_file(), name
        doc = load_source(REAL_SOURCES / name)
        # specs/major-choice.md, section 4: uw-gen-ed.md is tagged cs too.
        # specs/econ-physics.md section 6: uw-gen-ed.md is tagged cs, econ, physics.
        # specs/math-chem-bio.md section 5: all six College majors.
        college = ["biology", "chemistry", "cs", "econ", "math", "physics"]
        want = college if name == "uw-gen-ed.md" else ["cs"]
        assert sorted(doc.degrees) == want, name


def test_ac29_source_urls_on_washington_edu():
    files = sorted(REAL_SOURCES.glob("*.md"))
    assert len(files) >= 4
    for f in files:
        host = urlparse(load_source(f).source).hostname
        assert host == "washington.edu" or host.endswith(".washington.edu"), f.name


def test_ac30_committed_manifest_is_current(built):
    _, fresh = built
    committed = REAL_MANIFEST.read_text(encoding="utf-8").splitlines()
    generated = fresh.read_text(encoding="utf-8").splitlines()
    assert len(committed) == len(generated)
    for i, (a, b) in enumerate(zip(committed, generated), 1):
        assert a == b, f"line {i} differs"


def test_ac31_spot_checks(built):
    _, manifest = built
    rows, by_id = _cards(manifest)
    t311 = by_id["cse-311-card"]["text"]
    assert ("Prerequisites (prereqs): (CSE 123 or CSE 143) and (MATH 126 or MATH 135)"
            in t311)
    assert "Offered: Autumn, Winter, Spring, Summer" in t311
    unlocks = [ln for ln in by_id["cse-123-card"]["text"].split("\n")
               if ln.startswith("Unlocks:")]
    assert len(unlocks) == 1
    assert "CSE 311" in unlocks[0][len("Unlocks:"):].strip().split(", ")
    cards = [r for r in rows if r["type"] == "course_card"]
    assert sum(r["degrees"] == ["cs"] for r in cards) == 103
    for r in cards:
        desc = [ln for ln in r["text"].split("\n") if ln.startswith("Description:")]
        assert len(desc) == 1 and desc[0][len("Description:"):].strip(), r["id"]


def is_status_cell(cell):
    """AC-32: cell begins with whole word OK, FIXED or FLAG (word boundary follows)."""
    return re.match(r"(OK|FIXED|FLAG)\b", cell.strip()) is not None


@pytest.mark.parametrize("cell,expected", [
    ("OK", True), ("OK.", True), ("OK. Live page matches", True),
    ("OK \u2014 note", True), ("FIXED: note", True), ("FLAG", True),
    ("  FLAG - x", True), ("OKAY matches", False), ("FIXEDUP", False),
    ("FLAGGED", False), ("Not OK", False), ("ok", False), ("", False),
])
def test_ac32_status_cell_rule(cell, expected):
    assert is_status_cell(cell) is expected


def test_ac32_verification_md():
    text = REAL_VERIFICATION.read_text(encoding="utf-8")
    for f in REAL_SOURCES.glob("*.md"):
        # specs/major-choice.md: the HCDE pages have their rows in sources.verification.md
        # (checked in tests/major_choice/test_mc_search.py).
        # specs/econ-physics.md: the Economics and Physics pages aren't CS pages either.
        if "cs" in load_source(f).degrees:
            assert f.name in text, f.name
    lines = text.splitlines()
    rows = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue  # separator
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if nxt.startswith("|") and re.fullmatch(r"[|\s:\-]+", nxt):
            continue  # header row
        rows.append(cells)
    assert rows, "no table rows found"
    for cells in rows:
        hits = [c for c in cells if is_status_cell(c)]
        assert len(hits) == 1, f"row needs exactly one status cell: {cells}"
    last = [ln for ln in lines if ln.strip()][-1]
    m = re.fullmatch(r"Summary: (\d+) OK, (\d+) FIXED, (\d+) FLAG", last)
    assert m
    tally = {"OK": 0, "FIXED": 0, "FLAG": 0}
    for cells in rows:
        cell = [c for c in cells if is_status_cell(c)][0]
        tally[re.match(r"(OK|FIXED|FLAG)\b", cell.strip()).group(1)] += 1
    assert (int(m.group(1)), int(m.group(2)), int(m.group(3))) == (
        tally["OK"], tally["FIXED"], tally["FLAG"])
