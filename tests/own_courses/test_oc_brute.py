"""specs/own-courses.md AC-10: random small majors, checked by oc_brute.py, which shares no code
with the planner. Also AC-17 on random majors."""
import random
from collections import Counter
from functools import lru_cache

import pytest

from oc_brute import all_labeled_fit, fewest_to_add, problems
from oc_helpers import all_of, c, credits_of, data, n_of, planned_in, relabel, run, unlabeled

MIXED = 800     # seeds 0 .. MIXED - 1
EQUAL = 500     # the subset for which AC-10 bounds the number of added courses
CHUNK = 100


def random_major(seed):
    rng = random.Random(seed)
    ids = [f"C {101 + i}" for i in range(rng.randint(5, 10))]
    equal = rng.random() < 0.25
    courses = {cid: c(3 if equal else rng.choice([2, 3, 4, 5])) for cid in ids}
    if rng.random() < 0.5:
        for i in range(1, len(ids)):
            if rng.random() < 0.25:
                courses[ids[i]]["prereqs"] = [rng.sample(ids[:i], rng.randint(1, min(2, i)))]
    if rng.random() < 0.4:
        for _ in range(rng.randint(1, 3)):
            a, b = rng.sample(ids, 2)
            if b not in courses[a].get("overlaps", []):
                courses[a].setdefault("overlaps", []).append(b)

    reqs, taken = [], set()
    for _ in range(rng.randint(2, 4)):
        kind = rng.choice(["n_of", "n_of", "n_of", "credits", "credits", "all_of"])
        own = True if rng.random() < 0.75 else rng.choice([None, False])
        if kind == "all_of":
            free = [x for x in ids if x not in taken] if own else ids
            if not free:
                continue
            listed = rng.sample(free, rng.randint(1, min(2, len(free))))
            if own:
                taken.update(listed)
            reqs.append(all_of(listed, own))
            continue
        listed = rng.sample(ids, rng.randint(2, min(6, len(ids))))
        extra = {}
        if rng.random() < 0.3:
            extra["suggested"] = rng.sample(listed, rng.randint(1, len(listed)))
        if kind == "n_of":
            reqs.append(n_of(rng.randint(1, min(3, len(listed))), listed, own, **extra))
        else:
            total = sum(courses[x]["credits"] for x in listed)
            reqs.append(credits_of(rng.randint(2, min(12, total)), listed, own, **extra))
    done = rng.sample(ids, rng.choice([0, 0, 1, 2, 3, len(ids) // 2, len(ids) - 1]))
    return data(courses, reqs), done


def equal_major(seed):
    """Equal credits, no prerequisites, no overlaps, only labeled n_of, and all can be met."""
    rng = random.Random(10_000 + seed)
    while True:
        ids = [f"C {101 + i}" for i in range(rng.randint(5, 9))]
        reqs = []
        for _ in range(rng.randint(2, 4)):
            listed = rng.sample(ids, rng.randint(2, min(6, len(ids))))
            extra = {}
            if rng.random() < 0.3:
                extra["suggested"] = rng.sample(listed, rng.randint(1, len(listed)))
            reqs.append(n_of(rng.randint(1, min(3, len(listed))), listed, True, **extra))
        content = data({cid: c(3) for cid in ids}, reqs)
        if all_labeled_fit(content, ids):
            return content, rng.sample(ids, rng.randint(1, len(ids) - 1))


@lru_cache(maxsize=None)
def solved(seed):
    content, done = random_major(seed)
    return content, done, planned_in(content, done)


def report(bad, total):
    if bad:
        seed, why, content, done, got = bad[0]
        pytest.fail(f"{len(bad)} of {total} plans are wrong (seeds {[b[0] for b in bad][:20]}).\n"
                    f"seed {seed}: {why}\nrequirements: {content['degree']['requirements']}\n"
                    f"courses: {content['courses']}\ncompleted: {done}\nplanned: {got}",
                    pytrace=False)


@pytest.mark.parametrize("first", range(0, MIXED, CHUNK))
def test_ac10_every_random_plan_is_right(first):
    bad = []
    for seed in range(first, first + CHUNK):
        content, done, got = solved(seed)
        why = problems(content, done, got)
        if why:
            bad.append((seed, why, content, done, got))
    report(bad, CHUNK)


def test_ac10_the_random_majors_have_the_listed_mixes():
    seen = Counter()
    for seed in range(MIXED):
        content, done = random_major(seed)
        reqs = content["degree"]["requirements"]
        courses = content["courses"].values()
        labels = [bool(r.get("own_courses")) for r in reqs]
        seen["two_labeled"] += sum(labels) >= 2
        seen["mix"] += any(labels) and not all(labels)
        for kind in ("n_of", "credits", "all_of"):
            seen[kind] += any(r["type"] == kind and r.get("own_courses") for r in reqs)
        seen["credits_differ"] += len({x["credits"] for x in courses}) > 1
        seen["prereqs"] += any(x["prereqs"] for x in courses)
        seen["overlaps"] += any("overlaps" in x for x in courses)
        seen["suggested"] += any("suggested" in r for r in reqs)
        seen["completed"] += bool(done)
    assert MIXED >= 300
    assert all(seen[k] >= 150 for k in (
        "two_labeled", "mix", "n_of", "credits", "all_of", "credits_differ", "prereqs",
        "overlaps", "suggested", "completed")), seen


@pytest.mark.parametrize("first", range(0, EQUAL, CHUNK))
def test_ac10_no_more_courses_are_added_than_needed(first):
    bad = []
    for seed in range(first, first + CHUNK):
        content, done = equal_major(seed)
        got = planned_in(content, done)
        needed = fewest_to_add(content, done)
        why = problems(content, done, got)
        if len(got) > needed:
            why.append(f"{len(got)} courses added, {needed} are enough")
        if why:
            bad.append((seed, why, content, done, got))
    report(bad, CHUNK)


def test_ac10_the_random_majors_need_the_labels():
    """In many of them the planner without labels gives a plan that is not right with them, and
    in the equal subset many completed courses have to be shared out with care."""
    differ = 0
    for seed in range(300):
        content, done = equal_major(seed)
        plain = planned_in(unlabeled(content), done)
        differ += bool(problems(content, done, plain))
    assert differ >= 100, differ


def test_ac17_one_labeled_requirement_on_random_majors():
    checked = 0
    for seed in range(400):
        content, done = random_major(seed)
        plain = unlabeled(content)
        for index in range(len(content["degree"]["requirements"])):
            assert run(relabel(plain, index), done).to_dict() == run(plain, done).to_dict(), (
                seed, index)
            checked += 1
    assert checked >= 800
