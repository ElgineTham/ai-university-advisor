"""Made-up majors for tests/own_courses (specs/own-courses.md). P 1, P 2, ... have 3 credits,
no prerequisites and are offered in every quarter unless a test says otherwise."""
import copy

from advisor.planner import make_plan, parse_catalog

ALL = ["AU", "WI", "SP", "SU"]


def c(credits=3, prereqs=(), **extra):
    d = {"title": "T", "credits": credits, "prereqs": [list(g) for g in prereqs],
         "offered": list(ALL), "offered_verified": True}
    d.update(copy.deepcopy(extra))
    return d


def P(*numbers):
    return [f"P {i}" for i in numbers]


def span(first, last):
    return P(*range(first, last + 1))


def courses(count=8, credits=3):
    return {cid: c(credits) for cid in span(1, count)}


def all_of(ids, own=None, **extra):
    return _req({"type": "all_of", "courses": list(ids)}, own, extra)


def n_of(n, ids, own=None, **extra):
    return _req({"type": "n_of", "n": n, "courses": list(ids)}, own, extra)


def credits_of(minimum, ids, own=None, **extra):
    return _req({"type": "credits", "min": minimum, "courses": list(ids)}, own, extra)


def _req(req, own, extra):
    if own is not None:
        req["own_courses"] = own
    req.update(copy.deepcopy(extra))
    return req


def data(course_map, requirements, gen_ed=None, **degree):
    d = {"courses": copy.deepcopy(course_map),
         "degree": {"name": "Made Up", "requirements": copy.deepcopy(requirements),
                    **copy.deepcopy(degree)}}
    if gen_ed is not None:
        d["gen_ed"] = copy.deepcopy(gen_ed)
    return d


def relabel(content, *labeled):
    """A copy of `content` in which exactly the requirements at these positions are labeled."""
    out = copy.deepcopy(content)
    for i, req in enumerate(out["degree"]["requirements"]):
        req.pop("own_courses", None)
        if i in labeled:
            req["own_courses"] = True
    return out


def unlabeled(content):
    return relabel(content)


def run(content, completed=(), **kw):
    kw.setdefault("max_credits", 18)
    return make_plan(parse_catalog(copy.deepcopy(content)), "AU2026", "SP2032",
                     completed=list(completed), **kw)


def planned(plan):
    """The planned courses, sorted by their number."""
    return sorted((x for q in plan.quarters for x in q.courses),
                  key=lambda cid: (cid.split()[0], int(cid.split()[1])))


def planned_in(content, completed=(), **kw):
    return planned(run(content, completed, **kw))
