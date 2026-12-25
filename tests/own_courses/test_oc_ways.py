"""specs/own-courses.md AC-26: random small majors, every way tried by oc_ways.py, which shares no
code with the planner. Each major has at most 8 courses, far inside the size for which section 3
demands an exact result (10 completed courses on several lists or overlapping)."""
import random
from collections import Counter

import pytest

from oc_brute import problems
from oc_helpers import all_of, c, credits_of, data, n_of, planned_in
from oc_ways import shorter_way, unnecessary

EXACT = 2000        # seeds without prerequisites
PREREQS = 1000      # seeds with prerequisites
CHUNK = 250


def random_major(seed, prereqs):
    """At least two labeled requirements (one label alone is AC-17). The courses of labeled all_of
    requirements overlap nothing, so that "overlapping last" means only one thing."""
    rng = random.Random((200_000 if prereqs else 100_000) + seed)
    while True:
        ids = [f"C {101 + i}" for i in range(rng.randint(5, 8))]
        courses = {cid: c(rng.choice([1, 2, 3, 3, 4, 5])) for cid in ids}
        if prereqs:
            for i in range(1, len(ids)):
                if rng.random() < 0.3:
                    courses[ids[i]]["prereqs"] = [rng.sample(ids[:i], rng.randint(1, min(2, i)))]
        reqs, named = [], set()
        for _ in range(rng.randint(2, 4)):
            kind = rng.choice(["n_of", "n_of", "n_of", "credits", "credits", "all_of"])
            own = True if rng.random() < 0.8 else None
            if kind == "all_of":
                free = [x for x in ids if x not in named]
                listed = rng.sample(free, rng.randint(1, min(2, len(free))))
                if own:
                    named.update(listed)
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
        others = [x for x in ids if x not in named]
        if rng.random() < 0.6 and len(others) >= 2:
            for _ in range(rng.randint(1, 3)):
                a, b = rng.sample(others, 2)
                if b not in courses[a].get("overlaps", []) and a not in courses[b].get(
                        "overlaps", []):
                    courses[a].setdefault("overlaps", []).append(b)
        if sum(bool(r.get("own_courses")) for r in reqs) >= 2:
            done = rng.sample(ids, rng.choice([0, 1, 2, 2, 3, 3, 4, 5]))
            return data(courses, reqs), done


def check(first, prereqs):
    bad = []
    for seed in range(first, first + CHUNK):
        content, done = random_major(seed, prereqs)
        got = planned_in(content, done)
        why = problems(content, done, got)
        extra = unnecessary(content, done, got)
        if extra:
            why.append(f"unnecessary courses: {extra}")
        shorter = shorter_way(content, done, got)
        if shorter:
            why.append(f"{len(got)} courses added, lacking {shorter[3]}; giving completed courses "
                       f"as {shorter[0]} (course: requirement) adds {shorter[1]}, lacking "
                       f"{shorter[2]}")
        if why:
            bad.append((len(content["courses"]), seed, why, content, done, got))
    if bad:
        _, seed, why, content, done, got = min(bad, key=lambda b: (b[0], len(str(b[3]))))
        pytest.fail(f"{len(bad)} of {CHUNK} plans are wrong (seeds {[b[1] for b in bad][:20]}).\n"
                    f"smallest, seed {seed}: {why}\n"
                    f"requirements: {content['degree']['requirements']}\n"
                    f"courses: {content['courses']}\ncompleted: {done}\nplanned: {got}",
                    pytrace=False)


@pytest.mark.parametrize("first", range(0, EXACT, CHUNK))
def test_ac26_fewest_courses_and_none_unnecessary(first):
    check(first, False)


@pytest.mark.parametrize("first", range(0, PREREQS, CHUNK))
def test_ac26_with_prerequisites(first):
    check(first, True)


@pytest.mark.parametrize("prereqs,total", [(False, EXACT), (True, PREREQS)])
def test_ac26_the_random_majors_have_the_listed_mixes(prereqs, total):
    assert total >= 1000
    seen = Counter()
    for seed in range(total):
        content, done = random_major(seed, prereqs)
        reqs = content["degree"]["requirements"]
        courses = content["courses"].values()
        seen["credits_differ"] += len({x["credits"] for x in courses}) > 1
        seen["overlaps"] += any("overlaps" in x for x in courses)
        seen["completed"] += bool(done)
        seen["suggested"] += any("suggested" in r for r in reqs)
        seen["unlabeled"] += any(not r.get("own_courses") for r in reqs)
        seen["all_of"] += any(r["type"] == "all_of" and r.get("own_courses") for r in reqs)
        seen["prereqs"] += any(x["prereqs"] for x in courses)
        assert len(content["courses"]) <= 10
    wanted = ["credits_differ", "overlaps", "completed", "suggested", "unlabeled", "all_of"]
    assert all(seen[k] >= total // 5 for k in wanted), seen
    assert seen["prereqs"] >= total // 2 if prereqs else seen["prereqs"] == 0, seen
