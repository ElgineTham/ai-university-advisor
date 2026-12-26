"""AC-22 of specs/math-chem-bio.md: HCDE, Economics and Physics plans are identical to before; CS
too, except for students who completed MATH 134, 135 or 136.

"Before" is commit 4bb5066:
- Economics and Physics: 200 requests each, recorded with that commit's code and data
  (mcb_record.py, mcb_recorded.json.gz).
- A request with CHEM 143 or 145 completed may differ if the answer without their new `counts_as`
  is the recorded one (AC-26).
- CS and HCDE: the requests of tests/own_courses. Those without a completed honors course are
  compared with that recording; those with one with the answers of 4bb5066 (mcb_recorded.json.gz),
  because econ-physics.md changed them after the older recording."""
import gzip
import json
import warnings
from functools import lru_cache
from pathlib import Path

import pytest

from advisor.catalog_files import read_catalog
from advisor.planner import parse_catalog

from mcb_record import completed_honors
from oc_record import answer, digest
from test_oc_unchanged import RECORDED, has_completed_chem_label, without_chem_labels
from mcb_helpers import all_courses, ep

HERE = Path(__file__).resolve().parent
MCB = json.loads(gzip.decompress((HERE / "mcb_recorded.json.gz").read_bytes()))
MATH_HONORS = {"MATH 134", "MATH 135", "MATH 136"}


@lru_cache(maxsize=None)
def catalog(major):
    return parse_catalog(read_catalog(ep.PATHS_BY_MAJOR[major]))


@lru_cache(maxsize=None)
def answers(major):
    """[(request, expected sha256, the full old answer or None, the answer now)]."""
    if major in ("econ", "physics"):
        rec = MCB["new"][major]
        expected = list(zip(rec["requests"], rec["sha256"],
                            (rec["full"].get(str(i)) for i in range(len(rec["requests"])))))
    else:
        rec, expected = RECORDED[major], []
        for i, (request, sha) in enumerate(zip(rec["requests"], rec["sha256"], strict=True)):
            if completed_honors(request):
                expected.append((request, MCB["honors"][major][str(i)], None))
            else:
                expected.append((request, sha, rec["full"].get(str(i))))
    return [(request, sha, full, answer(catalog(major), request))
            for request, sha, full in expected]


def may_differ(major, request):
    return major == "cs" and bool(completed_honors(request) & MATH_HONORS)


@lru_cache(maxsize=None)
def unlabelled(major):
    """The real catalog without the `counts_as` of CHEM 143 and 145."""
    return parse_catalog(without_chem_labels(read_catalog(ep.PATHS_BY_MAJOR[major])))


def chem_label_explains(major, row):
    request, sha, _, _ = row
    return has_completed_chem_label(request) and digest(answer(unlabelled(major), request)) == sha


def check(major, rows):
    bad = [r for r in rows if digest(r[3]) != r[1]]
    explained = [r for r in bad if chem_label_explains(major, r)]
    if explained:
        print(f"\nAC-22 {major}: {len(explained)} answers differ because of CHEM 143/145")
    bad = [r for r in bad if r not in explained]
    if not bad:
        return
    request, _, full, actual = next((b for b in bad if b[2] is not None), bad[0])
    listing = "\n".join(f"  {json.dumps(b[0])}" for b in bad)
    print(f"\nAC-22 {major}: {len(bad)} of {len(rows)} answers differ\n{listing}")
    pytest.fail(f"AC-22 {major}: {len(bad)} of {len(rows)} answers differ (all requests printed)."
                f"\nrequest: {json.dumps(request)}\nbefore: {full or '(only its hash)'}\n"
                f"after:  {actual}", pytrace=False)


# hcde isn't in the smoke set: econ_physics' recorded HCDE plans are, and it must stay under 30 s
@pytest.mark.parametrize("major", [pytest.param("econ", marks=pytest.mark.smoke),
                                   pytest.param("physics", marks=pytest.mark.smoke), "hcde"])
def test_ac22_identical_answers(major):
    check(major, answers(major))


@pytest.mark.smoke
def test_ac22_cs_identical_without_completed_honors_calculus():
    check("cs", [r for r in answers("cs") if not may_differ("cs", r[0])])


def test_ac22_cs_honors_calculus_differences_are_listed():
    rows = [r for r in answers("cs") if may_differ("cs", r[0])]
    changed = [r for r in rows if digest(r[3]) != r[1]]
    print(f"\nAC-22 cs: {len(changed)} of {len(rows)} answers with completed MATH 134-136 differ")
    warnings.warn(f"AC-22 cs: {len(changed)} of {len(rows)} answers with completed MATH 134, 135 "
                  "or 136 differ from 4bb5066")
    # an error stays the same error
    for request, sha, _, actual in changed:
        out = json.loads(actual)
        if out.get("error") == "InputError":
            pytest.fail(f"an input error changed: {request}: {actual}")


def test_ac22_cs_plans_with_a_complete_honors_sequence():
    """"A complete honors sequence has no MATH 124, 125, 126 or 208, unless another course's
    prerequisite names only MATH 208 (listed if so)." Every recorded request with all three."""
    courses = all_courses()
    bad, listed, seen = [], set(), 0
    for request, _, _, actual in answers("cs"):
        if not MATH_HONORS <= completed_honors(request):
            continue
        plan = json.loads(actual).get("plan")
        if plan is None:
            continue
        seen += 1
        done = {" ".join(c.split()).upper() for c in request["completed"]}
        ids = {c for q in plan["quarters"] for c in q["courses"]}
        regular = ids & {"MATH 124", "MATH 125", "MATH 126"}
        asked = sorted(c for c in ids for g in courses[c]["prereqs"]
                       if "MATH 208" in g and not set(g) & (ids - {"MATH 208"} | done))
        if regular or ("MATH 208" in ids and not asked):
            bad.append((request, sorted(regular | ids & {"MATH 208"})))
        elif "MATH 208" in ids:
            listed |= set(asked)
    if listed:
        warnings.warn(f"AC-22: MATH 208 is still planned for honors students because these name "
                      f"only it: {sorted(listed)}")
    assert not bad, (len(bad), bad[:5])
    assert seen or not any(MATH_HONORS <= completed_honors(r[0]) for r in answers("cs")), (
        "no plan to check")


@pytest.mark.parametrize("major", ["econ", "physics"])
def test_ac22_the_recording_is_not_trivial(major):
    rec = MCB["new"][major]
    assert MCB["commit"] == "4bb5066"
    assert len(rec["requests"]) == len(rec["sha256"]) == 200
    assert len({json.dumps(r, sort_keys=True) for r in rec["requests"]}) == 200
    assert rec["kinds"]["plan"] >= 100 and rec["kinds"]["InfeasiblePlanError"] >= 20
    for i, text in rec["full"].items():
        assert digest(text) == rec["sha256"][int(i)]


def test_ac22_the_honors_recording_covers_every_honors_request():
    for major in ("cs", "hcde"):
        wanted = {str(i) for i, r in enumerate(RECORDED[major]["requests"]) if completed_honors(r)}
        assert set(MCB["honors"][major]) == wanted and len(wanted) > 100


# ---------------------------------------------------------------- AC-26: CS and HCDE

@pytest.mark.parametrize("major", ["cs", "hcde"])
def test_ac26_every_difference_from_before_is_listed_and_explained_by_the_label(major):
    """Every recorded request with CHEM 143 or 145 completed. CS students who also completed MATH
    134-136 may differ for that reason (AC-22), so for them only the label's own effect is taken."""
    rows = [r for r in answers(major) if has_completed_chem_label(r[0])]
    assert len(rows) >= 200, len(rows)
    changed = [r for r in rows if digest(r[3]) != r[1]]
    by_label = [r for r in rows if r[3] != answer(unlabelled(major), r[0])]
    unexplained = [r[0] for r in changed
                   if not chem_label_explains(major, r) and not may_differ(major, r[0])]
    listing = "\n".join(f"  {json.dumps(r[0])}" for r in changed)
    print(f"\nAC-26 {major}: {len(changed)} of {len(rows)} answers with CHEM 143/145 differ from "
          f"before, {len(by_label)} because of the label\n{listing}")
    warnings.warn(f"AC-26 {major}: {len(changed)} of {len(rows)} answers with CHEM 143 or 145 "
                  f"differ from before; {len(by_label)} are changed by the label (listed with -s)")
    assert not unexplained, (len(unexplained), unexplained[:5])
    if major == "hcde":  # HCDE requires CHEM 142, so the label must show
        assert by_label
    for request, _, _, actual in by_label:
        plan = json.loads(actual).get("plan")
        if plan is None:
            continue
        ids = {c for q in plan["quarters"] for c in q["courses"]}
        assert "CHEM 142" not in ids, request

