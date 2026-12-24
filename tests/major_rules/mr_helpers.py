"""Small made-up majors for specs/planner-major-rules.md. Every expected plan in this folder is
worked out by hand from the spec; most courses are 5 credits so that `max_credits=5` puts exactly
one course or slot in a quarter."""
import copy
import json
from pathlib import Path

from advisor.planner import make_plan, parse_catalog

ALL = ["AU", "WI", "SP", "SU"]

# Section 6 of the spec.
OVERLAP_PAIRS = [
    ("MATH 126", "MATH 136"), ("PHYS 121", "PHYS 141"), ("PHYS 122", "PHYS 142"),
    ("CHEM 142", "CHEM 143"), ("CHEM 142", "CHEM 145"), ("CHEM 143", "CHEM 145"),
    ("CSE 121", "CSE 142"), ("CSE 122", "CSE 143"), ("CSE 123", "CSE 143"),
    ("CSE 344", "CSE 414"), ("CSE 369", "E E 271"),
    ("MATH 394", "STAT 394"), ("CSE 469", "E E 469"), ("CSE 474", "E E 474"),
    ("BIOEN 423", "CHEM E 476"), ("BIOEN 423", "CSE 486"), ("BIOEN 423", "E E 423"),
    ("CHEM E 476", "CSE 486"), ("CHEM E 476", "E E 423"), ("CSE 486", "E E 423"),
]


# specs/hcde-data.md section 3, "Calculus": the honors pairs not already among the 20, both of
# whose courses CS already had. (MATH 126/136 is one of the 20.)
CALCULUS_PAIRS = [("MATH 124", "MATH 134"), ("MATH 125", "MATH 135")]


def real_overlaps():
    """{course id: sorted ids it overlaps} among the courses CS had, from the specs' lists."""
    out = {}
    for a, b in OVERLAP_PAIRS + CALCULUS_PAIRS:
        out.setdefault(a, set()).add(b)
        out.setdefault(b, set()).add(a)
    return {k: sorted(v) for k, v in out.items()}


def c(prereqs=(), credits=5, offered=ALL, **extra):
    d = {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
         "offered": list(offered), "offered_verified": True}
    d.update(copy.deepcopy(extra))
    return d


def all_of(*ids, **extra):
    return {"type": "all_of", "courses": list(ids), **extra}


def n_of(n, *ids, **extra):
    return {"type": "n_of", "n": n, "courses": list(ids), **extra}


def credits_of(minimum, *ids, **extra):
    return {"type": "credits", "min": minimum, "courses": list(ids), **extra}


def data(courses, requirements, gen_ed=None, **degree):
    d = {"courses": copy.deepcopy(courses),
         "degree": {"name": "Made Up", "requirements": copy.deepcopy(requirements),
                    **copy.deepcopy(degree)}}
    if gen_ed is not None:
        d["gen_ed"] = copy.deepcopy(gen_ed)
    return d


def cat(*args, **kwargs):
    return parse_catalog(data(*args, **kwargs))


def gen_ed(categories, total=1, **extra):
    """categories: (code, credits) pairs or ready dicts. `total=1` means no electives."""
    cats = [dict(x) if isinstance(x, dict) else {"code": x[0], "name": f"Name {x[0]}", "credits": x[1]}
            for x in categories]
    return {"slot_credits": 5, "total_credits": total, "categories": cats, **extra}


def plan(catalog, start="AU2026", graduate_by="AU2029", **kw):
    kw.setdefault("max_credits", 5)
    return make_plan(catalog, start, graduate_by, **kw)


def courses_by_term(p):
    """[(term, [courses])] for the quarters that have a course."""
    return [(q.term, list(q.courses)) for q in p.quarters if q.courses]


def term_of(p, course):
    (term,) = [q.term for q in p.quarters if course in q.courses]
    return term


def planned(p):
    return sorted(x for q in p.quarters for x in q.courses)


def slots(p):
    return [s for q in p.quarters for s in q.slots]


def quarters(p):
    """[(term, [courses], [slots])] for every quarter of the plan."""
    return [(q.term, list(q.courses), list(q.slots)) for q in p.quarters]


def write(tmp_path, content, name="cat.json"):
    path = Path(tmp_path) / name
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


# ---------------------------------------------------------------- the made-up admission major

QUESTION = "How are you getting into Made Up Engineering?"


def und_path(*reqs, **extra):
    path = {"id": "und", "label": "Undeclared engineer", "requirements": list(reqs),
            "starts": [{"starts": "AU", "done_by": "SP"}]}
    path.update(extra)
    return path


def admission(und=None, default="und"):
    """Three paths: already in ("in"), undeclared (apply by spring), others (apply by winter)."""
    und = und or und_path(all_of("PRE 103"))
    other = {"id": "oth", "label": "Other UW student",
             "requirements": copy.deepcopy(und["requirements"]),
             "starts": [{"starts": "AU", "done_by": "WI"}]}
    return {"question": QUESTION, "default": default,
            "paths": [{"id": "in", "label": "Already in the major"}, und, other]}


def major_courses():
    return {
        "PRE 101": c(),
        "PRE 102": c([["PRE 101"]]),
        "PRE 103": c([["PRE 102"]]),
        "MAJ 301": c(majors_only=["hcde"]),
    }


def major_data(courses=None, requirements=None, adm=None, **kw):
    return data(courses or major_courses(), requirements or [all_of("MAJ 301")],
                id="hcde", admission=adm or admission(), **kw)


def major(*args, **kwargs):
    return parse_catalog(major_data(*args, **kwargs))
