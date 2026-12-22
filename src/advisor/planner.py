"""Deterministic quarter-by-quarter course planner."""

from __future__ import annotations

import json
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


@dataclass(frozen=True)
class _Req:
    type: str
    courses: tuple[str, ...]
    amount: int = 0


@dataclass(frozen=True)
class Catalog:
    degree_name: str
    _courses: dict = field(repr=False, compare=False, default_factory=dict)
    _requirements: tuple = field(repr=False, compare=False, default=())
    _unlocks: dict = field(repr=False, compare=False, default_factory=dict)
    gen_ed_names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    _gen_ed: object = field(repr=False, compare=False, default=None)
    _starting_points: tuple = field(repr=False, compare=False, default=())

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
            if not _is_int(ccr) or not 1 <= ccr <= 100:
                _fail("bad category credits")
            seen_codes.add(code)
            cats.append((code, cname, ccr))
        gen_ed = _GenEd(sc, tc, tuple(cats))
    valid_codes = {k[0] for k in gen_ed.categories} if gen_ed else set()

    courses: dict[str, _Course] = {}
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
    reqs = []
    for r in reqs_raw:
        if not isinstance(r, dict):
            _fail("requirement must be an object")
        cl = r.get("courses")
        if (not isinstance(cl, list) or not cl
                or not all(isinstance(x, str) for x in cl)
                or len(set(cl)) != len(cl)
                or any(x not in courses for x in cl)):
            _fail("bad requirement courses")
        t = r.get("type")
        if t == "all_of":
            reqs.append(_Req(t, tuple(cl)))
        elif t == "n_of":
            n = r.get("n")
            if not _is_int(n) or not 1 <= n <= len(cl):
                _fail("bad n")
            reqs.append(_Req(t, tuple(cl), n))
        elif t == "credits":
            m = r.get("min")
            if not _is_int(m) or m < 1 or m > sum(courses[x].credits for x in cl):
                _fail("bad min")
            reqs.append(_Req(t, tuple(cl), m))
        else:
            _fail(f"bad requirement type {t!r}")

    starting = _parse_starting_points(degree.get("starting_points", []),
                                      courses)
    for sp in starting:
        for prev, nxt in zip(sp.options, sp.options[1:]):
            edges[nxt.course].append(prev.course)
    _check_acyclic(edges, "cycle between prerequisites and starting points")

    unlocks: dict[str, list[str]] = {cid: [] for cid in courses}
    for cid, c in courses.items():
        for p in {p for g in c.prereqs for p in g}:
            unlocks[p].append(cid)
    unlocks_t = {k: tuple(sorted(v)) for k, v in unlocks.items()}

    names = MappingProxyType({k[0]: k[1] for k in gen_ed.categories}) if gen_ed \
        else MappingProxyType({})
    return Catalog(name, courses, tuple(reqs), unlocks_t, names, gen_ed,
                   starting)


def load_catalog(path: str | os.PathLike) -> Catalog:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    try:
        data = json.loads(text)
    except ValueError as e:  # includes JSONDecodeError
        raise CatalogError(f"invalid JSON: {e}") from e
    return parse_catalog(data)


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

    def to_dict(self) -> dict:
        return {
            "degree_name": self.degree_name,
            "quarters": [
                {"term": q.term, "courses": list(q.courses),
                 "slots": list(q.slots), "credits": q.credits}
                for q in self.quarters
            ],
            "ignored_completed": list(self.ignored_completed),
            "total_credits": self.total_credits,
        }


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


def make_plan(catalog: Catalog, start: str, graduate_by: str,
              completed: Iterable[str] = (), max_credits: int = 15,
              include_summer: bool = False,
              completed_credits: Mapping[str, int] | None = None,
              starting_points: Mapping[str, str] | None = None) -> Plan:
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

    S: dict[str, None] = {}

    def have(x: str, extra=None) -> bool:
        return x in C or x in S or (extra is not None and x in extra)

    def add(x: str) -> None:
        if have(x):
            return
        for g in courses[x].prereqs:
            if not any(have(p) for p in g):
                add(g[0])
        S[x] = None

    def cost(x: str) -> int:
        added: set[str] = set()

        def sim(y: str) -> None:
            if have(y, added):
                return
            for g in courses[y].prereqs:
                if not any(have(p, added) for p in g):
                    sim(g[0])
            added.add(y)

        sim(x)
        return len(added)

    def pick(lst: tuple[str, ...]) -> str:
        best = None
        for pos, c in enumerate(lst):
            if have(c):
                continue
            key = (cost(c), pos)
            if best is None or key < best[0]:
                best = (key, c)
        return best[1]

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

    for r in catalog._requirements:
        if r.type == "all_of":
            for c in r.courses:
                add(c)
        elif r.type == "n_of":
            while sum(1 for c in r.courses if have(c)) < r.amount:
                add(pick(r.courses))
        else:
            while sum(courses[c].credits for c in r.courses if have(c)) < r.amount:
                add(pick(r.courses))

    slot_queue: list[str] = []
    slot_cr = 0
    if ge is not None:
        slot_cr = ge.slot_credits
        order = [k[0] for k in ge.categories]
        need = {code: credits - cc.get(code, 0) for code, _n, credits in ge.categories}
        for cid in sorted(C | set(S)):
            t = [k for k in courses[cid].gen_ed if need[k] > 0]
            if t:
                best = max(t, key=lambda k: (need[k], -order.index(k)))
                need[best] = max(0, need[best] - courses[cid].credits)
        for code in order:
            slot_queue.extend([code] * -(-max(0, need[code]) // slot_cr))
        total_cc = cc.get("TOTAL", sum(v for k, v in cc.items() if k != "TOTAL"))
        so_far = (sum(courses[x].credits for x in C)
                  + sum(courses[x].credits for x in S)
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

    scheduled: set[str] = set()
    result: list[PlannedQuarter] = []
    for code, term in window:
        prior = C | scheduled
        eligible = [
            c for c in S
            if c not in scheduled and term in courses[c].offered
            and all(any(p in prior for p in g) for g in courses[c].prereqs)
            and (c not in after or after[c] in prior)
        ]
        eligible.sort(key=lambda c: (-heights[c], c))
        chosen: list[str] = []
        used = 0
        for c in eligible:
            cr = courses[c].credits
            if used + cr <= max_credits:
                chosen.append(c)
                used += cr
        scheduled.update(chosen)
        placed: list[str] = []
        while slot_queue and used + slot_cr <= max_credits:
            placed.append(slot_queue.pop(0))
            used += slot_cr
        result.append(PlannedQuarter(code, tuple(sorted(chosen)), used, tuple(placed)))

    left = [c for c in S if c not in scheduled]
    if left or slot_queue:
        raise InfeasiblePlanError("could not schedule all required courses",
                                  left, slot_queue)

    last = max((i for i, q in enumerate(result) if q.courses or q.slots), default=-1)
    quarters = tuple(result[: last + 1])
    return Plan(catalog.degree_name, quarters, ignored,
                sum(q.credits for q in quarters))
