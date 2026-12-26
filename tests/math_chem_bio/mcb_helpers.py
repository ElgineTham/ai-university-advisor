"""The independent recounter of tests/econ_physics/ep_helpers.py, extended with the `sequence`
requirement of specs/math-chem-bio.md, section 1. Nothing above "planner" uses the planner or the
catalog loader.

A sequence is counted the way the spec defines it: pick the option (rules 1 to 5 of section 1),
replace the sequence by one `all_of` with its one-course slots and one `n_of` per slot with several
courses, and recount that with ep_helpers. So "a plan plus completed courses holds one whole option"
is checked for the option the spec picks."""
import copy
from functools import lru_cache
from itertools import product

import ep_helpers as ep
from real_catalog import closure, listed

NEW = ["biology", "chemistry", "math"]
MAJORS = ["biology", "chemistry", "cs", "econ", "hcde", "math", "physics"]
for _m in MAJORS:
    ep.PATHS_BY_MAJOR.setdefault(_m, ep.DEGREES / f"{_m}.json")
ALL_PATHS = [ep.PATHS_BY_MAJOR[m] for m in MAJORS]
SHORT = dict(ep.SHORT, biology="Biology", chemistry="Chemistry", math="Mathematics")
FOREIGN = dict(ep.FOREIGN, biology=15, chemistry=15, math=15)
ADMISSION_PATHS = {"math": ["admitted", "standard", "early"], "chemistry": ["admitted", "other"],
                   "biology": ["admitted", "other"]}
DEFAULT_PATH = {"math": "standard", "chemistry": "other", "biology": "other"}
MATH_STARTS = ["MATH 124", "MATH 120"]
CHEM_STARTS = ["CHEM 142", "CHEM 110"]
CHOICES = [None, "full", "middle", "short"]  # Biology's chemistry question
BASE_COMMIT = "4bb5066"  # the last commit before this spec
START, END = "AU2026", "SP2030"

SEQUENCE_SENTENCE = ("Complete one whole sequence. Courses from different sequences can't be "
                     "combined.")

all_courses = ep.all_courses
degree_file = ep.degree_file
span = ep.span
level = ep.level
department = ep.department


def git_show(path):
    """A file as it was before this spec."""
    import subprocess

    return subprocess.run(["git", "-C", str(ep.ROOT), "show", f"{BASE_COMMIT}:{path}"],
                          check=True, capture_output=True).stdout.decode("utf-8")


def git_files(folder):
    import subprocess

    out = subprocess.run(["git", "-C", str(ep.ROOT), "ls-tree", "--name-only", BASE_COMMIT,
                          folder + "/"], check=True, capture_output=True, text=True).stdout
    return out.splitlines()


# ---------------------------------------------------------------- a faster, equal overlap helper

def _independent_sets(ids, overlaps):
    """Same answer as ep_helpers._independent_sets (every largest way to keep courses so that no
    two kept ones overlap), one connected group of clashing courses at a time: with a honors and a
    regular version of many courses completed, trying all 2^n subsets at once takes too long."""
    ids = list(ids)
    present = set(ids)
    near = {c: overlaps.get(c, set()) & present for c in ids}
    free = [c for c in ids if not near[c]]
    seen, groups = set(), []
    for c in ids:
        if near[c] and c not in seen:
            stack, group = [c], []
            seen.add(c)
            while stack:
                x = stack.pop()
                group.append(x)
                for y in near[x] - seen:
                    seen.add(y)
                    stack.append(y)
            groups.append(sorted(group))
    choices = []
    for group in groups:
        found = []
        for bits in product((True, False), repeat=len(group)):
            kept = {c for c, b in zip(group, bits) if b}
            if any(near[c] & kept for c in kept):
                continue
            if any(not near[c] & kept for c in group if c not in kept):
                continue
            found.append(sorted(kept))
        choices.append(found)
    return [free + [c for part in combo for c in part] for combo in product(*choices)]


ep._independent_sets = _independent_sets


# ---------------------------------------------------------------- sequences

def sequences(data):
    """The sequence requirements of the degree itself."""
    return [r for r in data["degree"]["requirements"] if r["type"] == "sequence"]


def sequence(major, sid):
    (found,) = [r for r in sequences(degree_file(major)) if r["id"] == sid]
    return found


def option(req, oid):
    (found,) = [o for o in req["options"] if o["id"] == oid]
    return found


def courses_of(opt):
    return {c for slot in opt["slots"] for c in slot}


def filled(slot, completed, courses):
    """Rule 1: a slot is filled by a completed course of it, or by one that counts as one."""
    completed = set(completed)
    return bool(set(slot) & (completed | ep.stood_in_for(courses, completed)))


def credits_left(opt, completed, courses):
    return sum(courses[s[0]]["credits"] for s in opt["slots"] if not filled(s, completed, courses))


def expected_option(req, completed, courses, choice=None):
    """Rules 1 to 5 of section 1: the option the spec picks (the first pick)."""
    return ranked_options(req, completed, courses, choice)[0]


def ranked_options(req, completed, courses, choice=None):
    """The candidates of step 4 in the order of step 5."""
    completed = set(completed)
    allowed = [o for o in req["options"] if choice is None or o.get("choice") == choice]
    if choice is None and req.get("choices"):  # rule 2: the first choice, unless they left it
        first = req["choices"][0]["id"]
        inside = [o for o in req["options"] if o["choice"] == first]
        outside = set().union(*(courses_of(o) for o in req["options"])) - set().union(
            *(courses_of(o) for o in inside))
        if not completed & outside:
            allowed = inside
    default = allowed[0]
    candidates = [default] + [o for o in allowed[1:]
                              if completed & (courses_of(o) - courses_of(default))]
    return sorted(candidates, key=lambda o: (
        credits_left(o, completed, courses),
        -sum(courses[c]["credits"] for c in completed & courses_of(o)),
        req["options"].index(o)))


def picked(data, completed, courses, choice=None):
    """{sequence id: option id} for the degree. `choice`: {sequence id: choice id}."""
    choice = choice or {}
    return {r["id"]: expected_option(r, completed, courses, choice.get(r["id"]))["id"]
            for r in sequences(data)}


def _replace(req, picks, completed, courses):
    """Today's requirements for one option of a sequence."""
    opt = option(req, picks[req["id"]])
    extra = {"own_courses": True} if req.get("own_courses") else {}
    name = req.get("name", req["id"])
    one, out = [], []
    for slot in opt["slots"]:
        if filled(slot, completed, courses) and not set(slot) & set(completed):
            continue  # filled through counts_as: nothing left to name
        if len(slot) == 1:
            one.append(slot[0])
        else:
            out.append({"type": "n_of", "n": 1, "name": name, "courses": list(slot),
                        "suggested": [slot[0]], **extra})
    # one rule per one-course slot: the same as one all_of, but ep_helpers' overlap rule then
    # doesn't take another slot's completed course as a stand-in for this one
    return [{"type": "all_of", "name": name, "courses": [c], **extra} for c in one] + out


def expand(data, picks, completed, courses):
    """The degree with every sequence replaced by the picked option, and no starting points (the
    tests check starting courses themselves: a starting point may change nothing, section 3)."""
    def swap(reqs):
        whole = [x for r in reqs for x in (
            _replace(r, picks, completed, courses) if r["type"] == "sequence" else [r])]
        # likewise for the all_of rules of the files (Chemistry's physical chemistry)
        return [x for r in whole for x in (
            [dict(r, courses=[c]) for c in r["courses"]] if r["type"] == "all_of" else [r])]

    out = copy.deepcopy(data)
    degree = out["degree"]
    degree["requirements"] = swap(degree["requirements"])
    for path in degree.get("admission", {}).get("paths", []):
        if "requirements" in path:
            path["requirements"] = swap(path["requirements"])
    degree["starting_points"] = []
    return out


# ---------------------------------------------------------------- the recount

def step_6_picks(major, completed, choice, fits):
    """Step 6: {sequence id: option id} of the first combination of candidates that fits, in the
    order of the sum of the positions, then the order in the data; at most 5 after the first
    picks. `fits(catalog content)` says whether the request has a plan on a catalog. None fits: the
    first picks."""
    from advisor.catalog_files import read_catalog

    data, courses = degree_file(major), all_courses()
    seqs = sequences(data)
    orders = [ranked_options(r, completed, courses, (choice or {}).get(r["id"])) for r in seqs]
    positions = sorted(product(*(range(len(o)) for o in orders)), key=lambda p: (sum(p), p))
    every = [{r["id"]: orders[i][p[i]]["id"] for i, r in enumerate(seqs)} for p in positions[:6]]
    if len(every) == 1:
        return every[0]
    whole = read_catalog(ep.PATHS_BY_MAJOR[major])
    return next((p for p in every if fits(only(whole, p))), every[0])


def only(content, picks):
    """The catalog in which each sequence can only be the picked option: it is there twice, so no
    other option is a candidate, and the questions are gone."""
    out = copy.deepcopy(content)
    degree = out["degree"]
    reqs = list(degree["requirements"])
    for path in degree.get("admission", {}).get("paths", []):
        reqs += path.get("requirements", [])
    for req in reqs:
        if req["type"] != "sequence" or req["id"] not in picks:
            continue
        req.pop("question", None)
        req.pop("choices", None)
        found = {k: v for k, v in option(req, picks[req["id"]]).items() if k != "choice"}
        req["options"] = [found, dict(found, id=found["id"] + "-copy")]
    return out


def expanded(major, completed=(), choice=None):
    data, courses = degree_file(major), all_courses()
    return expand(data, picked(data, completed, courses, choice), completed, courses)


def problems(major, plan, completed=(), path=None, choice=None, max_credits=18, data=None,
             courses=None, picks=None, **kw):
    """Everything wrong with a plan (a to_dict() dict) of a major, as a list of strings. `picks`:
    the options step 6 leaves, if they aren't the first picks."""
    courses = courses or all_courses()
    data = data or degree_file(major)
    whole = expand(data, picks or picked(data, completed, courses, choice), completed, courses)
    return ep.problems(whole, courses, plan, completed=completed, path=path,
                       max_credits=max_credits, **kw)


def requirement_lists_all(major):
    """Every requirement of the degree and its paths, sequences with all their courses."""
    return ep.requirement_lists(degree_file(major))


@lru_cache(maxsize=None)
def used_ids(major):
    return frozenset(ep.used_ids(major))


def starting_courses_needed(data, whole):
    """The courses of the starting points that change something (section 3): a point one of whose
    options' courses is named by the picked options or another requirement. These may be planned
    although no requirement names them."""
    named = {c for r in ep.requirement_lists(whole) for c in r["courses"]}
    out = set()
    for point in data["degree"].get("starting_points", []):
        ids = {o["course"] for o in point["options"]}
        if ids & named:
            out |= ids
    return out


def removable(major, plan, completed=(), path=None, choice=None, max_credits=18, picks=None):
    """Planned courses without which everything would still be right (elective slots may make up
    their credits), apart from starting courses."""
    courses = all_courses()
    data = degree_file(major)
    whole = expand(data, picks or picked(data, completed, courses, choice), completed, courses)
    exempt = starting_courses_needed(data, whole)
    found = ep.removable(whole, courses, plan, check_total=False, completed=completed, path=path,
                         max_credits=max_credits)
    return [c for c in found if c not in exempt]


def planned(plan):
    """The planned course ids of a Plan or of its dict."""
    quarters = plan["quarters"] if isinstance(plan, dict) else [
        {"courses": q.courses} for q in plan.quarters]
    return [c for q in quarters for c in q["courses"]]


def when(plan, cid):
    """The quarter of a planned course, as a sortable number. `plan` is a dict."""
    (term,) = [q["term"] for q in plan["quarters"] if cid in q["courses"]]
    return ep.tkey(term)


# ---------------------------------------------------------------- random completed courses

def random_case(rng, major):
    """A set of completed courses that may hold partly completed sequences, honors courses,
    courses of two different sequences and any other course of the major (prerequisites added for
    some). Returns (completed, the kinds it was built from)."""
    courses = all_courses()
    pool = sorted(used_ids(major))
    done, kinds = set(), set()
    if rng.random() < 0.55:
        done |= set(ep.random_completed(rng, courses, pool))
        kinds.add("random")
    for req in sequences(degree_file(major)):
        roll = rng.random()
        if roll < 0.35:
            opt = rng.choice(req["options"])
            slots = opt["slots"]
            done |= {rng.choice(s) for s in rng.sample(slots, rng.randint(1, max(1, len(slots) - 1)))}
            kinds.add("partial")
        elif roll < 0.45:
            done |= {rng.choice(s) for s in rng.choice(req["options"])["slots"]}
            kinds.add("whole")
        elif roll < 0.60:
            first, second = rng.sample(req["options"], 2)
            for opt in (first, second):
                slots = opt["slots"]
                done |= {rng.choice(s) for s in rng.sample(slots, rng.randint(1, len(slots)))}
            kinds.add("mixed")
    honors = [c for c in pool if "counts_as" in courses[c]
              or c in ("CHEM 145", "CHEM 155", "CHEM 165", "CHEM 257", "CHEM 258")]
    if honors and rng.random() < 0.3:
        done |= set(rng.sample(honors, rng.randint(1, min(3, len(honors)))))
    if done & set(honors):
        kinds.add("honors")
    return sorted(done), kinds


# ---------------------------------------------------------------- planner (used to make plans)

def catalog(major):
    return ep.catalog(major)


def build(major, path=None, completed=(), choice=None, math="MATH 124", chem="CHEM 142",
          max_credits=18, start=START, end=END):
    """The planner's Plan for a real major."""
    from advisor.planner import make_plan

    kw = {}
    if path is not None:
        kw["admission"] = path
    if major in NEW:
        points = {"math": math} if major == "math" else {"math": math, "chemistry": chem}
        kw["starting_points"] = points
    if choice is not None:
        kw["sequences"] = {"chemistry": choice}
    return make_plan(catalog(major), start, end, completed=list(completed),
                     max_credits=max_credits, **kw)


__all__ = ["ADMISSION_PATHS", "ALL_PATHS", "closure", "listed"]
