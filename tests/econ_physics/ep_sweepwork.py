"""The plans of AC-34, made in worker processes to save time.
Each combination of major, admission path and starting point has its own fixed seed, so the sets
don't depend on the order or the number of processes.

By default 60 random sets each; EP_FULL_SWEEP=1 runs the 300 that AC-34 asks for (the first 60 of
them are the default ones)."""
import os
import random
import time
import zlib

from advisor.planner import InfeasiblePlanError

from ep_helpers import all_courses, build, random_completed, used_ids

SEED = 20261225
SETS = 300 if os.environ.get("EP_FULL_SWEEP") == "1" else 60


def completed_sets(major, path, math):
    """Nothing completed, then SETS random sets."""
    courses = all_courses()
    pool = sorted(used_ids(major))
    rng = random.Random(SEED + zlib.crc32(f"{major}/{path}/{math}".encode()))
    return [[]] + [random_completed(rng, courses, pool) for _ in range(SETS)]


def sweep(combo):
    """[(completed, plan dict or None, seconds, what doesn't fit or None)]."""
    major, path, math = combo
    out = []
    for completed in completed_sets(major, path, math):
        began = time.perf_counter()
        plan, error = None, None
        try:
            plan = build(major, path, math=math, completed=completed).to_dict()
        except InfeasiblePlanError as e:
            error = (e.unscheduled, e.unscheduled_slots)
        out.append((completed, plan, time.perf_counter() - began, error))
    return out
