"""AC-34: real plans checked for the two known problems of specs/own-courses.md, "Out of scope".

For every path and starting point of both majors: nothing completed, and random sets of completed
courses (fixed seed, prerequisites included): 60 by default, the spec's 300 with EP_FULL_SWEEP=1. Every failure is collected and printed.
Nothing here is skipped or expected to fail: a known problem must show.

AMBIGUITY (b): "no planned course can be removed with every requirement, the 180 credits, gen-ed
and all prerequisites still met". Read literally, almost no plan can fail, because elective slots
fill the plan to about 180 and every removal drops below it. Two tests:
  ..._literal        the removed course's credits are not made up;
  ..._electives_fill elective slots may make them up ("(b) looks only at courses planned for a
                     degree requirement, not elective slots"), which is the known problem
                     "a course that isn't needed".
"""
import multiprocessing
import os
import warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import pytest

from ep_helpers import (STARTS, all_courses, catalog, degree_file, every_new_path, overlap_map,
                        overlapping_pairs, problems, removable, requirement_lists)
from ep_sweepwork import SETS, completed_sets, sweep as work

COMBOS = [(m, p, s) for m, p in every_new_path() for s in STARTS]


@lru_cache(maxsize=None)
def futures():
    for major in {m for m, _, _ in COMBOS}:
        catalog(major)  # fail here, once and clearly, if a degree file is missing
    pool = ProcessPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) - 1)),
                               mp_context=multiprocessing.get_context("spawn"))
    out = {c: pool.submit(work, c) for c in COMBOS}
    pool.shutdown(wait=False)
    return out


def sweep(major, path, math):
    out = futures()[(major, path, math)].result()
    assert len(out) == SETS + 1
    return out


def report(label, failures, summary=""):
    if not failures:
        return
    text = "\n".join(f"  completed={done}\n    {what}" for done, what in failures)
    print(f"\n{label}: {len(failures)} of {SETS + 1} plans fail\n{text}")
    done, what = min(failures, key=lambda f: len(f[0]))
    pytest.fail(f"{label}: {len(failures)} of {SETS + 1} plans fail (all printed above). "
                f"{summary}Smallest: completed={done}: {what}", pytrace=False)


def ids(combo):
    return "-".join(combo).replace(" ", "")


each = pytest.mark.parametrize("major,path,math", COMBOS, ids=[ids(c) for c in COMBOS])


def why_planned(major, cid, planned):
    """For the message: who asks for a planned course."""
    data = degree_file(major)
    courses = all_courses()
    named = sum(cid in r["courses"] for r in requirement_lists(data))
    needs = [c for c in planned if any(cid in g for g in courses[c]["prereqs"])]
    return f"{cid}: on {named} requirement lists, prerequisite of planned {needs}"


@each
def test_ac34a_no_overlapping_courses(major, path, math):
    failures, pairs_seen = [], Counter()
    for completed, plan, _, _ in sweep(major, path, math):
        if plan is None:
            continue
        pairs = overlapping_pairs(all_courses(), plan, completed,
                                  requirement_lists(degree_file(major)))
        if pairs:
            planned = sorted(c for q in plan["quarters"] for c in q["courses"])
            overlaps = overlap_map(all_courses())
            have = set(completed) | set(planned)
            why = [why_planned(major, c, planned) for c in planned if overlaps.get(c, set()) & have]
            pairs_seen.update(pairs)
            failures.append((completed, f"overlapping: {pairs}; {why}"))
    summary = f"Pairs (plans): {dict(pairs_seen.most_common())}. " if pairs_seen else ""
    report(f"AC-34(a) {major} {path} {math}", failures, summary)


def check_removable(major, path, math, check_total):
    failures, courses_seen = [], Counter()
    for completed, plan, _, _ in sweep(major, path, math):
        if plan is None:
            continue
        found = removable(degree_file(major), all_courses(), plan, check_total=check_total,
                          completed=completed, path=path, starting={"math": math})
        if found:
            planned = sorted(c for q in plan["quarters"] for c in q["courses"])
            courses_seen.update(found)
            failures.append((completed, f"not needed: {found}; planned {planned}"))
    summary = f"Courses (plans): {dict(courses_seen.most_common())}. " if courses_seen else ""
    report(f"AC-34(b) {major} {path} {math} (total checked: {check_total})", failures, summary)


@each
def test_ac34b_no_course_can_be_removed_literal(major, path, math):
    check_removable(major, path, math, check_total=True)


@each
def test_ac34b_no_course_can_be_removed_electives_fill(major, path, math):
    check_removable(major, path, math, check_total=False)


@each
def test_ac34_every_swept_plan_is_right_and_fits(major, path, math):
    """AC-6, 7, 8 on the swept plans too. Overlaps are (a)'s business."""
    failures, kinds = [], Counter()
    for completed, plan, _, error in sweep(major, path, math):
        if plan is None:
            if math == "MATH 124":
                kinds["no plan"] += 1
                failures.append((completed, f"no plan; does not fit: {error}"))
            continue
        found = [p for p in problems(degree_file(major), all_courses(), plan,
                                     completed=completed, path=path, starting={"math": math})
                 if not p.startswith("overlapping courses")]
        if found:
            kinds.update(p.split(":")[0] for p in found)
            failures.append((completed, found))
    summary = f"Kinds: {dict(kinds.most_common(8))}. " if kinds else ""
    report(f"AC-34 recount {major} {path} {math}", failures, summary)


def test_ac34_the_sets_are_fixed_by_the_seed_and_not_trivial():
    for combo in COMBOS:
        sets = completed_sets(*combo)
        assert sets == completed_sets(*combo) and len(sets) == SETS + 1 and sets[0] == []
        assert len({tuple(s) for s in sets}) > 0.9 * SETS


def test_ac34_the_slowest_plan_is_reported():
    """The time is printed and given as a warning, so that it shows without -s. No limit:
    own-courses.md allows slow plans. Measured with several plans being made at once."""
    times = [(seconds, combo, completed) for combo in COMBOS
             for completed, _, seconds, _ in sweep(*combo)]
    seconds, combo, completed = max(times, key=lambda t: t[0])
    line = (f"AC-34 slowest plan: {seconds:.2f} s ({', '.join(combo)}, completed={completed}); "
            f"{len(times)} plans, {sum(t[0] for t in times):.1f} s of planning")
    print("\n" + line)
    warnings.warn(line)
    assert len(times) == len(COMBOS) * (SETS + 1)
