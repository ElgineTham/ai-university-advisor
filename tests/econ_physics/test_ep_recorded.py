"""AC-24: the CS and HCDE requests recorded for specs/own-courses.md (tests/own_courses/) give the
same plans. A difference is allowed only for a request with a completed honors course (section 5b,
AC-39) and only if a newly added overlap or course field causes it; each is listed."""
import copy
import json
import warnings

import pytest

from advisor.planner import parse_catalog

from ep_helpers import git_files, git_show
from oc_record import answer
from test_oc_unchanged import (MAJORS, RECORDED, differences, has_completed_chem_label,
                               has_completed_honors, real)


def old_overlaps():
    out = {}
    for name in git_files("data/courses"):
        for cid, course in json.loads(git_show(name)).items():
            out[cid] = course.get("overlaps", [])
    return out


def completed_math_honors(request):
    done = request.get("completed")
    return isinstance(done, list) and any(
        isinstance(c, str) and " ".join(c.split()).upper() in ("MATH 134", "MATH 135", "MATH 136")
        for c in done)


def without_new_overlaps(content):
    """The same data with the overlaps as they were: old courses get their old list, and new
    courses no longer name an old one."""
    before = old_overlaps()
    content = copy.deepcopy(content)
    for cid, course in content["courses"].items():
        course.pop("counts_as", None)  # section 5b, also an allowed cause
        course.pop("min_credits", None)
        kept = before[cid] if cid in before else [
            o for o in course.get("overlaps", []) if o not in before]
        if kept:
            course["overlaps"] = list(kept)
        else:
            course.pop("overlaps", None)
    return content


@pytest.mark.smoke
@pytest.mark.parametrize("major", MAJORS)
def test_ac24_recorded_requests_give_the_same_plans(major):
    content = json.loads(real(major))
    changed = differences(major, content)
    if not changed:
        return
    # CHEM 143 and 145 have `counts_as` too (specs/math-chem-bio.md); what differs must still be
    # explained below
    no_honors = [(i, request) for i, request, _, _ in changed
                 if not (has_completed_honors(request) or has_completed_chem_label(request))]
    assert not no_honors, (f"{len(no_honors)} requests without a completed honors course differ",
                           no_honors[:5])
    # specs/math-chem-bio.md AC-22: CS plans of students with completed MATH 134-136 may differ
    if major == "cs":
        changed = [c for c in changed if not completed_math_honors(c[1])]
        if not changed:
            return
    catalog = parse_catalog(without_new_overlaps(content))
    recorded = RECORDED[major]
    from oc_record import digest

    unexplained = [(i, request) for i, request, _, _ in changed
                   if digest(answer(catalog, request)) != recorded["sha256"][i]]
    listing = "\n".join(f"  {i}: {json.dumps(request)}" for i, request, _, _ in changed)
    print(f"\nAC-24 {major}: {len(changed)} of {len(recorded['requests'])} answers differ\n{listing}")
    warnings.warn(f"AC-24 {major}: {len(changed)} recorded answers differ (listed with -s)")
    assert not unexplained, (f"{len(unexplained)} differences are not caused by a new overlap",
                             unexplained[:5])
