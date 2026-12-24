"""Deterministic quarter-by-quarter course planner."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Mapping

__all__ = [
    "load_catalog", "parse_catalog", "make_plan", "resolve_starting_points",
    "Catalog", "Plan", "PlannedQuarter",
    "AdvisorError", "CatalogError", "InputError", "InfeasiblePlanError",
]


class AdvisorError(Exception):
    """Base class for all planner errors."""


class CatalogError(AdvisorError):
    """Invalid catalog data."""


class InputError(AdvisorError):
    """Invalid caller input."""


class InfeasiblePlanError(AdvisorError):
    def __init__(self, message: str, unscheduled: Iterable[str] = (),
                 unscheduled_slots: Iterable[str] = ()):
        super().__init__(message)
        self.unscheduled: tuple[str, ...] = tuple(sorted(unscheduled))
        self.unscheduled_slots: tuple[str, ...] = tuple(unscheduled_slots)


_TERMS = ("AU", "WI", "SP", "SU")
_TERM_ORDER = {"WI": 0, "SP": 1, "SU": 2, "AU": 3}
_QUARTER_RE = re.compile(r"^(AU|WI|SP|SU)(\d{4})$", re.ASCII)
_MAX_WINDOW = 24


def _normalize(course_id: str) -> str:
    return " ".join(course_id.split()).upper()


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class _Course:
    id: str
    title: str
    credits: int
    prereqs: tuple[tuple[str, ...], ...]
    offered: frozenset[str]
    gen_ed: tuple[str, ...] = ()
    recommended: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class _Option:
    course: str
    label: str
    done_by: tuple[str, ...]


@dataclass(frozen=True)
class _StartingPoint:
    id: str
    question: str
    default: str
    options: tuple[_Option, ...]


@dataclass(frozen=True)
class _GenEd:
    slot_credits: int
    total_credits: int
    categories: tuple[tuple[str, str, int], ...]  # (code, name, credits)
    accepts: Mapping[str, frozenset[str]]  # code -> labels that count
    count_twice: frozenset[str] | None = None  # None: one category per course


def _categories_of(ge: _GenEd, labels) -> list[str]:
    """The categories a course with these labels can count toward."""
    return [code for code, _n, _c in ge.categories
            if not ge.accepts[code].isdisjoint(labels)]


@dataclass(frozen=True)
class _Req:
    type: str
    courses: tuple[str, ...]
    amount: int = 0
    suggested: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Path:
    id: str
    label: str
    waits: bool = False  # False: the student is already admitted
    requirements: tuple[_Req, ...] = ()
    gen_ed: frozenset[str] = frozenset()
    starts: tuple[tuple[str, str], ...] = ()  # (starts term, done_by term)


@dataclass(frozen=True)
class _Admission:
    question: str
    default: str
    paths: tuple[_Path, ...]


@dataclass(frozen=True)
class Catalog:
    degree_name: str
    _courses: dict = field(repr=False, compare=False, default_factory=dict)
    _requirements: tuple = field(repr=False, compare=False, default=())
    _unlocks: dict = field(repr=False, compare=False, default_factory=dict)
    gen_ed_names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    _gen_ed: object = field(repr=False, compare=False, default=None)
    _starting_points: tuple = field(repr=False, compare=False, default=())
    # course -> the courses it overlaps with, in both directions
    _overlaps: dict = field(repr=False, compare=False, default_factory=dict)
    # courses limited to other majors, and courses limited to this one
    _blocked: frozenset = field(repr=False, compare=False, default=frozenset())
    _majors_only: frozenset = field(repr=False, compare=False,
                                    default=frozenset())
    _admission: object = field(repr=False, compare=False, default=None)
    # _needing() of _blocked, and of _blocked and _majors_only together
    _barred: frozenset = field(repr=False, compare=False, default=frozenset())
    _gated: frozenset = field(repr=False, compare=False, default=frozenset())

    def _count_once(self, completed, planned=()) -> tuple[list, list]:
        """(counted courses, [(skipped course, the counted one it overlaps)]).

        Completed courses go first (most credits, then id), then the planned
        ones in the order given.
        """
        counted: list[str] = []
        skipped: list[tuple[str, str]] = []
        first = sorted(completed, key=lambda c: (-self._courses[c].credits, c))
        for c in [*first, *planned]:
            others = self._overlaps.get(c, ())
            other = next((k for k in counted if k in others), None)
            if other is None:
                counted.append(c)
            else:
                skipped.append((c, other))
        return counted, skipped

    @property
    def starting_points(self) -> list[dict]:
        return [
            {"id": sp.id, "question": sp.question, "default": sp.default,
             "options": [{"course": o.course, "label": o.label,
                          "done_by": list(o.done_by)} for o in sp.options]}
            for sp in self._starting_points
        ]

    def unlocks(self, course_id: str) -> list[str]:
        if not isinstance(course_id, str):
            raise InputError("course id must be a string")
        cid = _normalize(course_id)
        if cid not in self._courses:
            raise InputError(f"unknown course: {cid!r}")
        return list(self._unlocks[cid])


def _fail(msg: str):
    raise CatalogError(msg)


def _parse_groups(value, cid: str, known: dict, what: str) -> tuple:
    """Validate a list of course groups (prereqs or recommended)."""
    if not isinstance(value, list):
        _fail(f"{cid}: bad {what}")
    groups = []
    for g in value:
        if (not isinstance(g, list) or not g
                or not all(isinstance(p, str) for p in g)
                or len(set(g)) != len(g)):
            _fail(f"{cid}: bad {what} group")
        for p in g:
            if p not in known:
                _fail(f"{cid}: unknown course {p!r} in {what}")
            if p == cid:
                _fail(f"{cid}: lists itself in {what}")
        groups.append(tuple(g))
    return tuple(groups)


def _parse_starting_points(value, courses: dict) -> tuple:
    if not isinstance(value, list):
        _fail("'starting_points' must be a list")
    result: list[_StartingPoint] = []
    ids: set[str] = set()
    taken: set[str] = set()  # option courses across all starting points
    for sp in value:
        if (not isinstance(sp, dict)
                or set(sp) != {"id", "question", "default", "options"}):
            _fail("starting point needs exactly id, question, default, options")
        sid, question = sp["id"], sp["question"]
        if not isinstance(sid, str) or not sid or sid in ids:
            _fail(f"bad starting point id {sid!r}")
        ids.add(sid)
        if not isinstance(question, str) or not question:
            _fail(f"{sid}: bad question")
        raw = sp["options"]
        if (not isinstance(raw, list) or len(raw) < 2
                or not all(isinstance(o, dict)
                           and set(o) == {"course", "label", "done_by"}
                           for o in raw)):
            _fail(f"{sid}: bad options")
        for o in raw:
            course, label = o["course"], o["label"]
            if (not isinstance(course, str) or course not in courses
                    or course in taken):
                _fail(f"{sid}: bad option course {course!r}")
            taken.add(course)
            if not isinstance(label, str) or not label:
                _fail(f"{sid}: bad label")
        own = [o["course"] for o in raw]
        options = []
        for o in raw:
            done_by = o["done_by"]
            if (not isinstance(done_by, list)
                    or not all(isinstance(x, str) and x in courses
                               and x not in own for x in done_by)
                    or len(set(done_by)) != len(done_by)):
                _fail(f"{sid}: bad done_by")
            options.append(_Option(o["course"], o["label"], tuple(done_by)))
        if sp["default"] not in own:
            _fail(f"{sid}: default is not an option")
        for prev, course in zip(own, own[1:]):
            c = courses[course]
            if not any(prev in g for g in c.recommended + c.prereqs):
                _fail(f"{sid}: {course} does not follow {prev}")
        result.append(_StartingPoint(sid, question, sp["default"],
                                     tuple(options)))
    return tuple(result)


def _is_str_list(value) -> bool:
    """A list of strings without repeats."""
    return (isinstance(value, list)
            and all(isinstance(x, str) for x in value)
            and len(set(value)) == len(value))


def _parse_requirements(value: list, courses: dict) -> tuple:
    reqs = []
    for i, r in enumerate(value):
        if not isinstance(r, dict):
            _fail("requirement must be an object")
        cl = r.get("courses")
        if (not isinstance(cl, list) or not cl
                or not all(isinstance(x, str) for x in cl)
                or len(set(cl)) != len(cl)
                or any(x not in courses for x in cl)):
            _fail("bad requirement courses")
        t = r.get("type")
        suggested = r.get("suggested", [])
        if (not _is_str_list(suggested)
                or any(x not in cl for x in suggested)
                or (t == "all_of" and "suggested" in r)):
            _fail(f"{r.get('name') or f'requirement {i + 1}'}: bad suggested")
        if t == "all_of":
            reqs.append(_Req(t, tuple(cl)))
        elif t == "n_of":
            n = r.get("n")
            if not _is_int(n) or not 1 <= n <= len(cl):
                _fail("bad n")
            reqs.append(_Req(t, tuple(cl), n, tuple(suggested)))
        elif t == "credits":
            m = r.get("min")
            if not _is_int(m) or m < 1 or m > sum(courses[x].credits for x in cl):
                _fail("bad min")
            reqs.append(_Req(t, tuple(cl), m, tuple(suggested)))
        else:
            _fail(f"bad requirement type {t!r}")
    return tuple(reqs)


def _parse_admission(value, courses: dict, codes: set) -> _Admission:
    if (not isinstance(value, dict)
            or set(value) != {"question", "default", "paths"}):
        _fail("admission needs exactly question, default, paths")
    question, default, raw = value["question"], value["default"], value["paths"]
    if not isinstance(question, str) or not question:
        _fail("admission: bad question")
    if not isinstance(raw, list) or len(raw) < 2:
        _fail("admission: paths must be a list of at least two")
    paths: list[_Path] = []
    ids: set[str] = set()
    for p in raw:
        if not isinstance(p, dict):
            _fail("admission: path must be an object")
        pid, label = p.get("id"), p.get("label")
        if not isinstance(pid, str) or not pid or pid in ids:
            _fail(f"admission: bad path id {pid!r}")
        ids.add(pid)
        if not isinstance(label, str) or not label:
            _fail(f"{pid}: bad label")
        if set(p) == {"id", "label"}:
            paths.append(_Path(pid, label))
            continue
        extra = set(p) - {"id", "label", "requirements", "gen_ed", "starts"}
        if extra:
            _fail(f"{pid}: unknown field(s) {sorted(map(str, extra))}")
        reqs = p.get("requirements")
        if not isinstance(reqs, list):
            _fail(f"{pid}: bad requirements")
        gen_ed = p.get("gen_ed", [])
        if not _is_str_list(gen_ed) or any(c not in codes for c in gen_ed):
            _fail(f"{pid}: bad gen_ed")
        starts = p.get("starts")
        if (not isinstance(starts, list) or not starts
                or not all(isinstance(e, dict)
                           and set(e) == {"starts", "done_by"}
                           and all(isinstance(t, str) and t in _TERMS
                                   for t in e.values())
                           for e in starts)):
            _fail(f"{pid}: bad starts")
        paths.append(_Path(
            pid, label, True, _parse_requirements(reqs, courses),
            frozenset(gen_ed),
            tuple((e["starts"], e["done_by"]) for e in starts)))
    if not isinstance(default, str) or default not in ids:
        _fail("admission: default is not a path")
    return _Admission(question, default, tuple(paths))


def _check_acyclic(edges: dict, message: str) -> None:
    """Iterative DFS over a {node: [nodes it depends on]} graph."""
    state: dict[str, int] = {}
    for root in edges:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(edges[root]))]
        while stack:
            node, it = stack[-1]
            for nxt in it:
                s = state.get(nxt, 0)
                if s == 1:
                    _fail(message)
                if s == 0:
                    state[nxt] = 1
                    stack.append((nxt, iter(edges[nxt])))
                    break
            else:
                state[node] = 2
                stack.pop()


def _needing(courses: dict, unlocks: dict, limited: frozenset,
             done: frozenset = frozenset()) -> frozenset:
    """The courses that can't be taken without one of the limited ones.

    Those are the limited courses themselves, and any course with a
    prerequisite group made only of such courses. done courses need nothing.
    """
    found = set(limited - done)
    stack = list(found)
    while stack:
        for d in unlocks[stack.pop()]:
            if (d not in found and d not in done
                    and any(found.issuperset(g) for g in courses[d].prereqs)):
                found.add(d)
                stack.append(d)
    return frozenset(found)


def parse_catalog(data: dict) -> Catalog:
    if not isinstance(data, dict):
        _fail("catalog must be an object")
    if "courses" not in data or "degree" not in data:
        _fail("catalog needs 'courses' and 'degree'")
    raw_courses = data["courses"]
    if not isinstance(raw_courses, dict) or not raw_courses:
        _fail("'courses' must be a non-empty object")

    gen_ed = None
    if "gen_ed" in data:
        ge = data["gen_ed"]
        if not isinstance(ge, dict):
            _fail("'gen_ed' must be an object")
        sc, tc = ge.get("slot_credits"), ge.get("total_credits")
        if not _is_int(sc) or not 1 <= sc <= 10:
            _fail("bad slot_credits")
        if not _is_int(tc) or not 1 <= tc <= 400:
            _fail("bad total_credits")
        cats_raw = ge.get("categories")
        if not isinstance(cats_raw, list) or not cats_raw:
            _fail("'categories' must be a non-empty list")
        cats = []
        seen_codes: set[str] = set()
        for cat in cats_raw:
            if not isinstance(cat, dict):
                _fail("category must be an object")
            code, cname, ccr = cat.get("code"), cat.get("name"), cat.get("credits")
            if (not isinstance(code, str) or not code
                    or code in ("ELECTIVE", "TOTAL") or code in seen_codes):
                _fail(f"bad category code {code!r}")
            if not isinstance(cname, str) or not cname:
                _fail("bad category name")
            if not _is_int(ccr) or not 0 <= ccr <= 100:
                _fail("bad category credits")
            seen_codes.add(code)
            cats.append((code, cname, ccr))
        accepts = {}
        for cat in cats_raw:
            code = cat["code"]
            labels = cat.get("accepts", [code])
            if (not _is_str_list(labels)
                    or any(x not in seen_codes for x in labels)):
                _fail(f"{code}: bad accepts")
            accepts[code] = frozenset(labels)
        count_twice = None
        if "can_count_twice" in ge:
            twice = ge["can_count_twice"]
            if (not _is_str_list(twice)
                    or any(x not in seen_codes for x in twice)):
                _fail("bad can_count_twice")
            count_twice = frozenset(twice)
        gen_ed = _GenEd(sc, tc, tuple(cats), accepts, count_twice)
    valid_codes = {k[0] for k in gen_ed.categories} if gen_ed else set()

    courses: dict[str, _Course] = {}
    overlaps: dict[str, set[str]] = {}
    majors: dict[str, list[str]] = {}  # course -> majors_only
    for cid, c in raw_courses.items():
        if not isinstance(cid, str) or not cid or _normalize(cid) != cid:
            _fail(f"course id not normalized: {cid!r}")
        if not isinstance(c, dict):
            _fail(f"course {cid} must be an object")
        title = c.get("title")
        if not isinstance(title, str) or not title:
            _fail(f"{cid}: bad title")
        credits = c.get("credits")
        if not _is_int(credits) or not 1 <= credits <= 10:
            _fail(f"{cid}: bad credits")
        if not isinstance(c.get("offered_verified"), bool):
            _fail(f"{cid}: bad offered_verified")
        offered = c.get("offered")
        if (not isinstance(offered, list) or not offered
                or not all(isinstance(o, str) and o in _TERMS for o in offered)
                or len(set(offered)) != len(offered)):
            _fail(f"{cid}: bad offered")
        groups = _parse_groups(c.get("prereqs"), cid, raw_courses, "prereqs")
        recommended = _parse_groups(c.get("recommended", []), cid,
                                    raw_courses, "recommended")
        tags = c.get("gen_ed", [])
        if (not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)
                or len(set(tags)) != len(tags)
                or any(t not in valid_codes for t in tags)):
            _fail(f"{cid}: bad gen_ed")
        others = c.get("overlaps", [])
        if (not _is_str_list(others)
                or any(o == cid or o not in raw_courses for o in others)):
            _fail(f"{cid}: bad overlaps")
        for o in others:
            overlaps.setdefault(cid, set()).add(o)
            overlaps.setdefault(o, set()).add(cid)
        only = c.get("majors_only", [])
        if not _is_str_list(only) or not all(only):
            _fail(f"{cid}: bad majors_only")
        if only:
            majors[cid] = only
        courses[cid] = _Course(cid, title, credits, groups,
                               frozenset(offered), tuple(tags), recommended)

    edges = {cid: [p for g in c.prereqs for p in g]
             for cid, c in courses.items()}
    _check_acyclic(edges, "prerequisite cycle")

    degree = data["degree"]
    if not isinstance(degree, dict):
        _fail("'degree' must be an object")
    name = degree.get("name")
    if not isinstance(name, str) or not name:
        _fail("bad degree name")
    reqs_raw = degree.get("requirements")
    if not isinstance(reqs_raw, list) or not reqs_raw:
        _fail("'requirements' must be a non-empty list")
    reqs = _parse_requirements(reqs_raw, courses)

    starting = _parse_starting_points(degree.get("starting_points", []),
                                      courses)
    for sp in starting:
        for prev, nxt in zip(sp.options, sp.options[1:]):
            edges[nxt.course].append(prev.course)
    _check_acyclic(edges, "cycle between prerequisites and starting points")

    degree_id = degree.get("id")
    if "id" in degree and (not isinstance(degree_id, str) or not degree_id):
        _fail("bad degree id")
    admission = None
    if "admission" in degree:
        admission = _parse_admission(degree["admission"], courses, valid_codes)

    blocked = frozenset(c for c, only in majors.items() if degree_id not in only)
    named = [c for r in reqs for c in r.courses]
    named += [o.course for sp in starting for o in sp.options]
    for path in admission.paths if admission else ():
        for c in (c for r in path.requirements for c in r.courses):
            if c in majors:
                _fail(f"{c}: {path.id} requires it before admission, "
                      "but it is only for admitted students")
    for c in named:
        if c in blocked:
            _fail(f"{c}: required, but only for other majors")

    unlocks: dict[str, list[str]] = {cid: [] for cid in courses}
    for cid, c in courses.items():
        for p in {p for g in c.prereqs for p in g}:
            unlocks[p].append(cid)
    unlocks_t = {k: tuple(sorted(v)) for k, v in unlocks.items()}

    names = MappingProxyType({k[0]: k[1] for k in gen_ed.categories}) if gen_ed \
        else MappingProxyType({})
    majors_only = frozenset(majors) - blocked
    return Catalog(name, courses, reqs, unlocks_t, names, gen_ed, starting,
                   {k: frozenset(v) for k, v in overlaps.items()},
                   blocked, majors_only, admission,
                   _needing(courses, unlocks_t, blocked),
                   _needing(courses, unlocks_t, blocked | majors_only))


def load_catalog(path: str | os.PathLike) -> Catalog:
    # Imported here because catalog_files imports CatalogError from this module.
    from advisor.catalog_files import read_catalog

    return parse_catalog(read_catalog(path))


@dataclass(frozen=True)
class PlannedQuarter:
    term: str
    courses: tuple[str, ...]
    credits: int
    slots: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    degree_name: str
    quarters: tuple[PlannedQuarter, ...]
    ignored_completed: tuple[str, ...]
    total_credits: int
    overlaps: tuple[tuple[str, str], ...] = ()
    admission: dict | None = None
    suggested: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        result = {
            "degree_name": self.degree_name,
            "quarters": [
                {"term": q.term, "courses": list(q.courses),
                 "slots": list(q.slots), "credits": q.credits}
                for q in self.quarters
            ],
            "ignored_completed": list(self.ignored_completed),
            "total_credits": self.total_credits,
        }
        if self.overlaps:
            result["overlaps"] = [{"course": c, "with": o}
                                  for c, o in self.overlaps]
        if self.admission is not None:
            result["admission"] = dict(self.admission)
        if self.suggested:
            result["suggested"] = list(self.suggested)
        return result


def _parse_quarter(value, label: str) -> tuple[int, int, str]:
    if not isinstance(value, str):
        raise InputError(f"{label} must be a string")
    m = _QUARTER_RE.match(value)
    if not m:
        raise InputError(f"{label} malformed: {value!r}")
    year = int(m.group(2))
    if not 2000 <= year <= 2099:
        raise InputError(f"{label} year out of range")
    return year, _TERM_ORDER[m.group(1)], m.group(1)


def _completed_list(completed) -> list[str]:
    if isinstance(completed, str):
        raise InputError("completed must not be a str")
    comp_raw = list(completed)
    if not all(isinstance(x, str) for x in comp_raw):
        raise InputError("completed must contain only strings")
    return comp_raw


def resolve_starting_points(
        catalog: Catalog,
        starting_points: Mapping[str, str] | None = None,
        completed: Iterable[str] = ()) -> list[dict]:
    done = {_normalize(x) for x in _completed_list(completed)}
    chosen: dict[str, int] = {}
    if starting_points is not None:
        if not isinstance(starting_points, Mapping):
            raise InputError("starting_points must be a mapping")
        by_id = {sp.id: sp for sp in catalog._starting_points}
        for k, v in starting_points.items():
            if k not in by_id:
                raise InputError(f"unknown starting point: {k!r}")
            options = [o.course for o in by_id[k].options]
            if not isinstance(v, str) or _normalize(v) not in options:
                raise InputError(f"bad starting course for {k!r}: {v!r}")
            chosen[k] = options.index(_normalize(v))

    result = []
    for sp in catalog._starting_points:
        options = [o.course for o in sp.options]
        # A done option means every earlier one is done too.
        first_undone = 0
        for i, o in enumerate(sp.options):
            if o.course in done or any(x in done for x in o.done_by):
                first_undone = i + 1
        index = max(chosen.get(sp.id, options.index(sp.default)), first_undone)
        result.append({
            "id": sp.id,
            "start": (options[index] if first_undone < len(options)
                      else None),
            "assumed": sp.id not in chosen and first_undone == 0,
        })
    return result


def _opening(path: _Path, start: int, finished: int | None) -> tuple[int, str]:
    """(quarter number, code) of the first quarter in which the major opens.

    Quarters are numbered year * 4 + _TERM_ORDER. finished is the one the
    admission courses were finished in, or None if that was before the plan.
    """
    floor = start if finished is None else max(start, finished)
    found = []
    for starts, done_by in path.starts:
        quarter = floor + 1
        while quarter % 4 != _TERM_ORDER[starts]:
            quarter += 1
        # From a start back to the latest done_by term before it.
        back = (_TERM_ORDER[starts] - _TERM_ORDER[done_by]) % 4 or 4
        while finished is not None and quarter - back < finished:
            quarter += 4
        found.append((quarter, f"{starts}{quarter // 4}"))
    return min(found)


def make_plan(catalog: Catalog, start: str, graduate_by: str,
              completed: Iterable[str] = (), max_credits: int = 15,
              include_summer: bool = False,
              completed_credits: Mapping[str, int] | None = None,
              starting_points: Mapping[str, str] | None = None,
              admission: str | None = None) -> Plan:
    if not isinstance(include_summer, bool):
        raise InputError("include_summer must be a bool")
    if not _is_int(max_credits) or not 1 <= max_credits <= 20:
        raise InputError("max_credits must be an int in 1..20")
    sy, so, sterm = _parse_quarter(start, "start")
    ey, eo, eterm = _parse_quarter(graduate_by, "graduate_by")
    if (sy, so) > (ey, eo):
        raise InputError("start is after graduate_by")
    if not include_summer and (sterm == "SU" or eterm == "SU"):
        raise InputError("summer boundary quarter without include_summer")
    comp_raw = _completed_list(completed)
    starts = resolve_starting_points(catalog, starting_points, comp_raw)

    path = None
    rules = catalog._admission
    if rules is not None:
        wanted = rules.default if admission is None else admission
        path = next((p for p in rules.paths if p.id == wanted), None)
    if path is None and (rules is not None or admission is not None):
        raise InputError(f"unknown admission: {admission!r}")

    ge = catalog._gen_ed
    cc: dict[str, int] = {}
    if completed_credits is not None:
        if not isinstance(completed_credits, Mapping):
            raise InputError("completed_credits must be a mapping")
        if completed_credits and ge is None:
            raise InputError("catalog has no gen-ed section")
        codes = {k[0] for k in ge.categories} if ge else set()
        for k, v in completed_credits.items():
            if not isinstance(k, str) or (k != "TOTAL" and k not in codes):
                raise InputError(f"unknown completed_credits key: {k!r}")
            if not _is_int(v) or not 0 <= v <= 400:
                raise InputError(f"bad completed_credits value for {k!r}")
            cc[k] = v
        cat_sum = sum(v for k, v in cc.items() if k != "TOTAL")
        if "TOTAL" in cc and cc["TOTAL"] < cat_sum:
            raise InputError("TOTAL is less than the sum of the categories")

    by_order = {v: k for k, v in _TERM_ORDER.items()}
    window: list[tuple[str, str]] = []  # (code, term)
    for y in range(sy, ey + 1):
        for o in range(4):
            if (y, o) < (sy, so) or (y, o) > (ey, eo):
                continue
            t = by_order[o]
            if t == "SU" and not include_summer:
                continue
            window.append((f"{t}{y}", t))
    if len(window) > _MAX_WINDOW:
        raise InputError("window exceeds 24 quarters")

    courses = catalog._courses
    normed = {_normalize(x) for x in comp_raw}
    C = {x for x in normed if x in courses}
    ignored = tuple(sorted(normed - C))
    waiting = (path is not None and path.waits
               and C.isdisjoint(catalog._majors_only))
    overlaps, blocked = catalog._overlaps, catalog._blocked
    # Completed courses can open a way around the courses that are limited.
    barred, gated = catalog._barred, catalog._gated
    if not barred.isdisjoint(C):
        barred = _needing(courses, catalog._unlocks, blocked, frozenset(C))
    if waiting and not gated.isdisjoint(C):
        gated = _needing(courses, catalog._unlocks,
                         blocked | catalog._majors_only, frozenset(C))
    # True while planning what may have to be finished before admission.
    before_admission = waiting

    S: dict[str, None] = {}

    def have(x: str, extra=None) -> bool:
        return x in C or x in S or (extra is not None and x in extra)

    def overlapping(x: str, extra=None) -> bool:
        return any(have(o, extra) for o in overlaps.get(x, ()))

    def without_majors_only(group):
        """The group without majors_only courses, if it has another one."""
        if catalog._majors_only.isdisjoint(group):
            return group
        rest = [p for p in group if p not in catalog._majors_only]
        return rest if any(p not in blocked for p in rest) else group

    def prereq_choice(group, extra=None) -> str | None:
        """The course to take for a prerequisite group that isn't met."""
        best = None
        for p in group:
            if p in blocked:
                continue
            key = (p in barred, before_admission and p in gated,
                   overlapping(p, extra))
            if not any(key):
                return p
            if best is None or key < best[0]:
                best = (key, p)
        return None if best is None else best[1]

    def unmet(x: str, extra=None):
        """The prerequisite groups of x that still need a course."""
        for g in courses[x].prereqs:
            if before_admission:
                g = without_majors_only(g)
            if not any(have(p, extra) for p in g):
                yield g

    def add(x: str) -> None:
        if have(x):
            return
        for g in unmet(x):
            p = prereq_choice(g)
            if p is not None:
                add(p)
        S[x] = None

    def cost(x: str) -> int:
        added: set[str] = set()

        def sim(y: str) -> None:
            if have(y, added):
                return
            for g in unmet(y, added):
                p = prereq_choice(g, added)
                if p is not None:
                    sim(p)
            added.add(y)

        sim(x)
        return len(added)

    def pick(r: _Req) -> str | None:
        """Suggested courses first, in their order. Overlapping ones last, and
        after them those that need another major's course."""
        best = None
        for pos, c in enumerate(r.courses):
            if have(c):
                continue
            if c in r.suggested:
                rank = (0, r.suggested.index(c), 0)
            else:
                rank = (1, cost(c), pos)
            key = (c in barred, before_admission and c in gated,
                   overlapping(c), *rank)
            if best is None or key < best[0]:
                best = (key, c)
        return None if best is None else best[1]

    suggested: list[str] = []

    def fill(r: _Req) -> list[str]:
        """Plan the courses for a requirement; return those that count."""
        if r.type == "all_of":
            for c in r.courses:
                add(c)
            return list(r.courses)
        forced: list[str] = []  # picked because nothing else was left
        while True:
            counted = catalog._count_once(
                [c for c in r.courses if c in C],
                [c for c in S if c in r.courses and c not in forced])[0]
            counted += forced
            total = (len(counted) if r.type == "n_of"
                     else sum(courses[c].credits for c in counted))
            if total >= r.amount:
                return counted
            best = pick(r)
            if best is None:
                return counted
            if overlapping(best):
                forced.append(best)
            if best in r.suggested:
                suggested.append(best)
            add(best)

    sequences: list[list[str]] = []
    for sp, resolved in zip(catalog._starting_points, starts):
        if resolved["start"] is None:
            continue
        options = [o.course for o in sp.options]
        first = options.index(resolved["start"])
        for c in options[first:]:
            add(c)
        # Include the option before start, in case something else needs it.
        sequences.append(options[max(first - 1, 0):])

    # The planned courses that must be finished before applying.
    needed: set[str] = set()
    for r in path.requirements if waiting else ():
        total = 0
        for c in fill(r):
            if r.type != "all_of" and total >= r.amount:
                break
            total += 1 if r.type == "n_of" else courses[c].credits
            if c in S:
                needed.add(c)
    before_admission = False

    for r in catalog._requirements:
        fill(r)

    counted, skipped = catalog._count_once(C, S)
    slot_queue: list[str] = []
    slot_cr = 0
    if ge is not None:
        slot_cr = ge.slot_credits
        order = [k[0] for k in ge.categories]
        need = {code: credits - cc.get(code, 0) for code, _n, credits in ge.categories}
        twice = ge.count_twice
        in_degree = {c for r in catalog._requirements for c in r.courses}
        for cid in sorted(counted):
            matching = _categories_of(ge, courses[cid].gen_ed)
            if twice is not None:
                for k in matching:
                    if k in twice:
                        need[k] = max(0, need[k] - courses[cid].credits)
                matching = ([] if cid in in_degree
                            else [k for k in matching if k not in twice])
            t = [k for k in matching if need[k] > 0]
            if t:
                best = max(t, key=lambda k: (need[k], -order.index(k)))
                need[best] = max(0, need[best] - courses[cid].credits)
        for code in order:
            slot_queue.extend([code] * -(-max(0, need[code]) // slot_cr))
        total_cc = cc.get("TOTAL", sum(v for k, v in cc.items() if k != "TOTAL"))
        so_far = (sum(courses[x].credits for x in counted)
                  + total_cc + slot_cr * len(slot_queue))
        slot_queue.extend(["ELECTIVE"] * -(-max(0, ge.total_credits - so_far) // slot_cr))

    # after[c]: the option that must be in an earlier quarter than c.
    after: dict[str, str] = {
        nxt: prev for seq in sequences for prev, nxt in zip(seq, seq[1:])
        if prev in S and nxt in S
    }

    dependents: dict[str, list[str]] = {c: [] for c in S}
    for d in S:
        links = {p for g in courses[d].prereqs for p in g}
        if d in after:
            links.add(after[d])
        for p in links:
            if p in dependents:
                dependents[p].append(d)
    heights: dict[str, int] = {}

    def height(c: str) -> int:
        if c not in heights:
            heights[c] = 1 + max((height(d) for d in dependents[c]), default=0)
        return heights[c]

    for c in S:
        height(c)

    # The prerequisites of the admission courses come first too.
    stack = list(needed)
    while stack:
        c = stack.pop()
        before = [next((x for x in S if x in without_majors_only(g)), None)
                  for g in courses[c].prereqs if not any(p in C for p in g)]
        before.append(after.get(c))
        for p in before:
            if p is not None and p not in needed:
                needed.add(p)
                stack.append(p)
    first_slots = path.gen_ed if waiting else frozenset()

    scheduled: set[str] = set()

    def ready_to_apply() -> bool:
        return needed <= scheduled and first_slots.isdisjoint(slot_queue)

    start_number = sy * 4 + so
    opening = None  # (quarter number, code) once the major's opening is known
    if waiting and ready_to_apply():
        opening = _opening(path, start_number, None)

    result: list[PlannedQuarter] = []
    for code, term in window:
        number = int(code[2:]) * 4 + _TERM_ORDER[term]
        applying = waiting and opening is None
        closed = waiting and (opening is None or number < opening[0])
        prior = C | scheduled
        eligible = [
            c for c in S
            if c not in scheduled and term in courses[c].offered
            and all(any(p in prior for p in g) for g in courses[c].prereqs)
            and (c not in after or after[c] in prior)
            and not (closed and c in catalog._majors_only)
        ]
        eligible.sort(key=lambda c: (-heights[c], c))
        chosen: list[str] = []
        placed: list[str] = []
        used = 0

        def take(candidates) -> None:
            nonlocal used
            for c in candidates:
                cr = courses[c].credits
                if used + cr <= max_credits:
                    chosen.append(c)
                    used += cr

        if applying:
            take([c for c in eligible if c in needed])
            for slot in [x for x in slot_queue if x in first_slots]:
                if used + slot_cr <= max_credits:
                    slot_queue.remove(slot)
                    placed.append(slot)
                    used += slot_cr
            take([c for c in eligible if c not in needed])
        else:
            take(eligible)
        scheduled.update(chosen)
        while slot_queue and used + slot_cr <= max_credits:
            placed.append(slot_queue.pop(0))
            used += slot_cr
        result.append(PlannedQuarter(code, tuple(sorted(chosen)), used, tuple(placed)))
        if applying and ready_to_apply():
            opening = _opening(path, start_number, number)

    left = [c for c in S if c not in scheduled]
    if left or slot_queue:
        raise InfeasiblePlanError("could not schedule all required courses",
                                  left, slot_queue)

    last = max((i for i, q in enumerate(result) if q.courses or q.slots), default=-1)
    quarters = tuple(result[: last + 1])
    status = None
    if path is not None:
        status = {"path": path.id, "assumed": admission is None,
                  "opens": None if opening is None else opening[1]}
    return Plan(catalog.degree_name, quarters, ignored,
                sum(q.credits for q in quarters), tuple(skipped), status,
                tuple(suggested))
