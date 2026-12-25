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
from test_oc_unchanged import MAJORS, RECORDED, differences, has_completed_honors, real


def old_overlaps():
    out = {}
    for name in git_files("data/courses"):
        for cid, course in json.loads(git_show(name)).items():
            out[cid] = course.get("overlaps", [])
    return out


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
    no_honors = [(i, request) for i, request, _, _ in changed if not has_completed_honors(request)]
    assert not no_honors, (f"{len(no_honors)} requests without a completed honors course differ",
                           no_honors[:5])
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
