"""AC-5 and section 6: data/degrees/hcde.verification.md."""
import re

import pytest

pytest.register_assert_rewrite("hcde_helpers")  # readable failures from the recount
from hcde_helpers import (GEN_ED, REPORT_PATH, all_requirements, allowed_url, hcde, hcde_ids)

STATUSES = {"OK", "FIXED", "UNVERIFIABLE"}
HEADINGS = ["## Courses", "## Requirements", "## Not modeled", "## Suggested",
            "## Found in existing data", "## Corrections"]


def report():
    assert REPORT_PATH.is_file(), "the HCDE verification report does not exist"
    return REPORT_PATH.read_text(encoding="utf-8")


def section(heading):
    lines = report().splitlines()
    assert heading in [ln.strip() for ln in lines], f"missing heading {heading}"
    out, inside = [], False
    for line in lines:
        if line.strip() == heading:
            inside = True
        elif inside and line.startswith("## "):
            break
        elif inside:
            out.append(line)
    return out


def rows():
    found, header = [], False
    for line in section("## Courses"):
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if not header:
            assert cells == ["Course", "Status", "Notes", "Source"], cells
            header = True
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        assert len(cells) == 4, line
        found.append(cells)
    assert found, "the Courses table is empty"
    return found


@pytest.mark.parametrize("heading", HEADINGS)
def test_ac5_report_has_the_section(heading):
    assert any(ln.strip() for ln in section(heading)), f"{heading} is empty"


def test_ac5_exactly_one_row_for_every_course_hcde_uses():
    listed = [r[0] for r in rows()]
    wanted = hcde_ids()
    assert not sorted({c for c in listed if listed.count(c) > 1}), "duplicate rows"
    assert not sorted(wanted - set(listed)), ("missing rows", sorted(wanted - set(listed)))
    assert not sorted(set(listed) - wanted), ("extra rows", sorted(set(listed) - wanted))


def test_ac5_every_row_has_a_final_status():
    bad = {r[0]: r[1] for r in rows() if r[1] not in STATUSES}
    assert not bad, bad


def test_ac5_nothing_is_left_unchecked():
    left = [ln for ln in report().splitlines()
            if "UNCHECKED" in ln and ln.lstrip().startswith(("|", "- "))]
    assert not left, left


def test_ac5_fixed_and_unverifiable_rows_give_a_reason():
    bad = [r[0] for r in rows() if r[1] != "OK" and not r[2]]
    assert not bad, bad


def test_ac5_every_row_has_a_uw_source():
    bad = {r[0]: r[3] for r in rows() if not allowed_url(r[3])}
    assert not bad, bad


@pytest.mark.parametrize("code", sorted(GEN_ED))
def test_ac5_a_requirements_line_for_the_gen_ed_code(code):
    lines = section("## Requirements")
    assert [ln for ln in lines if ln.startswith(f"- Gen-ed {code} (")], code


def test_ac5_a_requirements_line_for_every_rule_and_path():
    lines = [ln for ln in section("## Requirements") if ln.startswith("- ")]
    # 12 rules, 3 admission paths, 8 gen-ed codes
    assert len(lines) >= len(hcde()["degree"]["requirements"]) + 3 + len(GEN_ED), len(lines)


def test_ac5_every_suggested_course_is_under_suggested():
    text = "\n".join(section("## Suggested"))
    suggested = {c for r in all_requirements(hcde()) for c in r.get("suggested", [])}
    assert suggested
    missing = sorted(c for c in suggested if c not in text)
    assert not missing, missing


def test_ac5_corrections_are_listed_or_none():
    text = "\n".join(section("## Corrections")).strip()
    assert text.startswith(("None", "- None")) or "http" in text, text[:200]
