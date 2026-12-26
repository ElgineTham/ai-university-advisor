"""The random plans of AC-18, made in worker processes. Every major has its own fixed seed, so the
sets don't depend on the order or the number of processes.

300 random sets per major (AC-18).
The admission path, Biology's choice and the starting points go round with the set's number."""
import random
import time
import zlib

from advisor.planner import InfeasiblePlanError, make_plan, parse_catalog

from mcb_helpers import (ADMISSION_PATHS, CHEM_STARTS, CHOICES, END, MATH_STARTS, START, build,
                         random_case, step_6_picks)

SEED = 20261225
SETS = 300


def cases(major):
    """Every path (and choice) with nothing completed, then SETS random sets."""
    paths = ADMISSION_PATHS[major]
    choices = CHOICES if major == "biology" else [None]
    out = [{"completed": [], "kinds": [], "path": p, "choice": c, "math": "MATH 124",
            "chem": "CHEM 142"} for p in paths for c in choices]
    rng = random.Random(SEED + zlib.crc32(major.encode()))
    for i in range(SETS):
        completed, kinds = random_case(rng, major)
        out.append({"completed": completed, "kinds": sorted(kinds),
                    "path": paths[i % len(paths)],
                    "choice": choices[(i // len(paths)) % len(choices)],
                    "math": MATH_STARTS[1 if i % 7 == 3 else 0],
                    "chem": CHEM_STARTS[1 if i % 5 == 2 else 0]})
    return out


def one(major, case):
    began = time.perf_counter()
    plan, error = None, None
    try:
        plan = build(major, case["path"], completed=case["completed"], choice=case["choice"],
                     math=case["math"], chem=case["chem"]).to_dict()
    except InfeasiblePlanError as e:
        error = (list(e.unscheduled), list(e.unscheduled_slots))
    except Exception as e:  # collected and printed with the other failures
        error = f"{type(e).__name__}: {e}"
    seconds = time.perf_counter() - began
    return dict(case, plan=plan, error=error, seconds=seconds,
                picks=None if isinstance(error, str) else picks_of(major, case))


def picks_of(major, case):
    """The options the plan must use (step 6). Whether a combination fits is asked of the planner,
    on a catalog that offers nothing else."""
    points = {"math": case["math"]}
    if major != "math":
        points["chemistry"] = case["chem"]

    def fits(content):
        try:
            make_plan(parse_catalog(content), START, END, completed=list(case["completed"]),
                      max_credits=18, admission=case["path"], starting_points=points)
        except InfeasiblePlanError:
            return False
        return True

    choice = {"chemistry": case["choice"]} if case["choice"] else None
    return step_6_picks(major, case["completed"], choice, fits)


def sweep(major, part, parts):
    """Cases part, part + parts, part + 2*parts, ... with their results."""
    return [(i, one(major, case)) for i, case in enumerate(cases(major)) if i % parts == part]
