"""Raw-file readers and an independent recount for specs/econ-physics.md.

Nothing above "planner" at the bottom uses the planner or the catalog loader: the files are read
with `json` and every rule is counted again from the spec."""
import copy
import json
import subprocess
from functools import lru_cache
from itertools import product

from real_catalog import COURSES_DIR, REAL_PATH, ROOT, closure, listed

DEGREES = REAL_PATH.parent
MAJORS = ["cs", "econ", "hcde", "physics"]
PATHS_BY_MAJOR = {m: DEGREES / f"{m}.json" for m in MAJORS}
ALL_PATHS = [PATHS_BY_MAJOR[m] for m in MAJORS]
NEW = ["econ", "physics"]
SHORT = {"cs": "CS", "econ": "Economics", "hcde": "HCDE", "physics": "Physics"}
FOREIGN = {"cs": 15, "econ": 15, "hcde": None, "physics": 15}
ADMISSION_PATHS = {"econ": ["admitted", "other"], "physics": ["admitted", "standard", "early"]}
DEFAULT_PATH = {"econ": "other", "physics": "standard"}
STARTS = ["MATH 124", "MATH 120"]
START, END = "AU2026", "SP2030"
BASE_COMMIT = "1c5b0ff"  # the last commit before this spec

LANGUAGE_NOTE = ("Say that the degree also needs a foreign language (up to 15 credits, or none "
                 "with enough high school classes), and that the plan doesn't include it.")
CARD_SENTENCE = "A course can count for only one of these requirements."


def draft_note(short):
    return (f"Say that {short} plans are a draft that no {short} adviser has checked yet, "
            "so the student should confirm the plan with an adviser.")


def span(dept, *numbers):
    return [f"{dept} {n}" for n in numbers]


# ---------------------------------------------------------------- reading files

def no_dups(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key: {key!r}")
        out[key] = value
    return out


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_dups)


@lru_cache(maxsize=None)
def all_courses():
    """Every course of the data, from the raw files. Don't mutate."""
    out = {}
    for path in sorted(COURSES_DIR.glob("*.json")):
        for cid, course in load(path).items():
            assert cid not in out, f"{cid} is in two files"
            out[cid] = course
    return out


@lru_cache(maxsize=None)
def degree_file(major):
    """The degree file of a major. Don't mutate."""
    path = PATHS_BY_MAJOR[major]
    assert path.is_file(), f"the degree file of {major} does not exist yet"
    return load(path)


def git_show(path):
    """A file as it was before this spec."""
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{BASE_COMMIT}:{path}"],
                          check=True, capture_output=True).stdout.decode("utf-8")


def git_files(folder):
    out = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "--name-only", BASE_COMMIT,
                          folder + "/"], check=True, capture_output=True, text=True).stdout
    return out.splitlines()


def requirement_lists(data):
    reqs = list(data["degree"]["requirements"])
    for path in data["degree"].get("admission", {}).get("paths", []):
        reqs += path.get("requirements", [])
    # specs/math-chem-bio.md: a `sequence` requirement has no `courses` of its own
    return [r if "courses" in r else dict(r, courses=listed(r)) for r in reqs]


def used_ids(major):
    """The courses a major uses: requirements, admission paths, starting points, and all their
    prerequisites (specs/major-choice.md, section 3)."""
    data = degree_file(major)
    named = [c for r in requirement_lists(data) for c in r["courses"]]
    for point in data["degree"].get("starting_points", []):
        for option in point["options"]:
            named += [option["course"], *option.get("done_by", [])]
    courses = all_courses()
    unknown = sorted(set(named) - set(courses))
    assert not unknown, f"{major} names courses that are not in the data: {unknown}"
    return closure(courses, named)


def level(cid):
    return int(cid.rsplit(" ", 1)[1])


def department(cid):
    return cid.rsplit(" ", 1)[0]


# ---------------------------------------------------------------- the recount

ORDER = {"WI": 0, "SP": 1, "SU": 2, "AU": 3}


def tkey(term):
    return int(term[2:]) * 4 + ORDER[term[:2]]


def term_of(key):
    return ["WI", "SP", "SU", "AU"][key % 4] + str(key // 4)


def overlap_map(courses):
    out = {}
    for cid, course in courses.items():
        for other in course.get("overlaps", []):
            out.setdefault(cid, set()).add(other)
            out.setdefault(other, set()).add(cid)
    return out


def counted_once(ids, overlaps):
    """`ids` in order, without those that overlap one already counted."""
    kept = []
    for cid in ids:
        if not overlaps.get(cid, set()) & set(kept):
            kept.append(cid)
    return kept


def amount(req, ids, courses):
    if req["type"] == "credits":
        return sum(courses[c]["credits"] for c in ids)
    return len(ids)


def target(req):
    if req["type"] == "all_of":
        return len(req["courses"])
    return req["n"] if req["type"] == "n_of" else req["min"]


def stood_in_for(courses, ids):
    """The regular courses that the honors courses of `ids` stand in for (`counts_as`, section 5b).
    One step only: it isn't passed on."""
    return {courses[c]["counts_as"] for c in ids if c in courses and "counts_as" in courses[c]}


def met(req, have, courses, overlaps, completed=()):
    listed = [c for c in req["courses"] if c in have]
    if req["type"] == "all_of":
        # only a *completed* honors course stands in for a course of an all_of rule
        return set(req["courses"]) <= set(have) | stood_in_for(courses, completed)
    listed.sort(key=lambda c: (-courses[c]["credits"], c))
    return amount(req, counted_once(listed, overlaps), courses) >= target(req)


def _independent_sets(ids, overlaps):
    """Every largest way to keep courses of `ids` so that no two kept ones overlap."""
    clashing = [c for c in ids if overlaps.get(c, set()) & set(ids)]
    free = [c for c in ids if c not in clashing]
    found = []
    for bits in product((True, False), repeat=len(clashing)):
        kept = [c for c, b in zip(clashing, bits) if b]
        if any(overlaps[c] & set(kept) for c in kept):
            continue
        if any(not overlaps[c] & set(kept) for c in clashing if c not in kept):
            continue
        found.append(free + kept)
    return found


def labeled_assignment(reqs, have, courses, overlaps):
    """Can every labeled requirement get what it needs, with each course serving only one?
    Exact: every reachable vector of progress is kept."""
    listed = sorted(c for c in have if any(c in r["courses"] for r in reqs))
    goals = tuple(target(r) for r in reqs)
    on = {c: [i for i, r in enumerate(reqs) if c in r["courses"]] for c in listed}

    def step(i, cid):
        return courses[cid]["credits"] if reqs[i]["type"] == "credits" else 1

    for pool in _independent_sets(listed, overlaps):
        # a quick no: some requirement can't be met even if it gets every course on its list
        if any(sum(step(i, c) for c in pool if i in on[c]) < goals[i] for i in range(len(reqs))):
            continue
        # a course on one list only goes there; only the shared ones need a choice
        start = [0] * len(reqs)
        for cid in pool:
            if len(on[cid]) == 1:
                i = on[cid][0]
                start[i] = min(goals[i], start[i] + step(i, cid))
        states = {tuple(start)}
        for cid in sorted(c for c in pool if len(on[c]) > 1):
            new = set(states)
            for i in on[cid]:
                for s in states:
                    if s[i] < goals[i]:
                        new.add(s[:i] + (min(goals[i], s[i] + step(i, cid)),) + s[i + 1:])
            states = new
        if goals in states:
            return True
    return False


def gen_ed_met(gen_ed, courses, counted, slot_codes, required, dept_limit=True):
    """Is there a way to give the courses their categories so that, with the slots, every category
    has its credits? Honors `department_limit` (specs/econ-physics.md, section 5) and
    `can_count_twice` (specs/planner-major-rules.md)."""
    cats = [c for c in gen_ed["categories"] if c["credits"] > 0]
    twice = gen_ed.get("can_count_twice")
    limit = gen_ed.get("department_limit") if dept_limit else None
    need = [max(0, c["credits"] - gen_ed["slot_credits"] * slot_codes.count(c["code"]))
            for c in cats]
    choosers = []
    for cid in counted:
        labels = set(courses[cid].get("gen_ed", []))
        credits = courses[cid]["credits"]
        options = []
        for i, cat in enumerate(cats):
            if not labels & set(cat.get("accepts", [cat["code"]])):
                continue
            if twice is not None and cat["code"] in twice:
                need[i] = max(0, need[i] - credits)
            elif twice is None or cid not in required:
                limited = bool(limit) and department(cid) == limit["department"] \
                    and cat["code"] in limit["categories"]
                options.append((i, limited))
        if options:
            choosers.append((credits, options))
    pool = limit["credits"] if limit else 0

    def give(state, credits, i, limited):
        needs, left = state
        got = min(credits, left) if limited else credits
        if not needs[i] or not got:
            return None
        rest = left - got if limited else left
        return needs[:i] + (max(0, needs[i] - got),) + needs[i + 1:], rest

    state = (tuple(need), pool)
    for credits, options in choosers:  # a quick greedy try first
        best = max(options, key=lambda o: state[0][o[0]])
        state = give(state, credits, *best) or state
    if not any(state[0]):
        return True
    # a quick no: a category that even all of its courses can't fill, or too few credits in all
    for i, wanted in enumerate(need):
        free = sum(cr for cr, opts in choosers if (i, False) in opts)
        capped = sum(cr for cr, opts in choosers if (i, True) in opts)
        if free + min(capped, pool) < wanted:
            return False
    unlimited = sum(cr for cr, opts in choosers if any(not lim for _, lim in opts))
    only_limited = sum(cr for cr, opts in choosers if all(lim for _, lim in opts))
    if unlimited + min(only_limited, pool) < sum(need):
        return False
    states = {tuple(need): pool}
    done = tuple(0 for _ in cats)
    for credits, options in sorted(choosers, key=lambda x: len(x[1])):
        new = dict(states)
        for needs, left in states.items():
            for option in options:
                got = give((needs, left), credits, *option)
                if got and got[1] > new.get(got[0], -1):
                    new[got[0]] = got[1]
        states = new
        if done in states:
            return True
    return done in states


def starting_needs(data, choice, completed):
    """The options the plan must hold, in order (specs/starting-course.md, section 2)."""
    needs = []
    for point in data["degree"].get("starting_points", []):
        options = point["options"]
        ids = [o["course"] for o in options]
        chosen = ids.index((choice or {}).get(point["id"], point["default"]))
        done = [False] * len(options)
        for j in range(len(options) - 1, -1, -1):
            own = {ids[j], *options[j].get("done_by", [])} & completed
            done[j] = bool(own) or (j + 1 < len(options) and done[j + 1])
        needs.append([ids[j] for j in range(chosen, len(ids)) if not done[j]])
    return needs


def as_today(req, have):
    """A sequence as the `all_of` of the first option the courses hold (CS mathematics)."""
    if req["type"] != "sequence":
        return req
    option = next((o for o in req["options"] if all(set(slot) & have for slot in o["slots"])),
                  req["options"][0])
    out = {"type": "all_of", "name": req.get("name", req["id"]),
           "courses": [next((c for c in slot if c in have), slot[0]) for slot in option["slots"]]}
    if req.get("own_courses"):
        out["own_courses"] = True
    return out


def admission_opens(data, courses, plan, path, completed):
    """(waiting, the first quarter a major-only course may be in, or None)."""
    if "admission" not in data["degree"]:
        return False, None
    degree_id = data["degree"].get("id")
    entry = next(p for p in data["degree"]["admission"]["paths"] if p["id"] == path)
    if "starts" not in entry or any(
            degree_id in courses[c].get("majors_only", []) for c in completed):
        return False, None
    overlaps = overlap_map(courses)
    have, slots = set(completed), []
    credits = sum(courses[c]["credits"] for c in completed)
    begin = tkey(plan.get("start", START))
    for quarter in [None, *plan["quarters"]]:
        if quarter is not None:
            have |= set(quarter["courses"])
            slots += quarter["slots"]
            credits += sum(courses[c]["credits"] for c in quarter["courses"])
            credits += data.get("gen_ed", {}).get("slot_credits", 0) * len(quarter["slots"])
        if not all(met(r, have, courses, overlaps, completed) for r in entry.get("requirements", [])):
            continue
        if credits < entry.get("min_credits", 0):
            continue
        if entry.get("gen_ed"):
            sub = dict(data["gen_ed"], categories=[
                c for c in data["gen_ed"]["categories"] if c["code"] in entry["gen_ed"]])
            if not gen_ed_met(sub, courses, sorted(have), slots, set()):
                continue
        finished = None if quarter is None else tkey(quarter["term"])
        first = begin if finished is None else max(begin, finished)
        for t in range(first + 1, first + 40):
            for start in entry["starts"]:
                if start["starts"] != term_of(t)[:2]:
                    continue
                last = next(k for k in range(t - 1, t - 5, -1)
                            if term_of(k)[:2] == start["done_by"])
                if finished is None or last >= finished:
                    return True, term_of(t)
    return True, None


def problems(data, courses, plan, completed=(), path=None, starting=None, max_credits=18,
             include_summer=False, start=START, end=END, check_total=True, check_credits=True,
             first_only=False):
    """Everything that is wrong with `plan` (a to_dict() dict), as a list of strings."""
    completed = set(completed)
    path = path or data["degree"].get("admission", {}).get("default")
    overlaps = overlap_map(courses)
    plan = dict(plan, start=start)
    bad = []
    planned = [c for q in plan["quarters"] for c in q["courses"]]
    unknown = [c for c in planned if c not in courses]
    if unknown:
        return [f"unknown courses {unknown}"]
    if len(planned) != len(set(planned)):
        bad.append("a course is planned twice")
    if completed & set(planned):
        bad.append(f"completed courses planned again: {sorted(completed & set(planned))}")
    gen_ed = data.get("gen_ed")
    slot_credits = gen_ed["slot_credits"] if gen_ed else 0

    have, slots, previous, when = set(completed), [], None, {}
    # section 5b: a *planned* honors course meets a prerequisite only for a student who completed one
    honors_student = bool(stood_in_for(courses, completed))
    for q in plan["quarters"]:
        key = tkey(q["term"])
        if not tkey(start) <= key <= tkey(end):
            bad.append(f"{q['term']} is outside the window")
        if previous is not None and key <= previous:
            bad.append("quarters are out of order")
        previous = key
        if not include_summer and q["term"].startswith("SU") and (q["courses"] or q["slots"]):
            bad.append(f"{q['term']}: a summer quarter is used")
        for cid in q["courses"]:
            when[cid] = key
            if q["term"][:2] not in courses[cid]["offered"]:
                bad.append(f"{cid} is not offered in {q['term']}")
            for group in courses[cid]["prereqs"]:
                stood = stood_in_for(courses, have if honors_student else completed)
                if not (have | stood) & set(group):
                    bad.append(f"{cid} in {q['term']} lacks one of {group} before it")
        credits = sum(courses[c]["credits"] for c in q["courses"]) + slot_credits * len(q["slots"])
        if check_credits and credits != q["credits"]:
            bad.append(f"{q['term']} says {q['credits']} credits, recounted {credits}")
        if credits > max_credits:
            bad.append(f"{q['term']} has {credits} credits, limit {max_credits}")
        have |= set(q["courses"])
        slots += q["slots"]

    for a, b in overlapping_pairs(courses, plan, completed, requirement_lists(data)):
        bad.append(f"overlapping courses: {a} and {b}")
    for cid in planned:
        if cid in stood_in_for(courses, completed):
            bad.append(f"{cid} is planned although its honors version is completed")

    order = sorted(completed, key=lambda c: (-courses[c]["credits"], c)) + planned
    counted = counted_once(order, overlaps)
    if gen_ed and check_total:
        total = sum(courses[c]["credits"] for c in counted) + slot_credits * len(slots)
        if total < gen_ed["total_credits"]:
            bad.append(f"only {total} of {gen_ed['total_credits']} credits")

    waiting, opens = admission_opens(data, courses, plan, path, completed)
    requirements = list(data["degree"]["requirements"])
    if waiting:
        entry = next(p for p in data["degree"]["admission"]["paths"] if p["id"] == path)
        requirements += entry.get("requirements", [])
    requirements = [as_today(r, have) for r in requirements]
    labeled = [r for r in requirements if r.get("own_courses")]
    for req in requirements:
        if not req.get("own_courses") and not met(req, have, courses, overlaps, completed):
            bad.append(f"requirement not met: {req.get('name', req['courses'])}")
    if labeled and not labeled_assignment(labeled, have, courses, overlaps):
        bad.append("the labeled requirements can't be met with each course serving one of them")

    if first_only and bad:
        return bad
    for needs in starting_needs(data, starting, completed):
        missing = [c for c in needs if c not in when]
        if missing:
            bad.append(f"starting courses missing: {missing}")
        elif any(when[a] >= when[b] for a, b in zip(needs, needs[1:])):
            bad.append(f"starting courses out of order: {needs}")

    if first_only and bad:
        return bad
    if gen_ed:
        required = {c for r in data["degree"]["requirements"] for c in as_today(r, have)["courses"]}
        if not gen_ed_met(gen_ed, courses, counted, slots, required):
            bad.append("gen-ed is not met (with the department limit)")

    degree_id = data["degree"].get("id")
    for cid in planned:
        only = courses[cid].get("majors_only")
        if only is None:
            continue
        if degree_id not in only:
            bad.append(f"{cid} is only for {only}")
        elif waiting and (opens is None or when[cid] < tkey(opens)):
            bad.append(f"{cid} is planned before the major opens ({opens})")
    return bad


def without(plan, cid):
    out = copy.deepcopy(plan)
    for q in out["quarters"]:
        if cid in q["courses"]:
            q["courses"].remove(cid)
    return out


def removable(data, courses, plan, check_total=True, **kw):
    """Planned courses without which everything would still be right (AC-34 b). With
    check_total=False, elective slots may make up the credits of the removed course."""
    return [cid for q in plan["quarters"] for cid in q["courses"]
            if not problems(data, courses, without(plan, cid), check_total=check_total,
                            check_credits=False, first_only=True, **kw)]


def overlapping_pairs(courses, plan, completed, requirements=()):
    """The overlapping pairs of a plan that AC-34 (a) forbids. Two planned courses: always. A
    planned course and a completed one: if the completed one has `counts_as` for it, or if every
    requirement and prerequisite group the planned course could be needed for names a completed
    course."""
    overlaps = overlap_map(courses)
    planned = [c for q in plan["quarters"] for c in q["courses"]]
    done = set(completed)
    found = set()
    for cid in planned:
        needs = [r["courses"] for r in requirements if cid in r["courses"]]
        needs += [g for c in planned for g in courses[c]["prereqs"] if cid in g]
        covered = bool(needs) and all(done & set(n) for n in needs)
        for other in overlaps.get(cid, set()):
            if other in planned:
                found.add(tuple(sorted((cid, other))))
            elif other in done and (courses[other].get("counts_as") == cid or covered):
                found.add(tuple(sorted((cid, other))))
    return sorted(found)


def random_completed(rng, courses, pool):
    """A random set of completed courses with the prerequisites of each."""
    chosen = set()

    def add(cid):
        if cid in chosen:
            return
        chosen.add(cid)
        for group in courses[cid]["prereqs"]:
            if not chosen & set(group):
                add(rng.choice(group))

    top = rng.choice([4, 8, 12, len(pool) // 3, len(pool) // 2])
    for cid in rng.sample(pool, rng.randint(1, max(1, min(top, len(pool))))):
        add(cid)
    return sorted(chosen)


# ---------------------------------------------------------------- planner (used to make plans)

@lru_cache(maxsize=None)
def catalog(major):
    from advisor.planner import load_catalog

    assert PATHS_BY_MAJOR[major].is_file(), f"the degree file of {major} does not exist yet"
    return load_catalog(PATHS_BY_MAJOR[major])


def build(major, path=None, math="MATH 124", completed=(), max_credits=18, **kw):
    """The planner's Plan for a real major."""
    from advisor.planner import make_plan

    if path is not None:
        kw["admission"] = path
    if major in NEW and math is not None:
        kw["starting_points"] = {"math": math}
    return make_plan(catalog(major), START, END, completed=list(completed),
                     max_credits=max_credits, **kw)


def recount(major, plan, path=None, math="MATH 124", completed=(), **kw):
    return problems(degree_file(major), all_courses(), plan.to_dict(), completed=completed,
                    path=path, starting={"math": math} if major in NEW else None, **kw)


def planned_ids(plan):
    return [c for q in plan.quarters for c in q.courses]


def quarter_of(plan, cid):
    return next(q.term for q in plan.quarters if cid in q.courses)


def every_new_path():
    return [(m, p) for m in NEW for p in ADMISSION_PATHS[m]]
