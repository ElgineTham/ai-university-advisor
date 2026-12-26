"""Raw-file readers and an independent recount for specs/hcde-data.md.

Nothing here uses the planner or the catalog loader to decide what is correct: the files are read
with `json` and every rule is counted again from the spec."""
import itertools
import json
import re
from urllib.parse import urlparse

from real_catalog import COURSES_DIR, REAL_PATH, ROOT, closure, listed

HCDE_PATH = REAL_PATH.parent / "hcde.json"
REPORT_PATH = REAL_PATH.parent / "hcde.verification.md"
DESCRIPTIONS = ROOT / "data" / "knowledge" / "course_descriptions.json"

PATHS = ("admitted", "engineering", "other")
START, END = "AU2026", "SP2030"
CORE = ["HCDE 302", "HCDE 303", "HCDE 308", "HCDE 310", "HCDE 313", "HCDE 321", "HCDE 322",
        "HCDE 351", "HCDE 492", "HCDE 493"]
PROGRAMMING = ["CSE 121", "CSE 122", "CSE 123", "CSE 142", "CSE 160"]
CORE_CHOICE = ["HCDE 315", "HCDE 316"]
CALCULUS = [("MATH 124", "MATH 134"), ("MATH 125", "MATH 135"), ("MATH 126", "MATH 136")]
HONORS = ["MATH 134", "MATH 135", "MATH 136"]
LEFT_OUT = ["BIOL 161", "BIOL 162", "STAT 290", "ESS 211", "FISH 250", "BIOL 250", "OCEAN 250"]
# Section 4: code -> credits.
GEN_ED = {"C": 5, "W": 7, "A&H": 10, "SSc": 10, "AoI": 10, "DIV": 5, "RSN": 0, "NSc": 0}
TWICE = ("W", "DIV")


def no_dups(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key: {key!r}")
        out[key] = value
    return out


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_dups)


def course_files():
    return sorted(COURSES_DIR.glob("*.json"))


def all_courses():
    out = {}
    for path in course_files():
        for cid, course in load(path).items():
            assert cid not in out, f"{cid} is in two files"
            out[cid] = course
    return out


def hcde():
    assert HCDE_PATH.is_file(), "the HCDE degree file does not exist"
    return load(HCDE_PATH)


def paths_by_id(data):
    return {p["id"]: p for p in data["degree"]["admission"]["paths"]}


def all_requirements(data):
    """The degree's requirements, then those of every admission path."""
    out = list(data["degree"]["requirements"])
    for path in data["degree"]["admission"]["paths"]:
        out.extend(path.get("requirements", []))
    return out


def hcde_ids():
    """The courses HCDE uses: listed in the degree or an admission path, plus prerequisites."""
    named = [c for r in all_requirements(hcde()) for c in r["courses"]]
    courses = all_courses()
    unknown = sorted(set(named) - set(courses))
    assert not unknown, f"HCDE names courses that are not in the data: {unknown}"
    return closure(courses, named)


def cs_ids():
    """The courses CS had before this spec."""
    named = [c for r in load(REAL_PATH)["degree"]["requirements"] for c in listed(r)]
    return closure(all_courses(), named)


def overlap_map(courses):
    """Overlaps work both ways, even if only one of the two lists the other."""
    out = {}
    for cid, course in courses.items():
        for other in course.get("overlaps", []):
            out.setdefault(cid, set()).add(other)
            out.setdefault(other, set()).add(cid)
    return out


def allowed_url(url):
    """The URL rule of specs/uw-cs-catalog-data.md."""
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme == "https" and (host == "washington.edu" or host.endswith(".washington.edu")):
        return True
    return (url.startswith("https://s3-us-west-2.amazonaws.com/www-cse-public/")
            and parsed.path.endswith(".pdf"))


def urls_in(value):
    if isinstance(value, str):
        return [u.rstrip(".,;:)|>`]") for u in re.findall(r"https?://\S+", value)]
    if isinstance(value, dict):
        return [u for k, v in value.items() for u in urls_in(k) + urls_in(v)]
    if isinstance(value, list):
        return [u for v in value for u in urls_in(v)]
    return []


# ---------------------------------------------------------------- plan recount

def term_key(term):
    return int(term[2:]), {"WI": 0, "SP": 1, "SU": 2, "AU": 3}[term[:2]]


def terms_of(plan):
    """{planned course: term}."""
    return {c: q.term for q in plan.quarters for c in q.courses}


def requirement_met(requirement, have, courses):
    picked = [c for c in requirement["courses"] if c in have]
    if requirement["type"] == "all_of":
        return len(picked) == len(requirement["courses"])
    if requirement["type"] == "n_of":
        return len(picked) >= requirement["n"]
    assert requirement["type"] == "credits", requirement
    return sum(courses[c]["credits"] for c in picked) >= requirement["min"]


def admission_done(plan, data, path_id, completed, courses):
    """The quarter in which the path's courses and gen-ed slots are all finished; None if they
    were finished before the start."""
    path = paths_by_id(data)[path_id]
    have = set(completed)
    slot_codes = []
    for quarter in [None, *plan.quarters]:
        if quarter is not None:
            have |= set(quarter.courses)
            slot_codes += list(quarter.slots)
        courses_done = all(requirement_met(r, have, courses) for r in path.get("requirements", []))
        gen_ed_done = all(
            5 * slot_codes.count(code)
            + sum(courses[c]["credits"] for c in have if code in courses[c]["gen_ed"])
            >= GEN_ED[code] for code in path.get("gen_ed", []))
        if courses_done and gen_ed_done:
            return quarter.term if quarter is not None else None
    raise AssertionError(f"the admission courses of {path_id!r} are never finished")


def earliest_opening(finished, done_by):
    """The first autumn after the start whose latest earlier `done_by` quarter isn't before
    `finished`."""
    year = 2027  # the plan starts in AU2026, so the first later autumn is AU2027
    while finished is not None and term_key(f"{done_by}{year}") < term_key(finished):
        year += 1
    return f"AU{year}"


def gen_ed_shortfall(data, courses, have, slot_codes):
    """[] if the gen-ed rules (with can_count_twice) are met, else (code, credits missing)."""
    categories = {c["code"]: c for c in data["gen_ed"]["categories"]}
    required = {c for r in data["degree"]["requirements"] for c in r["courses"]}
    base = {code: 5 * slot_codes.count(code) for code in GEN_ED}
    for code in TWICE:
        base[code] += sum(courses[c]["credits"] for c in have if code in courses[c]["gen_ed"])
    single = [code for code in GEN_ED if code not in TWICE and GEN_ED[code] > 0]
    missing = [(c, GEN_ED[c] - base[c]) for c in TWICE if base[c] < GEN_ED[c]]
    free = []  # (credits, categories): a course outside the requirements counts toward one
    for cid in sorted(have - required):
        labels = set(courses[cid]["gen_ed"])
        options = [code for code in single
                   if labels & set(categories[code].get("accepts", [code]))]
        if options:
            free.append((courses[cid]["credits"], options))
    best = None
    for choice in itertools.product(*(options for _, options in free)):
        got = dict(base)
        for (credits, _), code in zip(free, choice):
            got[code] += credits
        short = [(c, GEN_ED[c] - got[c]) for c in single if got[c] < GEN_ED[c]]
        if best is None or len(short) < len(best):
            best = short
        if not short:
            break
    return missing + (best or [])


def requirement_rows(data):
    """The degree's rules by requirement on HCDE's page (section 4). Rows of one list are parts of
    one requirement: {requirement: [rule, ...]}."""
    rules = data["degree"]["requirements"]

    def rule(predicate):
        (found,) = [r for r in rules if predicate(r)]
        return found

    def credit_rule(minimum):
        return rule(lambda r: r["type"] == "credits" and r["min"] == minimum)

    science = [r for r in rules if r["type"] == "credits" and r["min"] in (5, 15, 50)]
    assert sorted(r["min"] for r in science) == [5, 5, 15, 15, 50]
    return {
        "science": science,
        "fundamentals": [rule(lambda r: r["type"] == "n_of" and "CSE 121" in r["courses"]),
                         credit_rule(12)],
        "core": [rule(lambda r: r["type"] == "all_of")],
        "choice": [rule(lambda r: r["type"] == "n_of" and "HCDE 315" in r["courses"])],
        "electives": [credit_rule(20), credit_rule(28)],
        "experiential": [credit_rule(2)],
    }


def one_use_problem(data, courses, have):
    """'A course counts for only one major requirement, but some rows are parts of one
    requirement on HCDE's page, and a course counts for each of those' (section 4). Looks for a way
    to give each course one requirement so that every row of the table is met. None if there is
    one, else the courses that are on the lists of two requirements."""
    rows = requirement_rows(data)
    lists = {u: {c for r in rules for c in r["courses"]} for u, rules in rows.items()}
    options = {c: [u for u, listed in lists.items() if c in listed] for c in sorted(have)}
    options = {c: o for c, o in options.items() if o}
    shared = [c for c, o in options.items() if len(o) > 1]
    fixed = {c: o[0] for c, o in options.items() if len(o) == 1}
    programming, fundamentals = rows["fundamentals"]
    engineering, electives = rows["electives"]

    def total(ids):
        return sum(courses[c]["credits"] for c in ids)

    for choice in itertools.product(*(options[c] for c in shared)):
        given = {**fixed, **dict(zip(shared, choice))}
        by = {u: {c for c, v in given.items() if v == u} for u in rows}
        # 15 and 23 elective credits are needed besides the core choice.
        if (by["choice"]
                and requirement_met(programming, by["fundamentals"], courses)
                and requirement_met(fundamentals, by["fundamentals"], courses)
                and len(by["core"]) == len(lists["core"])
                and total(by["electives"] & set(engineering["courses"])) >= 15
                and total(by["electives"] & set(electives["courses"])) >= 23
                and all(requirement_met(r, by["science"], courses) for r in rows["science"])
                and all(requirement_met(r, by["experiential"], courses)
                        for r in rows["experiential"])):
            return None
    return {c: options[c] for c in shared}


def assert_one_use_check_catches_short_plans():
    """Proof, on made-up rules and plans, that one_use_problem accepts a full plan and rejects
    short ones. Only the course ids named in section 4 are real; nothing is read from the data."""
    math, stat = ["MATH A", "MATH B"], ["STAT A"]
    science = [f"SCI {i}" for i in range(7)]
    electives = [*CORE_CHOICE, "ENG A", "ENG B", "ENG C", "BOTH A"]
    more = ["ELEC A", "ELEC B"]

    def credits_rule(minimum, listed):
        return {"type": "credits", "min": minimum, "courses": listed}

    data = {"degree": {"requirements": [
        credits_rule(5, math),
        credits_rule(5, stat),
        credits_rule(15, math + stat),
        credits_rule(15, science),
        credits_rule(50, math + stat + science),
        {"type": "n_of", "n": 1, "courses": PROGRAMMING},
        credits_rule(12, [*PROGRAMMING, "FUND A", "FUND B", "FUND C", "BOTH A"]),
        {"type": "all_of", "courses": CORE},
        {"type": "n_of", "n": 1, "courses": CORE_CHOICE},
        credits_rule(20, electives),
        credits_rule(28, electives + more),
        credits_rule(2, ["HCDE 496"]),
    ]}}
    every = {c for r in data["degree"]["requirements"] for c in r["courses"]}
    courses = {c: {"credits": 5} for c in every}
    for cid in ("CSE 121", "FUND A", "FUND B", "FUND C"):
        courses[cid] = {"credits": 4}
    courses["ELEC B"] = {"credits": 3}
    courses["HCDE 496"] = {"credits": 2}

    full = {*math, *stat, *science, "CSE 121", "FUND A", "FUND B", *CORE, "HCDE 315",
            "ENG A", "ENG B", "ENG C", "ELEC A", "ELEC B", "HCDE 496"}
    accepted = {
        "programming is part of the 12 credits": full,
        "one of 315 and 316 for the core choice, the other elective":
            full - {"ENG C"} | {"HCDE 316"},
    }
    rejected = {
        "8 fundamentals credits, CSE 121 included": full - {"FUND B"},
        "12 fundamentals credits without programming": full - {"CSE 121"} | {"FUND C"},
        "HCDE 315 for the core choice and again for the 15 elective credits": full - {"ENG C"},
        "one course for both fundamentals and electives":
            full - {"FUND B", "ENG C"} | {"BOTH A"},
        "20 of the 23 elective credits": full - {"ELEC B"},
        "no core choice": full - {"HCDE 315"},
        "45 science credits": full - {"SCI 0"},
    }
    for label, have in accepted.items():
        assert one_use_problem(data, courses, have) is None, label
    for label, have in rejected.items():
        assert one_use_problem(data, courses, have) is not None, label


def check_plan(plan, data, courses, path_id, completed=(), max_credits=18, include_summer=False):
    """Recount a plan from the raw files. Asserts what AC-3 and AC-4 ask for."""
    completed = set(completed)
    overlaps = overlap_map(courses)
    planned = [c for q in plan.quarters for c in q.courses]
    assert len(planned) == len(set(planned)), "a course is planned twice"
    assert not completed & set(planned), "a completed course is planned again"

    have, slot_codes, previous = set(completed), [], None
    for q in plan.quarters:
        key = term_key(q.term)
        assert term_key(START) <= key <= term_key(END), q.term
        assert previous is None or previous < key, "quarters are out of order"
        previous = key
        if not include_summer and q.term.startswith("SU"):
            assert not q.courses and not q.slots, q.term
        for cid in q.courses:
            assert q.term[:2] in courses[cid]["offered"], (cid, "is not offered in", q.term)
            for group in courses[cid]["prereqs"]:
                assert have & set(group), (cid, q.term, "misses one of", group)
        credits = (sum(courses[c]["credits"] for c in q.courses)
                   + data["gen_ed"]["slot_credits"] * len(q.slots))
        assert credits == q.credits, (q.term, "plan says", q.credits, "recounted", credits)
        assert credits <= max_credits, (q.term, credits, max_credits)
        have |= set(q.courses)
        slot_codes += list(q.slots)

    clashes = sorted((c, o) for c in planned for o in overlaps.get(c, ()) if o in have)
    assert not clashes, f"planned courses overlap: {clashes}"

    counted = []  # overlapping completed courses count once
    for cid in sorted(have, key=lambda c: (-courses[c]["credits"], c)):
        if not overlaps.get(cid, set()) & set(counted):
            counted.append(cid)
    total = sum(courses[c]["credits"] for c in counted) + 5 * len(slot_codes)
    assert total >= 180, f"only {total} credits"
    # Plan.total_credits is what the plan schedules (specs/planner-engine.md), without completed.
    assert plan.total_credits == sum(q.credits for q in plan.quarters)

    # A completed HCDE 302 or 303 means the student is in: the admission courses no longer matter.
    waiting = path_id != "admitted" and not completed & {"HCDE 302", "HCDE 303"}
    requirements = list(data["degree"]["requirements"])
    if waiting:
        requirements += paths_by_id(data)[path_id].get("requirements", [])
    unmet = [(r.get("name"), r["courses"]) for r in requirements
             if not requirement_met(r, have, courses)]
    assert not unmet, f"unmet requirements: {unmet}"
    # A course counts for only one major requirement: 15 and 23 elective credits are needed
    # besides the one core choice.
    taken = [courses[c]["credits"] for c in CORE_CHOICE if c in have]
    assert taken, "no core choice"
    for minimum, besides in ((20, 15), (28, 23)):
        (rule,) = [r for r in data["degree"]["requirements"]
                   if r["type"] == "credits" and r["min"] == minimum]
        got = sum(courses[c]["credits"] for c in rule["courses"] if c in have) - min(taken)
        assert got >= besides, (rule.get("name"), got, "needed besides the core choice", besides)

    missing = gen_ed_shortfall(data, courses, have, slot_codes)
    assert not missing, f"gen-ed credits missing: {missing}"

    # AC-4: the major-only courses wait for admission.
    assert "HCDE 302" in have
    when = terms_of(plan)
    opens = START
    if waiting:
        done_by = {"engineering": "SP", "other": "WI"}[path_id]
        finished = admission_done(plan, data, path_id, completed, courses)
        opens = earliest_opening(finished, done_by)
    for cid in ("HCDE 302", "HCDE 303"):
        if cid in when:
            assert term_key(when[cid]) >= term_key(opens), (cid, when[cid], "opens", opens)
    assert plan.admission == {"path": path_id, "assumed": False,
                              "opens": opens if waiting else None}
