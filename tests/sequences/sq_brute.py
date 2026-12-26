"""AC-12: the picking rule of section 1 and a plan checker, written again from the spec, and a
generator of random small catalogs. Nothing here uses planner code."""
import copy
import random
from itertools import product

ORDER = ["WI", "SP", "SU", "AU"]


def tkey(term):
    return int(term[2:]), ORDER.index(term[:2])


def flat(option):
    return [course for slot in option["slots"] for course in slot]


def stand_ins(courses, ids):
    return {courses[x]["counts_as"] for x in ids if x in courses and "counts_as" in courses[x]}


# ---------------------------------------------------------------- section 1

def allowed_options(req, completed, choice=None):
    """Step 2: the given choice; else the first choice's options, unless a completed course
    (itself) is in some option but in no option of the first choice."""
    options = req["options"]
    if choice is not None:
        return [o for o in options if o.get("choice") == choice]
    if "choices" not in req:
        return list(options)
    first = [o for o in options if o["choice"] == req["choices"][0]["id"]]
    outside = {x for o in options for x in flat(o)} - {x for o in first for x in flat(o)}
    return list(options) if outside & set(completed) else first


def ranked(courses, req, completed, choice=None):
    """The candidates of step 4, in the order of step 5: the first is the first pick."""
    done = set(completed)
    stand = stand_ins(courses, done)

    def left(option):
        return sum(courses[slot[0]]["credits"] for slot in option["slots"]
                   if not any(x in done or x in stand for x in slot))

    def own(option):
        return sum(courses[x]["credits"] for x in set(flat(option)) & done)

    allowed = allowed_options(req, completed, choice)
    default = allowed[0]
    candidates = [default] + [o for o in allowed[1:]
                              if any(x in done and x not in flat(default) for x in flat(o))]
    order = req["options"]
    return sorted(candidates, key=lambda o: (left(o), -own(o), order.index(o)))


def pick(courses, req, completed, choice=None):
    return ranked(courses, req, completed, choice)[0]


# ---------------------------------------------------------------- step 6

MORE = 5  # "At most 5 combinations are tried after the first picks"


def combinations(content, completed, sequences=None):
    """The combinations of candidates step 6 tries, {sequence id: option}, the first picks first:
    by the sum of the positions, then by the positions in the order of the data (the last one
    changes first); at most MORE after the first picks."""
    seqs = [r for r in content["degree"]["requirements"] if r["type"] == "sequence"]
    orders = [ranked(content["courses"], r, completed, (sequences or {}).get(r["id"]))
              for r in seqs]
    positions = sorted(product(*(range(len(o)) for o in orders)), key=lambda p: (sum(p), p))
    return [{r["id"]: orders[i][p[i]] for i, r in enumerate(seqs)} for p in positions[:1 + MORE]]


def only(content, picked):
    """The catalog in which each sequence of the degree can only be the picked option: it is there
    twice, so no other option is a candidate, and the questions are gone."""
    out = copy.deepcopy(content)

    def twice(options, oid):
        (found,) = [o for o in options if o["id"] == oid]
        found = {k: v for k, v in found.items() if k != "choice"}
        return [found, dict(found, id=found["id"] + "-copy")]

    for req in out["degree"]["requirements"]:
        if req["type"] == "sequence":
            req.pop("question", None)
            req.pop("choices", None)
            req["options"] = twice(req["options"], picked[req["id"]]["id"])
    for path in out["degree"].get("admission", {}).get("paths", []):
        for req in path.get("requirements", []):
            if req["type"] == "sequence" and req["id"] in picked:
                first = twice(req["options"], picked[req["id"]]["id"])[0]
                req["options"] = [first, dict(first, id=first["id"] + "-copy")]
    return out


def unneeded_fewer(courses, mine, theirs, completed):
    """"A sequence may plan fewer courses than the same requirements written by hand, never more":
    True if `mine` is a strict subset of `theirs` and every missing course is a prerequisite
    alternative that the smaller plan doesn't need."""
    mine, theirs, done = set(mine), set(theirs), set(completed)
    if not mine < theirs:
        return False
    met = mine | done | stand_ins(courses, done)
    for x in theirs - mine:
        uses = [(y, g) for y in theirs for g in courses[y]["prereqs"] if x in g and len(g) > 1]
        # also a prerequisite that only another missing course needed
        uses += [(y, g) for y in theirs - mine for g in courses[y]["prereqs"] if g == [x]]
        if not uses or any(y in mine and not set(g) & met for y, g in uses):
            return False
    return True


def as_today(option, name, label):
    """The requirements the picked option is replaced by."""
    out = []
    ones = [slot[0] for slot in option["slots"] if len(slot) == 1]
    if ones:
        out.append({"name": name, "type": "all_of", "courses": ones, **label})
    for slot in option["slots"]:
        if len(slot) > 1:
            out.append({"name": name, "type": "n_of", "n": 1, "courses": list(slot),
                        "suggested": [slot[0]], **label})
    return out


def expand(content, completed, sequences=None, used=None):
    """(the catalog with every sequence replaced, {sequence id: picked option})."""
    out = copy.deepcopy(content)
    courses, picked, reqs = out["courses"], {}, []
    for req in out["degree"]["requirements"]:
        if req["type"] != "sequence":
            reqs.append(req)
            continue
        option = (used[req["id"]] if used else
                  pick(courses, req, completed, (sequences or {}).get(req["id"])))
        picked[req["id"]] = option
        label = {"own_courses": True} if req.get("own_courses") else {}
        reqs += as_today(option, req["name"], label)
    out["degree"]["requirements"] = reqs
    for path in out["degree"].get("admission", {}).get("paths", []):
        if "requirements" not in path:
            continue
        new = []
        for req in path["requirements"]:
            if req["type"] != "sequence":
                new.append(req)
                continue
            if req["id"] in picked:
                (option,) = [o for o in req["options"] if o["id"] == picked[req["id"]]["id"]]
            else:
                option = pick(courses, req, completed)
            new += as_today(option, req["id"], {})
        path["requirements"] = new
    return out, picked


# ---------------------------------------------------------------- is a plan valid?

def share_out(content, have, completed):
    """Can every labeled requirement of an expanded catalog get its own courses? (matching)"""
    courses = content["courses"]
    stand = stand_ins(courses, completed)
    units = []
    for req in content["degree"]["requirements"]:
        if not req.get("own_courses"):
            continue
        if req["type"] == "all_of":
            for course in req["courses"]:
                units.append([x for x in have if x == course or
                              (x in completed and courses[x].get("counts_as") == course)]
                             if course in have or course in stand else [])
        else:
            units += [[x for x in req["courses"] if x in have]] * req["n"]
    owner = {}

    def place(i, seen):
        for course in units[i]:
            if course not in seen:
                seen.add(course)
                if course not in owner or place(owner[course], seen):
                    owner[course] = i
                    return True
        return False

    return all(place(i, set()) for i in range(len(units)))


def problems(content, completed, rows, *, max_credits, start, end, include_summer=False,
             sequences=None, opens=None, used=None):
    """Why the plan [(term, [courses])] is wrong for `content` (with sequences); [] if it isn't."""
    courses = content["courses"]
    expanded, picked = expand(content, completed, sequences, used)
    done = {x for x in completed if x in courses}
    planned = [x for _, row in rows for x in row]
    new = set(planned)
    have = done | new
    out = []

    terms = [t for t, _ in rows]
    if terms != sorted(set(terms), key=tkey):
        out.append("quarters repeated or out of order")
    if len(planned) != len(new):
        out.append("a course twice")
    if new & done:
        out.append("a completed course is planned again")
    honors_student = bool(stand_ins(courses, done))
    before = set(done)
    for term, row in rows:
        if not tkey(start) <= tkey(term) <= tkey(end):
            out.append(f"{term} is outside the window")
        if term.startswith("SU") and row and not include_summer:
            out.append("summer")
        if sum(courses[x]["credits"] for x in row) > max_credits:
            out.append(f"too many credits in {term}")
        stand = stand_ins(courses, before if honors_student else ())
        for course in row:
            if term[:2] not in courses[course]["offered"]:
                out.append(f"{course} is not offered in {term}")
            for group in courses[course]["prereqs"]:
                if not any(x in before or x in stand for x in group):
                    out.append(f"{course} before its prerequisite {group}")
        before |= set(row)

    filled = stand_ins(courses, done)
    for sid, option in picked.items():
        for slot in option["slots"]:
            if not any(x in have or x in filled for x in slot):
                out.append(f"{sid}: the picked option {option['id']} lacks {slot}")
    for req in expanded["degree"]["requirements"]:
        if req["type"] == "all_of":
            lacking = [x for x in req["courses"] if x not in have and x not in filled]
            if lacking:
                out.append(f"all_of lacks {lacking}")
        elif sum(x in have for x in req["courses"]) < req["n"]:
            out.append(f"n_of {req['courses']} is not met")
    if not share_out(expanded, have, done):
        out.append("a course is used for two labeled requirements")

    # Nothing from anywhere else: every planned course has a reason.
    admission = [r for p in expanded["degree"].get("admission", {}).get("paths", [])
                 for r in p.get("requirements", [])]
    listed = {x for r in expanded["degree"]["requirements"] + admission for x in r["courses"]}
    prerequisites = {x for y in new for group in courses[y]["prereqs"] for x in group}
    for course in sorted(new - listed - prerequisites):
        out.append(f"{course} is planned without a reason")
    # One course per slot, none for a filled slot, unless something else names the course.
    elsewhere = {x for r in content["degree"]["requirements"] + admission
                 if r["type"] != "sequence" for x in r["courses"]} | prerequisites
    for sid, option in picked.items():
        others = {x for other, o in picked.items() if other != sid for x in flat(o)}
        # A labeled sequence can't use a completed course that another labeled requirement takes.
        labels = {r.get("id") for r in content["degree"]["requirements"] if r.get("own_courses")}
        claimed = set()
        if sid in labels:
            claimed = {x for other, o in picked.items() if other != sid and other in labels
                       for x in flat(o)}
            claimed |= {x for r in content["degree"]["requirements"]
                        if r["type"] != "sequence" and r.get("own_courses") for x in r["courses"]}
        for slot in option["slots"]:
            extra = [x for x in slot if x in new and x not in elsewhere and x not in others]
            room = 0 if any((x in done and x not in claimed) or x in filled for x in slot) else 1
            if len(extra) > room:
                out.append(f"{sid}: {extra} planned for the slot {slot}")
    for course in new:
        if set(courses[course].get("overlaps", [])) & new:
            out.append(f"{course} overlaps another planned course")

    # Admission: majors_only courses come once the major has opened, after the path's courses.
    gated = [(t, x) for t, row in rows for x in row if courses[x].get("majors_only")]
    if gated:
        earlier = done | {x for t, row in rows if opens and tkey(t) < tkey(opens) for x in row}
        for term, course in gated:
            if opens is None or tkey(term) < tkey(opens):
                out.append(f"{course} before the major opens")
        for req in admission:
            need = req["courses"] if req["type"] == "all_of" else None
            if need and not all(x in earlier or x in stand_ins(courses, done) for x in need):
                out.append(f"the major opens before {need} are finished")
            if need is None and sum(x in earlier for x in req["courses"]) < req["n"]:
                out.append(f"the major opens before one of {req['courses']} is finished")
    return out


# ---------------------------------------------------------------- random catalogs

QUARTERS = ["AU", "WI", "SP", "SU"]


def course(rng, prereqs=(), credits=None, **extra):
    offered = QUARTERS
    if rng.random() < 0.3:
        offered = sorted(rng.sample(QUARTERS[:3], rng.randint(1, 2)), key=QUARTERS.index)
    return {"title": "T", "credits": credits or rng.choice([2, 3, 5, 5]),
            "prereqs": [list(g) for g in prereqs], "offered": list(offered),
            "offered_verified": True, "gen_ed": [], "source": "https://www.washington.edu/x",
            **extra}


PLAIN = [f"C {i}" for i in range(1, 11)]


def make_courses(rng):
    cs = {}
    for i, cid in enumerate(PLAIN):
        prereqs = []
        if i >= 3 and rng.random() < 0.25:
            earlier = PLAIN[:i] + ["M 1"]
            prereqs = [rng.sample(earlier, rng.choice([1, 1, 2]))]
        cs[cid] = course(rng, prereqs)
    cs["M 1"] = course(rng)
    cs["M 2"] = course(rng, [["M 1"]] if rng.random() < 0.5 else [])
    cs["H 1"] = course(rng, counts_as="M 1")
    cs["H 2"] = course(rng, [["H 1"]] if rng.random() < 0.5 else [], counts_as="M 2")
    cs["O 1"] = course(rng, overlaps=["O 2"])
    cs["O 2"] = course(rng)
    return cs


def make_option(rng, oid, pool):
    slots, used = [], set()
    if rng.random() < 0.2:
        family = rng.choice(["M", "H"])
        slots = [[f"{family} 1"], [f"{family} 2"]][:rng.randint(1, 2)]
    if rng.random() < 0.15:
        slots.append(["O 1", "O 2"] if rng.random() < 0.5 else ["O 2", "O 1"])
    for _ in range(rng.randint(0 if slots else 1, 3 - min(len(slots), 2))):
        free = [x for x in pool if x not in used]
        if len(free) < 2:
            break
        slot = rng.sample(free, 2 if rng.random() < 0.3 else 1)
        used |= set(slot)
        slots.append(slot)
    return {"id": oid, "label": f"Label {oid}", "slots": slots}


def make_catalog(seed):
    """(content, completed, sequences, max_credits), a function of the seed alone."""
    rng = random.Random(f"sequences-{seed}")
    cs = make_courses(rng)
    reqs = []
    for s in range(rng.choice([1, 2])):
        pool = rng.sample(PLAIN, rng.randint(5, 7))
        options = [make_option(rng, f"o{s}{i}", pool) for i in range(rng.randint(2, 4))]
        req = {"name": f"Sequence {s}", "type": "sequence", "id": f"s{s}", "options": options}
        if rng.random() < 0.6:
            req["question"] = f"Which s{s}?"
            req["choices"] = [{"id": "c0", "label": "C0"}, {"id": "c1", "label": "C1"}]
            for i, option in enumerate(options):
                option["choice"] = f"c{i}" if i < 2 else rng.choice(["c0", "c1"])
            if rng.random() < 0.35:  # the first option listed is of the second choice
                for option in options:
                    option["choice"] = {"c0": "c1", "c1": "c0"}[option["choice"]]
        if rng.random() < 0.4 and not any(x[0] in "MH" for o in options for x in flat(o)):
            req["own_courses"] = True
        reqs.append(req)
    for _ in range(rng.choice([0, 0, 1, 2])):
        if rng.random() < 0.4:
            req = {"name": "All", "type": "all_of", "courses": rng.sample(PLAIN, rng.randint(1, 2))}
        else:
            req = {"name": "Some", "type": "n_of", "n": rng.choice([1, 1, 2]),
                   "courses": rng.sample(PLAIN, rng.randint(2, 4))}
        if rng.random() < 0.3:
            req["own_courses"] = True
        reqs.insert(rng.randint(0, len(reqs)), req)
    content = {"courses": cs, "degree": {"name": "Random", "id": "made", "requirements": reqs}}
    repair_labels(content)

    if rng.random() < 0.25:
        cs["Z 1"] = course(rng)
        cs["Z 1"]["majors_only"] = ["made"]
        reqs.append({"name": "Upper", "type": "all_of", "courses": ["Z 1"]})
        path_reqs = [{"type": "sequence", "id": r["id"], "options": [
            {"id": o["id"], "slots": [list(o["slots"][0])]} for o in reversed(r["options"])]}
            for r in reqs if r["type"] == "sequence"]
        content["degree"]["admission"] = {"question": "In?", "default": "other", "paths": [
            {"id": "in", "label": "Yes"},
            {"id": "other", "label": "Not yet", "requirements": path_reqs,
             "starts": [{"starts": "AU", "done_by": "SP"}, {"starts": "WI", "done_by": "AU"},
                        {"starts": "SP", "done_by": "WI"}]}]}

    ids = sorted(x for x in cs if x != "Z 1")
    seqs = [r for r in reqs if r["type"] == "sequence"]
    kind = rng.random()
    completed = set()
    if kind > 0.2:
        completed = {x for x in ids if rng.random() < rng.choice([0.08, 0.2, 0.4])}
    if kind > 0.6:
        option = rng.choice(rng.choice(seqs)["options"])
        part = rng.choice([1, max(1, len(option["slots"]) // 2), len(option["slots"])])
        completed |= {rng.choice(slot) for slot in rng.sample(option["slots"], part)}
    completed = sorted(completed)
    rng.shuffle(completed)
    sequences = {r["id"]: rng.choice(["c0", "c1"]) for r in seqs
                 if "question" in r and rng.random() < 0.5}
    return content, completed, sequences or None, rng.choice([10, 12, 15, 18])


def repair_labels(content):
    """Drop labels until the catalog is valid and every labeled requirement can be met."""
    reqs = content["degree"]["requirements"]
    named = set()
    for req in reqs:
        if req["type"] == "all_of" and req.get("own_courses"):
            if named & set(req["courses"]):
                del req["own_courses"]
            else:
                named |= set(req["courses"])
    for req in reqs:
        if req["type"] == "sequence" and req.get("own_courses"):
            mine = {slot[0] for o in req["options"] for slot in o["slots"] if len(slot) == 1}
            if named & mine:
                del req["own_courses"]
            else:
                named |= mine
    # every combination of picked options must be able to share out all courses
    seqs = [r for r in reqs if r["type"] == "sequence"]

    def combos(i, chosen):
        if i == len(seqs):
            yield chosen
            return
        for option in seqs[i]["options"]:
            yield from combos(i + 1, {**chosen, seqs[i]["id"]: option})

    for chosen in combos(0, {}):
        flatreqs = []
        for req in reqs:
            if req["type"] == "sequence":
                label = {"own_courses": True} if req.get("own_courses") else {}
                flatreqs += as_today(chosen[req["id"]], req["name"], label)
            else:
                flatreqs.append(req)
        expanded = {"courses": content["courses"], "degree": {"requirements": flatreqs}}
        if not share_out(expanded, set(content["courses"]), set()):
            for req in reqs:
                req.pop("own_courses", None)
            return
