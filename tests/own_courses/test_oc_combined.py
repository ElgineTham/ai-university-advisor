"""specs/own-courses.md together with specs/planner-major-rules.md and specs/starting-course.md:
labeled requirements in majors that also have an admission path (with `starts`, `majors_only`
courses and an admission gen-ed code) and a starting point. Plans are checked without planner
code.

Courses: S 1 to S 3 are the starting options; G ... are open to everyone; M ... are only for this
major; X 900 is only for another major and appears only as the first choice of some
prerequisite groups."""
import copy
import random
from collections import Counter
from functools import lru_cache

import pytest

from advisor.planner import make_plan, parse_catalog
from oc_brute import problems
from oc_helpers import all_of, c, credits_of, data, n_of, planned, relabel, unlabeled
from oc_ways import unnecessary

MAJORS = 300
CHUNK = 50
START = "AU2026"
TERMS = ["WI", "SP", "SU", "AU"]        # in order within a calendar year
OPTIONS = ["S 1", "S 2", "S 3"]


def when(quarter):
    return int(quarter[2:]) * 4 + TERMS.index(quarter[:2])


def major(seed):
    """(content, completed, chosen starting course or None)."""
    rng = random.Random(700_000 + seed)
    general = [f"G {101 + i}" for i in range(rng.randint(4, 6))]
    mine = [f"M {201 + i}" for i in range(rng.randint(2, 4))]
    listable = OPTIONS + general + mine
    courses = {cid: c(rng.choice([2, 3, 3, 4, 5])) for cid in listable}
    courses["X 900"] = c(3, majors_only=["other"])
    for before, after in zip(OPTIONS, OPTIONS[1:]):
        courses[after]["recommended"] = [[before]]
    for cid in mine:
        courses[cid]["majors_only"] = ["made"]
    for i, cid in enumerate(listable):
        if i >= len(OPTIONS) and rng.random() < 0.3:
            earlier = rng.sample(listable[:i], rng.randint(1, 2))
            if cid in general:
                earlier = [x for x in earlier if x not in mine] or ["S 1"]
            if rng.random() < 0.3:
                earlier = ["X 900", *earlier]
            courses[cid]["prereqs"] = [earlier]
        if rng.random() < 0.4:
            courses[cid]["gen_ed"] = [rng.choice(["W", "NSc"])]
    for _ in range(rng.choice([0, 0, 1, 2])):
        a, b = rng.sample(general + mine, 2)
        if b not in courses[a].get("overlaps", []) and a not in courses[b].get("overlaps", []):
            courses[a].setdefault("overlaps", []).append(b)

    reqs, named = [], set()
    while sum(bool(r.get("own_courses")) for r in reqs) < 2:
        reqs, named = [], set()
        for _ in range(rng.randint(2, 4)):
            kind = rng.choice(["n_of", "n_of", "credits", "credits", "all_of"])
            own = True if rng.random() < 0.85 else None
            if kind == "all_of":
                free = [x for x in listable if x not in named]
                listed = rng.sample(free, rng.randint(1, 2))
                if own:
                    named.update(listed)
                reqs.append(all_of(listed, own))
                continue
            listed = rng.sample(listable, rng.randint(2, 6))
            extra = {}
            if rng.random() < 0.3:
                extra["suggested"] = rng.sample(listed, rng.randint(1, len(listed)))
            if kind == "n_of":
                reqs.append(n_of(rng.randint(1, min(3, len(listed))), listed, own, **extra))
            else:
                total = sum(courses[x]["credits"] for x in listed)
                reqs.append(credits_of(rng.randint(2, min(12, total)), listed, own, **extra))

    path = [all_of(rng.sample(general, rng.randint(1, 2)))]
    if rng.random() < 0.25:
        path.append(n_of(1, rng.sample(general, 2)))
    terms = ["AU", "WI", "SP"]
    new = {"id": "new", "label": "No", "requirements": path,
           "starts": [{"starts": term, "done_by": rng.choice(terms)}
                      for term in rng.sample(terms, rng.randint(1, 2))]}
    if rng.random() < 0.7:
        new["gen_ed"] = ["W"]
    admission = {"question": "In?", "default": "new",
                 "paths": [{"id": "in", "label": "Yes"}, new]}
    point = {"id": "s", "question": "Q?", "default": "S 1", "options": [
        {"course": o, "label": o, "done_by": rng.sample(general, rng.choice([0, 0, 1]))}
        for o in OPTIONS]}
    gen_ed = {"slot_credits": 5, "total_credits": rng.choice([20, 40, 60]), "categories": [
        {"code": "W", "name": "W", "credits": rng.choice([5, 10])},
        {"code": "NSc", "name": "NSc", "credits": rng.choice([5, 10])}]}
    content = data(courses, reqs, gen_ed=gen_ed, id="made", admission=admission,
                   starting_points=[point])
    done = rng.sample(listable, rng.choice([0, 0, 1, 2, 3, len(listable) // 2, len(listable) - 2]))
    return content, done, rng.choice([None, "S 1", "S 2", "S 3"])


def to_add(content, done, chosen):
    """The starting courses the planner has to add (specs/starting-course.md)."""
    options = content["degree"]["starting_points"][0]["options"]
    is_done = [o["course"] in done or any(x in done for x in o["done_by"]) for o in options]
    is_done = [any(is_done[i:]) for i in range(len(options))]
    first = next((i for i, d in enumerate(is_done) if not d), len(options))
    return OPTIONS[max(first, OPTIONS.index(chosen or "S 1")):]


def waits(done, path):
    """A completed course only for this major, like the admitted path, means no waiting: the
    admission requirements are then not picked (specs/planner-major-rules.md, section 2)."""
    return path == "new" and not any(x.startswith("M ") for x in done)


def with_extra_requirements(content, done, chosen, path):
    """The content with the admission and starting courses added as unlabeled requirements, so
    that the checker sees that something needs them."""
    out = copy.deepcopy(content)
    reqs = out["degree"]["requirements"]
    if waits(done, path):
        reqs += copy.deepcopy(out["degree"]["admission"]["paths"][1]["requirements"])
    start = to_add(content, done, chosen)
    if start:
        reqs.append(all_of(start))
    return out


def plan_of(content, done, chosen, path):
    return make_plan(parse_catalog(copy.deepcopy(content)), START, "SP2032", completed=list(done),
                     max_credits=18, admission=None if path == "new" else path,
                     starting_points=None if chosen is None else {"s": chosen})


@lru_cache(maxsize=None)
def solved(seed, path):
    content, done, chosen = major(seed)
    return content, done, chosen, plan_of(content, done, chosen, path)


def earliest_open(content, plan):
    """The `opens` quarter for a path whose requirements are all `all_of`."""
    new = content["degree"]["admission"]["paths"][1]
    wanted = {x for r in new["requirements"] for x in r["courses"]}
    finished = [when(q.term) for q in plan.quarters
                if wanted & set(q.courses) or set(new.get("gen_ed", [])) & set(q.slots)]
    last = max(finished, default=None)
    for quarter in range(when(START) + 1, when("AU2040")):
        for start in new["starts"]:
            if TERMS[quarter % 4] != start["starts"]:
                continue
            deadline = next(q for q in range(quarter - 1, 0, -1)
                            if TERMS[q % 4] == start["done_by"])
            if last is None or (quarter > last and deadline >= last):
                return f"{TERMS[quarter % 4]}{quarter // 4}"


def check(content, done, chosen, path, plan):
    got = planned(plan)
    courses = content["courses"]
    full = with_extra_requirements(content, done, chosen, path)
    why = problems(full, done, got)
    extra = unnecessary(full, done, got)
    if extra:
        why.append(f"unnecessary courses: {extra}")
    if "X 900" in got:
        why.append("a course of another major is planned")

    term_of = {x: when(q.term) for q in plan.quarters for x in q.courses}
    for cid, quarter in term_of.items():
        for group in courses[cid]["prereqs"]:
            if not any(x in done or term_of.get(x, quarter) < quarter for x in group):
                why.append(f"{cid} has no prerequisite {group} in an earlier quarter")

    start = to_add(content, done, chosen)
    if not set(start) <= set(got) | set(done):
        why.append(f"starting courses {start} are not all planned")
    order = [term_of[x] for x in start if x in term_of]
    if order != sorted(set(order)):
        why.append(f"starting courses {start} are not in successive quarters: {order}")

    info = plan.admission
    if info["path"] != path or info["assumed"] != (path == "new"):
        why.append(f"admission {info}")
    mine = [x for x in got if x.startswith("M ")]
    opens = info["opens"]
    if not waits(done, path):
        if opens is not None:
            why.append(f"no waiting expected, opens {opens}")
    elif opens is None:
        why.append("opens is missing")
    else:
        new = content["degree"]["admission"]["paths"][1]
        early = [x for x in mine if term_of[x] < when(opens)]
        if early:
            why.append(f"{early} planned before the major opens in {opens}")
        if all(r["type"] == "all_of" for r in new["requirements"]):
            expected = earliest_open(content, plan)
            if opens != expected:
                why.append(f"opens {opens}, expected {expected}")
    if any(s not in ("W", "NSc", "ELECTIVE") for q in plan.quarters for s in q.slots):
        why.append("unknown slot")
    return why


@pytest.mark.parametrize("path", ["new", "in"])
@pytest.mark.parametrize("first", range(0, MAJORS, CHUNK))
def test_contract_labels_with_admission_and_starting_point(first, path):
    bad = []
    for seed in range(first, first + CHUNK):
        content, done, chosen, plan = solved(seed, path)
        why = check(content, done, chosen, path, plan)
        if why:
            bad.append((len(str(content)), seed, why, content, done, chosen, planned(plan)))
    if bad:
        _, seed, why, content, done, chosen, got = min(bad, key=lambda b: b[:2])
        pytest.fail(f"{len(bad)} of {CHUNK} plans are wrong (seeds {[b[1] for b in bad][:20]}).\n"
                    f"smallest, seed {seed}: {why}\ndegree: {content['degree']}\n"
                    f"courses: {content['courses']}\ncompleted: {done}\nstart: {chosen}\n"
                    f"planned: {got}", pytrace=False)


@pytest.mark.parametrize("first", range(0, MAJORS, CHUNK))
def test_contract_same_plan_again_with_admission_and_starting_point(first):
    for seed in range(first, first + CHUNK):
        content, done, chosen, plan = solved(seed, "new")
        assert plan_of(content, done, chosen, "new") == plan, seed


@pytest.mark.parametrize("first", range(0, MAJORS, CHUNK))
def test_ac17_one_label_with_admission_and_starting_point(first):
    for seed in range(first, first + CHUNK):
        content, done, chosen = major(seed)
        plain = unlabeled(content)
        expected = plan_of(plain, done, chosen, "new").to_dict()
        for index in range(len(content["degree"]["requirements"])):
            got = plan_of(relabel(plain, index), done, chosen, "new").to_dict()
            assert got == expected, f"seed {seed}, requirement {index} labeled"


def test_contract_the_combined_majors_have_the_listed_mixes():
    seen = Counter()
    for seed in range(MAJORS):
        content, done, chosen, plan = solved(seed, "new")
        labeled = {x for r in content["degree"]["requirements"] if r.get("own_courses")
                   for x in r["courses"]}
        new = content["degree"]["admission"]["paths"][1]
        got = set(planned(plan))
        seen["major_course_planned"] += any(x.startswith("M ") for x in got)
        seen["waits"] += plan.admission["opens"] is not None
        seen["admission_slot"] += "gen_ed" in new and any("W" in q.slots for q in plan.quarters)
        seen["starting_course_on_labeled_list"] += bool(set(to_add(content, done, chosen))
                                                        & labeled)
        seen["admission_course_on_labeled_list"] += any(
            set(r["courses"]) & labeled for r in new["requirements"])
        seen["other_major_in_prereqs"] += any(
            "X 900" in g for x in content["courses"].values() for g in x["prereqs"])
    assert MAJORS >= 200
    assert all(seen[k] >= MAJORS // 5 for k in (
        "major_course_planned", "waits", "admission_slot", "starting_course_on_labeled_list",
        "admission_course_on_labeled_list", "other_major_in_prereqs")), seen
