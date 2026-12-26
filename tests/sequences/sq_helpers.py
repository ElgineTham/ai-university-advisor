"""Made-up catalogs for tests/sequences. Every expected value is worked out by hand from
specs/math-chem-bio.md. Courses have 5 credits, no prerequisites and are offered in every quarter
unless a test says otherwise."""
import copy
import json
from pathlib import Path

import pytest

from advisor.planner import CatalogError, InfeasiblePlanError, InputError, make_plan, parse_catalog

ALL = ["AU", "WI", "SP", "SU"]


def c(credits=5, prereqs=(), offered=ALL, **extra):
    return {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
            "offered": list(offered), "offered_verified": True, "gen_ed": [],
            "source": "https://www.washington.edu/x", **copy.deepcopy(extra)}


def courses(*ids):
    return {cid: c() for cid in ids}


def slot(s):
    return [s] if isinstance(s, str) else list(s)


def opt(oid, *slots, **extra):
    """opt("a", "A 1", ["A 2", "A 3"]): a one-course slot and a slot with two courses."""
    return {"id": oid, "label": f"Label {oid}", "slots": [slot(s) for s in slots], **extra}


def seq(sid, *options, own=None, **extra):
    req = {"name": sid.title(), "type": "sequence", "id": sid, "options": list(options), **extra}
    if own is not None:
        req["own_courses"] = own
    return req


def adm_seq(sid, **options):
    """A sequence in an admission path: ids and slots only. adm_seq("s", a=["A 1"])."""
    return {"type": "sequence", "id": sid,
            "options": [{"id": oid, "slots": [slot(s) for s in slots]}
                        for oid, slots in options.items()]}


def choices(*ids):
    return [{"id": i, "label": f"Choice {i}"} for i in ids]


def asked(sid, choice_ids, *options, own=None):
    return seq(sid, *options, own=own, question=f"Which {sid}?", choices=choices(*choice_ids))


def all_of(*ids, **extra):
    return {"name": "All " + " ".join(ids), "type": "all_of", "courses": list(ids), **extra}


def n_of(n, *ids, **extra):
    return {"name": "Some " + " ".join(ids), "type": "n_of", "n": n, "courses": list(ids), **extra}


def data(course_map, requirements, **degree):
    degree.setdefault("id", "made")
    return {"courses": copy.deepcopy(course_map),
            "degree": {"name": "Made Up", "requirements": copy.deepcopy(requirements),
                       **copy.deepcopy(degree)}}


def run(content, completed=(), start="AU2026", end="SP2030", **kw):
    """make_plan on a fresh parse; also checks that the catalog and arguments aren't changed."""
    kw.setdefault("max_credits", 18)
    d, done, before = copy.deepcopy(content), list(completed), dict(kw)
    plan = make_plan(parse_catalog(d), start, end, completed=done, **kw)
    assert d == content and done == list(completed) and kw == before, "an input was changed"
    return plan


def planned(plan):
    return sorted(x for q in plan.quarters for x in q.courses)


def terms(plan):
    """{course: term}"""
    return {x: q.term for q in plan.quarters for x in q.courses}


def quarters(plan):
    return [(q.term, list(q.courses), list(q.slots)) for q in plan.quarters]


def tkey(term):
    return int(term[2:]), ["WI", "SP", "SU", "AU"].index(term[:2])


def missing(content, completed=(), **kw):
    with pytest.raises(InfeasiblePlanError) as e:
        run(content, completed, **kw)
    return sorted(e.value.unscheduled)


def rejects_catalog(content):
    with pytest.raises(CatalogError):
        parse_catalog(copy.deepcopy(content))


def rejects_input(content, completed=(), **kw):
    with pytest.raises(InputError):
        run(content, completed, **kw)


def write(tmp_path, content, name="cat.json"):
    path = Path(tmp_path) / name
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


# ---------------------------------------------------------------- the Biology-shaped fixture

def chem_like():
    """The Chemistry table of the spec for Biology, with made-up course records."""
    organic = [["CHEM 237", "CHEM 257"], ["CHEM 238", "CHEM 258"], ["CHEM 239", "CHEM 259"]]
    short_organic = ["CHEM 223", "CHEM 224"]
    options = []
    for level, general in (("regular", ["CHEM 142", "CHEM 152", "CHEM 162"]),
                           ("accelerated", ["CHEM 143", "CHEM 153"]),
                           ("honors", ["CHEM 145", "CHEM 155", "CHEM 165"])):
        options.append(opt(f"full-{level}", *general, *organic, choice="full"))
    for level, general in (("regular", ["CHEM 142", "CHEM 152"]),
                           ("accelerated", ["CHEM 143", "CHEM 153"]),
                           ("honors", ["CHEM 145", "CHEM 155"])):
        options.append(opt(f"middle-{level}", *general, *short_organic, choice="middle"))
    options.append(opt("short", "CHEM 120", "CHEM 220", "CHEM 221", choice="short"))

    chains = [("CHEM 142", "CHEM 152", "CHEM 162"), ("CHEM 143", "CHEM 153"),
              ("CHEM 145", "CHEM 155", "CHEM 165"), ("CHEM 120", "CHEM 220", "CHEM 221"),
              ("CHEM 237", "CHEM 238", "CHEM 239"), ("CHEM 257", "CHEM 258", "CHEM 259"),
              ("CHEM 223", "CHEM 224")]
    cs = {cid: c() for chain in chains for cid in chain}
    for chain in chains:
        for first, second in zip(chain, chain[1:]):
            cs[second]["prereqs"] = [[first]]
    second_general = ["CHEM 152", "CHEM 153", "CHEM 155"]
    for cid in ("CHEM 237", "CHEM 257", "CHEM 223"):
        cs[cid]["prereqs"] = [list(second_general)]
    # in the full series either version of a quarter leads to either version of the next
    for first, second in ((237, 238), (238, 239)):
        for cid in (f"CHEM {second}", f"CHEM {second + 20}"):
            cs[cid]["prereqs"] = [[f"CHEM {first}", f"CHEM {first + 20}"]]
    cs["CHEM 110"] = c()
    req = {"name": "Chemistry", "type": "sequence", "id": "chemistry", "own_courses": True,
           "question": "Which chemistry sequence do you want?",
           "choices": choices("full", "middle", "short"), "options": options}
    return cs, req


GENERAL = {"full": ["CHEM 142", "CHEM 152", "CHEM 162", "CHEM 237", "CHEM 238", "CHEM 239"],
           "middle": ["CHEM 142", "CHEM 152", "CHEM 223", "CHEM 224"],
           "short": ["CHEM 120", "CHEM 220", "CHEM 221"]}


def point(pid, default, *options):
    return {"id": pid, "question": f"Where are you starting in {pid}?", "default": default,
            "placement": True,
            "options": [{"course": course, "label": f"L {course}", "done_by": list(done_by)}
                        for course, done_by in options]}


MATH_POINT = point("math", "MATH 124", ("MATH 120", []), ("MATH 124", ["MATH 134"]))
CHEM_POINT = point("chemistry", "CHEM 142", ("CHEM 110", []),
                   ("CHEM 142", ["CHEM 143", "CHEM 145"]))


def two_questions(extra_requirements=(), **degree):
    """Chemistry with its question, one calculus course, and the math and chemistry starting
    points."""
    cs, req = chem_like()
    cs.update({"MATH 120": c(), "MATH 124": c(), "MATH 134": c(counts_as="MATH 124")})
    return data(cs, [req, all_of("MATH 124"), *extra_requirements],
                starting_points=[MATH_POINT, CHEM_POINT], **degree)
