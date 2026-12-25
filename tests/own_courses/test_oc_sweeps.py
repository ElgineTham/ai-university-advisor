"""specs/own-courses.md: large random sweeps for AC-10 (many overlapping courses) and AC-17."""
import random
from collections import Counter

import pytest

from advisor.planner import make_plan, parse_catalog
from oc_brute import problems, strict_fewest_to_add
from oc_helpers import all_of, c, credits_of, data, n_of, planned, relabel, unlabeled
from oc_ways import shorter_way, unnecessary

CHUNK = 500


def plan_of(catalog, done):
    return make_plan(catalog, "AU2026", "SP2032", completed=done, max_credits=18)


# ---------------------------------------------------------------- AC-10, many overlaps

OVERLAPPING = 3000


def overlapping_major(seed):
    """Labeled n_of only, 3-credit courses, no prerequisites. C 100, which sorts first, overlaps
    2 to 4 others; most requirements list it with some of them and need many courses; most courses
    are completed."""
    rng = random.Random(seed)
    hub, *others = [f"C {100 + i}" for i in range(rng.randint(6, 9))]
    near = rng.sample(others, rng.randint(2, 4))
    courses = {cid: c(3) for cid in [hub, *others]}
    courses[hub]["overlaps"] = list(near)
    for _ in range(rng.choice([0, 0, 0, 1, 2])):
        a, b = rng.sample(others, 2)
        if b not in courses[a].get("overlaps", []):
            courses[a].setdefault("overlaps", []).append(b)

    first = [hub, *rng.sample(near, 2)]
    first += rng.sample([x for x in others if x not in first], rng.randint(1, 2))
    rng.shuffle(first)
    reqs = [n_of(rng.choice([len(first) - 1, len(first) - 2]), first, True)]
    for _ in range(rng.randint(1, 2)):
        listed = [rng.choice(near)]
        listed += rng.sample([x for x in others if x not in listed], rng.randint(1, 3))
        reqs.append(n_of(rng.choice([1, 1, 2]), listed, True))
    if rng.random() < 0.3:
        rng.shuffle(reqs)

    done = [cid for cid in others if rng.random() < 0.65]
    if rng.random() < 0.92:
        done.append(hub)
    return data(courses, reqs), done


@pytest.mark.parametrize("first", range(0, OVERLAPPING, CHUNK))
def test_ac10_plans_with_many_overlaps_are_right_and_not_too_long(first):
    """On each plan: it is right; if the completed courses alone can be shared out, nothing is
    added; no way of giving the completed courses to requirements leads to fewer courses
    (oc_ways.py); no course is unnecessary."""
    bad, seen = [], Counter()
    for seed in range(first, first + CHUNK):
        content, done = overlapping_major(seed)
        got = planned(plan_of(parse_catalog(content), done))
        why = problems(content, done, got)
        if strict_fewest_to_add(content, done) == 0:
            seen["nothing to add"] += 1
            if got:
                why.append(f"{len(got)} courses added, the completed ones are enough")
        else:
            seen["something to add"] += 1
        shorter = shorter_way(content, done, got)
        if shorter:
            why.append(f"{len(got)} courses added, lacking {shorter[3]}; giving completed courses "
                       f"as {shorter[0]} adds {shorter[1]}, lacking {shorter[2]}")
        extra = unnecessary(content, done, got)
        if extra:
            why.append(f"unnecessary courses: {extra}")
        if why:
            bad.append((seed, why, content["degree"]["requirements"],
                        {k: v["overlaps"] for k, v in content["courses"].items()
                         if "overlaps" in v}, sorted(done), got))
    assert seen["nothing to add"] >= CHUNK // 10 and seen["something to add"] >= CHUNK // 10, seen
    if bad:
        seed, why, reqs, overlaps, done, got = bad[0]
        pytest.fail(f"{len(bad)} of {CHUNK} plans are wrong (seeds {[b[0] for b in bad][:20]}).\n"
                    f"seed {seed}: {why}\nrequirements: {reqs}\noverlaps: {overlaps}\n"
                    f"completed: {done}\nplanned: {got}", pytrace=False)


# ---------------------------------------------------------------- AC-17

ONE_LABEL = 20000


def any_major(seed):
    """Overlaps, prerequisites, suggested lists, mixed credits, completed courses, no labels."""
    rng = random.Random(50_000 + seed)
    ids = [f"C {101 + i}" for i in range(rng.randint(4, 9))]
    courses = {cid: c(rng.choice([1, 2, 3, 3, 4, 5])) for cid in ids}
    for i in range(1, len(ids)):
        if rng.random() < 0.2:
            courses[ids[i]]["prereqs"] = [rng.sample(ids[:i], rng.randint(1, min(2, i)))]
    for _ in range(rng.choice([0, 1, 2, 3, 4])):
        a, b = rng.sample(ids, 2)
        if b not in courses[a].get("overlaps", []):
            courses[a].setdefault("overlaps", []).append(b)

    reqs = []
    for _ in range(rng.randint(1, 4)):
        kind = rng.choice(["n_of", "n_of", "credits", "credits", "all_of"])
        if kind == "all_of":
            reqs.append(all_of(rng.sample(ids, rng.randint(1, 2))))
            continue
        listed = rng.sample(ids, rng.randint(2, min(7, len(ids))))
        extra = {}
        if rng.random() < 0.4:
            extra["suggested"] = rng.sample(listed, rng.randint(1, len(listed)))
        if kind == "n_of":
            reqs.append(n_of(rng.randint(1, min(4, len(listed))), listed, **extra))
        else:
            total = sum(courses[x]["credits"] for x in listed)
            reqs.append(credits_of(rng.randint(1, min(15, total)), listed, **extra))
    done = rng.sample(ids, rng.choice([0, 1, 2, 3, len(ids) // 2, len(ids) - 2, len(ids) - 1]))
    return data(courses, reqs), done


@pytest.mark.parametrize("first", range(0, ONE_LABEL, CHUNK))
def test_ac17_one_label_gives_the_same_full_plan(first):
    """Each requirement is labeled in turn, alone; the whole plan must equal the unlabeled one."""
    for seed in range(first, first + CHUNK):
        content, done = any_major(seed)
        plain = unlabeled(content)
        expected = plan_of(parse_catalog(plain), done).to_dict()
        for index in range(len(content["degree"]["requirements"])):
            got = plan_of(parse_catalog(relabel(plain, index)), done).to_dict()
            assert got == expected, (
                f"seed {seed}, requirement {index} labeled\ncourses: {content['courses']}\n"
                f"requirements: {content['degree']['requirements']}\ncompleted: {done}")
