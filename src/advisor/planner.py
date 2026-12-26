"""Deterministic quarter-by-quarter course planner."""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from heapq import heapify, heappop, heappush
from itertools import islice, product
from types import MappingProxyType
from typing import Iterable, Iterator, Mapping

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
_MAX_SECOND_TRIES = 5  # combinations of sequence options after the first picks
# The course selections made so far, while _shared_preparation() is open.
_PREPARED: ContextVar[dict | None] = ContextVar("_PREPARED", default=None)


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
    counts_as: str | None = None  # a course that this one can stand in for
    min_credits: int = 0  # earned before the course, where the plan fits so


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
class _Limit:
    """"department_limit": what one department's courses may count for."""
    department: str
    credits: int
    categories: frozenset[str]  # the limit is for these together


@dataclass(frozen=True)
class _GenEd:
    slot_credits: int
    total_credits: int
    categories: tuple[tuple[str, str, int], ...]  # (code, name, credits)
    accepts: Mapping[str, frozenset[str]]  # code -> labels that count
    count_twice: frozenset[str] | None = None  # None: one category per course
    limit: _Limit | None = None


def _categories_of(ge: _GenEd, labels) -> list[str]:
    """The categories a course with these labels can count toward."""
    return [code for code, _n, _c in ge.categories
            if not ge.accepts[code].isdisjoint(labels)]


@dataclass(frozen=True)
class _SequenceOption:
    id: str
    slots: tuple[tuple[str, ...], ...]  # one course of each
    label: str = ""  # these two are only in degree requirements
    choice: str | None = None


@dataclass(frozen=True)
class _Req:
    type: str
    courses: tuple[str, ...]  # a sequence: those of all its options
    amount: int = 0
    suggested: tuple[str, ...] = ()
    own: bool = False  # "own_courses": shares none with other such ones
    # Only for a sequence, which _plain() turns into all_of and n_of.
    id: str = ""
    name: str = ""
    options: tuple[_SequenceOption, ...] = ()
    question: str | None = None
    choices: tuple[tuple[str, str], ...] = ()  # (id, label)


@dataclass(frozen=True)
class _Path:
    id: str
    label: str
    waits: bool = False  # False: the student is already admitted
    requirements: tuple[_Req, ...] = ()
    gen_ed: frozenset[str] = frozenset()
    starts: tuple[tuple[str, str], ...] = ()  # (starts term, done_by term)
    min_credits: int = 0  # earned before the admission courses count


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
    # course -> the courses whose counts_as names it
    _stand_ins: dict = field(repr=False, compare=False, default_factory=dict)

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
                or set(sp) - {"placement"}
                != {"id", "question", "default", "options"}):
            _fail("starting point needs exactly id, question, default, options")
        sid, question = sp["id"], sp["question"]
        if not isinstance(sid, str) or not sid or sid in ids:
            _fail(f"bad starting point id {sid!r}")
        ids.add(sid)
        if not isinstance(question, str) or not question:
            _fail(f"{sid}: bad question")
        placement = sp.get("placement", False)
        if not isinstance(placement, bool):
            _fail(f"{sid}: bad placement")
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
        # Placement levels don't have to lead into each other.
        for prev, course in [] if placement else zip(own, own[1:]):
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


def _is_text(value) -> bool:
    return isinstance(value, str) and value != ""


def _parse_choices(value, what: str) -> tuple:
    if not isinstance(value, list) or len(value) < 2:
        _fail(f"{what}: choices must be a list of at least two")
    choices: dict[str, str] = {}
    for c in value:
        if (not isinstance(c, dict) or set(c) != {"id", "label"}
                or not _is_text(c["id"]) or not _is_text(c["label"])
                or c["id"] in choices):
            _fail(f"{what}: bad choice")
        choices[c["id"]] = c["label"]
    return tuple(choices.items())


def _parse_sequence(r: dict, courses: dict, admission: bool) -> _Req:
    """One "sequence" requirement, of the degree or of an admission path."""
    allowed = {"name", "type", "id", "options"}
    keys = {"id", "slots"}
    if not admission:
        allowed |= {"own_courses", "question", "choices"}
        keys |= {"label"}
    sid = r.get("id")
    if not _is_text(sid):
        _fail(f"sequence: bad id {sid!r}")
    extra = set(r) - allowed
    if extra:
        _fail(f"{sid}: unknown field(s) {sorted(map(str, extra))}")
    if ("question" in r) != ("choices" in r):
        _fail(f"{sid}: question and choices come together")
    question, choices = None, ()
    if "question" in r:
        question = r["question"]
        if not _is_text(question):
            _fail(f"{sid}: bad question")
        choices = _parse_choices(r["choices"], sid)
        keys |= {"choice"}
    own = r.get("own_courses", False)
    if not isinstance(own, bool):
        _fail(f"{sid}: bad own_courses")
    raw = r.get("options")
    if not isinstance(raw, list) or len(raw) < 2:
        _fail(f"{sid}: options must be a list of at least two")
    options: list[_SequenceOption] = []
    ids: set[str] = set()
    for o in raw:
        if not isinstance(o, dict) or set(o) != keys:
            _fail(f"{sid}: an option needs exactly {sorted(keys)}")
        oid = o["id"]
        if not _is_text(oid) or oid in ids:
            _fail(f"{sid}: bad option id {oid!r}")
        ids.add(oid)
        if "label" in keys and not _is_text(o["label"]):
            _fail(f"{sid}: {oid}: bad label")
        if "choice" in keys and o["choice"] not in [c for c, _ in choices]:
            _fail(f"{sid}: {oid}: unknown choice {o['choice']!r}")
        slots = o["slots"]
        if (not isinstance(slots, list) or not slots
                or not all(isinstance(x, list) and x
                           and all(isinstance(c, str) for c in x)
                           for x in slots)):
            _fail(f"{sid}: {oid}: bad slots")
        named = [c for x in slots for c in x]
        for c in named:
            if c not in courses:
                _fail(f"{sid}: {oid}: unknown course {c!r}")
        if len(set(named)) != len(named):
            _fail(f"{sid}: {oid}: a course is in it twice")
        options.append(_SequenceOption(
            oid, tuple(tuple(x) for x in slots), o.get("label", ""),
            o.get("choice")))
    unused = {c for c, _ in choices} - {o.choice for o in options}
    if unused:
        _fail(f"{sid}: no option has the choice {sorted(unused)}")
    name = r.get("name")
    return _Req(
        "sequence",
        tuple(dict.fromkeys(c for o in options for x in o.slots for c in x)),
        own=own, id=sid, name=name if _is_text(name) else sid,
        options=tuple(options), question=question, choices=choices)


def _courses_of(requirement: dict) -> list[str]:
    """The courses that a requirement of a degree file names."""
    if requirement.get("type") != "sequence":
        return requirement["courses"]
    return list(dict.fromkeys(
        c for o in requirement["options"] for slot in o["slots"]
        for c in slot))


def _parse_requirements(value: list, courses: dict,
                        admission: bool = False) -> tuple:
    reqs = []
    reserved: set[str] = set()  # courses that an own_courses one must have
    sequence_ids: set[str] = set()
    for i, r in enumerate(value):
        if not isinstance(r, dict):
            _fail("requirement must be an object")
        if r.get("type") == "sequence":
            req = _parse_sequence(r, courses, admission)
            if req.id in sequence_ids:
                _fail(f"two sequences have the id {req.id!r}")
            sequence_ids.add(req.id)
            if req.own:
                ones = {x[0] for o in req.options for x in o.slots
                        if len(x) == 1}
                if not reserved.isdisjoint(ones):
                    _fail(f"{req.name}: {sorted(reserved & ones)} already "
                          "needed by another requirement with own_courses")
                reserved.update(ones)
            reqs.append(req)
            continue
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
        own = r.get("own_courses", False)
        if not isinstance(own, bool):
            _fail(f"{r.get('name') or f'requirement {i + 1}'}: "
                  "bad own_courses")
        if t == "all_of":
            if own:
                if not reserved.isdisjoint(cl):
                    _fail(f"{r.get('name') or f'requirement {i + 1}'}: "
                          f"{sorted(reserved & set(cl))} already needed by "
                          "another requirement with own_courses")
                reserved.update(cl)
            reqs.append(_Req(t, tuple(cl), own=own))
        elif t == "n_of":
            n = r.get("n")
            if not _is_int(n) or not 1 <= n <= len(cl):
                _fail("bad n")
            reqs.append(_Req(t, tuple(cl), n, tuple(suggested), own))
        elif t == "credits":
            m = r.get("min")
            if not _is_int(m) or m < 1 or m > sum(courses[x].credits for x in cl):
                _fail("bad min")
            reqs.append(_Req(t, tuple(cl), m, tuple(suggested), own))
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
        extra = set(p) - {"id", "label", "requirements", "gen_ed", "starts",
                          "min_credits"}
        if extra:
            _fail(f"{pid}: unknown field(s) {sorted(map(str, extra))}")
        reqs = p.get("requirements")
        if not isinstance(reqs, list):
            _fail(f"{pid}: bad requirements")
        if any(isinstance(r, dict) and "own_courses" in r for r in reqs):
            _fail(f"{pid}: own_courses is not allowed before admission")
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
        min_credits = p.get("min_credits", 0)
        if not _is_int(min_credits) or min_credits < 0:
            _fail(f"{pid}: bad min_credits")
        paths.append(_Path(
            pid, label, True, _parse_requirements(reqs, courses, True),
            frozenset(gen_ed),
            tuple((e["starts"], e["done_by"]) for e in starts), min_credits))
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


def _flow(usable: dict, demand: dict, capacity) -> dict | None:
    """Let every requirement draw its demand from its usable items, where an
    item can be split between requirements up to its capacity. Returns
    {item: {requirement: amount}}, or None if the demands can't all be met.
    """
    used: dict = {}
    held: dict = {}

    def draw(j, want: int, seen: set) -> int:
        for k in usable[j]:
            if k in seen:
                continue
            seen.add(k)
            got = min(want, capacity(k) - used.get(k, 0))
            if got > 0:
                used[k] = used.get(k, 0) + got
            else:
                # Full: take it from a holder that can draw elsewhere.
                for other, amount in list(held.get(k, {}).items()):
                    if other == j or not amount:
                        continue
                    got = draw(other, min(want, amount), seen)
                    if got:
                        held[k][other] -= got
                        break
            if got > 0:
                mine = held.setdefault(k, {})
                mine[j] = mine.get(j, 0) + got
                return got
        return 0

    for j, want in demand.items():
        while want > 0:
            got = draw(j, want, set())
            if not got:
                return None
            want -= got
    return held


def _bits(mask: int):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def _can_share(courses: dict, overlaps: dict, reqs: list, needs: list,
               available: set, reserved: frozenset, exempt: set) -> bool:
    """Whether the available courses can be shared out so that requirement j
    gets needs[j] (courses for n_of, else credits) and no course goes to two.

    reserved courses are taken. Overlapping courses don't both count, except
    a (course, j) pair in exempt, which counts for requirement j regardless.

    The search is exact. In each state it first checks bounds that rule the
    state out, then tries to turn one of them into a full sharing-out, and
    only then splits on whether one course goes to one requirement.
    """
    by_count = [r.type == "n_of" for r in reqs]
    items = sorted({c for r in reqs for c in r.courses
                    if c in available and c not in reserved})
    index = {c: i for i, c in enumerate(items)}
    credits = [courses[c].credits for c in items]
    conflicts = [sum(1 << index[o] for o in overlaps.get(c, ()) if o in index)
                 for c in items]
    free = [0] * len(reqs)  # the items that are exempt for requirement j
    first = [0] * len(reqs)  # the items that requirement j can use
    for j, r in enumerate(reqs):
        for c in r.courses:
            if c not in index:
                continue
            if (c, j) in exempt:
                free[j] |= 1 << index[c]
            elif not reserved.isdisjoint(overlaps.get(c, ())):
                continue
            first[j] |= 1 << index[c]

    # Items that all overlap each other form a unit, which counts only once.
    exempted = 0
    for mask in free:
        exempted |= mask
    units: list[int] = []
    unit_of: list[int] = []
    for i in range(len(items)):
        u = len(units)
        if not exempted >> i & 1:
            u = next((n for n, members in enumerate(units)
                      if not members & exempted
                      and members & conflicts[i] == members), u)
        if u == len(units):
            units.append(0)
        units[u] |= 1 << i
        unit_of.append(u)

    # Items that any requirement could swap for each other.
    kinds: dict[tuple, int] = {}
    kind = [(credits[i], tuple((first[j] >> i & 1, free[j] >> i & 1)
                               for j in range(len(reqs))),
             i + 1 if conflicts[i] else 0) for i in range(len(items))]
    for i, k in enumerate(kind):
        kinds[k] = kinds.get(k, 0) | 1 << i
    # Requirements with the same choices can swap what they still need.
    alike: dict[tuple, list[int]] = {}
    for j in range(len(reqs)):
        alike.setdefault((by_count[j], first[j], free[j]), []).append(j)

    def value(i: int, j: int) -> int:
        return 1 if by_count[j] else credits[i]

    def share(left: tuple, cand: tuple, usable: dict, held: dict) -> bool:
        """Whether the matching of units, topped up, meets every need."""
        rest = list(left)
        taken = blocked = 0

        def give(i: int, j: int) -> bool:
            nonlocal taken, blocked
            bit = 1 << i
            if taken & bit or (blocked & bit and not free[j] & bit):
                return False
            taken |= bit
            if not free[j] & bit:
                blocked |= conflicts[i]
            rest[j] -= value(i, j)
            return True

        for u, holders in held.items():
            for j, amount in holders.items():
                if amount:
                    any(give(i, j) for i in usable[j] if unit_of[i] == u)
        for j in usable:
            for i in usable[j]:
                if rest[j] <= 0:
                    break
                give(i, j)
        return all(n <= 0 for n in rest)

    stack = [(tuple(needs), tuple(first))]
    seen: set = set()
    while stack:
        left, cand = stack.pop()
        unmet = [j for j, n in enumerate(left) if n > 0]
        if not unmet:
            return True
        key = tuple(tuple(sorted((max(left[j], 0), cand[j] if left[j] > 0 else 0)
                                 for j in group))
                    for group in alike.values())
        if key in seen:
            continue
        seen.add(key)

        # Each requirement needs at least so many courses and credits.
        usable = {j: sorted(_bits(cand[j]), key=lambda i: (-credits[i], i))
                  for j in unmet}
        fewest, least = {}, {}
        for j in unmet:
            total = count = 0
            for i in usable[j]:
                if total >= left[j]:
                    break
                total += value(i, j)
                count += 1
            if total < left[j]:
                break
            fewest[j] = count
            if by_count[j]:
                least[j] = sum(credits[i] for i in usable[j][-count:])
                continue
            sums = 1  # bit n: some of the courses add up to n credits
            for i in usable[j]:
                sums |= sums << credits[i]
            over = sums >> left[j]
            least[j] = left[j] + (over & -over).bit_length() - 1
        if len(fewest) < len(unmet):
            continue
        in_units = {j: list(dict.fromkeys(unit_of[i] for i in usable[j]))
                    for j in unmet}
        held = _flow(in_units, fewest, lambda u: 1)
        if held is None:
            continue
        if share(left, cand, usable, held):
            return True
        worth = [max(credits[i] for i in _bits(members)) for members in units]
        if _flow(in_units, least, lambda u: worth[u]) is None:
            continue

        # Split on a course for the requirement with the least to spare.
        j = min(unmet, key=lambda h: (len(usable[h]) - fewest[h], h))
        i = min(usable[j], key=lambda k: (
            sum(cand[h] >> k & 1 for h in unmet), -credits[k], k))
        without = list(cand)
        without[j] &= ~kinds[kind[i]]
        stack.append((left, tuple(without)))
        rest = list(left)
        rest[j] -= value(i, j)
        with_it = [mask & ~(1 << i) for mask in cand]
        if not free[j] >> i & 1:
            with_it = [mask & ~(conflicts[i] & ~free[h])
                       for h, mask in enumerate(with_it)]
        stack.append((tuple(rest), tuple(with_it)))
    return False


# Every way of giving out completed courses is searched when this many of them
# are on several lists or have overlaps. With more, only so many ways are kept
# and filled.
_EXACT_CONTESTED = 10
_MAX_WAYS_KEPT = 200
_MAX_WAYS_FILLED = 100
# A course with only one place to go is also tried as not given out, which can
# change what gets picked for the rest. This many such tries are filled.
_MAX_WITHHELD = 100


def _ways(courses: dict, overlaps: dict, reqs: list, completed: set,
          reserved: frozenset) -> tuple[list, bool]:
    """The ways to give completed courses to the labeled n_of and credits
    requirements, and whether none was left out.

    A way is (levels, the courses given that have overlaps or several lists),
    where levels[j] are the amounts reqs[j] can get, the largest first: they
    differ in which of the courses that only it lists are given to it.
    """
    listed = reserved.union(*(r.courses for r in reqs))

    def value(j: int, c: str) -> int:
        return 1 if reqs[j].type == "n_of" else courses[c].credits

    only = [{0} for _ in reqs]  # sums of the courses that only reqs[j] lists
    contested = []  # (course, the requirements that list it)
    for c in sorted(completed):
        takers = [j for j, r in enumerate(reqs) if c in r.courses]
        others = overlaps.get(c, frozenset())
        if not takers or c in reserved or not reserved.isdisjoint(others):
            continue
        if len(takers) == 1 and listed.isdisjoint(others):
            j = takers[0]
            only[j] |= {min(a + value(j, c), reqs[j].amount) for a in only[j]}
        else:
            contested.append((c, takers))

    def order(key: tuple) -> tuple:
        """The least left to plan first."""
        now, shut = key
        return (sum(max(r.amount - g - max(o), 0)
                    for r, g, o in zip(reqs, now, only)), now, sorted(shut))

    exact = len(contested) <= _EXACT_CONTESTED
    # (what each one gets, the courses that no longer count) -> courses given
    ways = {((0,) * len(reqs), frozenset()): frozenset()}
    for c, takers in contested:
        for (now, shut), held in list(ways.items()):
            if c in shut:
                continue
            for j in takers:
                if now[j] >= reqs[j].amount:
                    continue
                more = list(now)
                more[j] = min(now[j] + value(j, c), reqs[j].amount)
                key = (tuple(more),
                       shut | (overlaps.get(c, frozenset()) & listed))
                ways.setdefault(key, held | {c})
        if not exact and len(ways) > _MAX_WAYS_KEPT:
            ways = {k: ways[k]
                    for k in sorted(ways, key=order)[:_MAX_WAYS_KEPT]}
    return [(tuple(tuple(sorted({min(g + a, r.amount) for a in o},
                                reverse=True))
                   for r, g, o in zip(reqs, key[0], only)), ways[key])
            for key in sorted(ways, key=order)], exact


def _parse_limit(value, codes: set) -> _Limit:
    if (not isinstance(value, dict)
            or set(value) != {"department", "credits", "categories"}):
        _fail("department_limit needs exactly department, credits, categories")
    department, credits = value["department"], value["credits"]
    categories = value["categories"]
    if not isinstance(department, str) or not department:
        _fail("department_limit: bad department")
    if not _is_int(credits) or credits < 0:
        _fail("department_limit: bad credits")
    if not _is_str_list(categories) or any(c not in codes for c in categories):
        _fail("department_limit: bad categories")
    return _Limit(department, credits, frozenset(categories))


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
        limit = None
        if "department_limit" in ge:
            limit = _parse_limit(ge["department_limit"], seen_codes)
        # Only checked here: it is a note for the student, not part of a plan.
        language = ge.get("foreign_language", 0)
        if not _is_int(language) or language < 0:
            _fail("bad foreign_language")
        gen_ed = _GenEd(sc, tc, tuple(cats), accepts, count_twice, limit)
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
        counts_as = c.get("counts_as")
        if "counts_as" in c and (not isinstance(counts_as, str)
                                 or counts_as == cid
                                 or counts_as not in raw_courses):
            _fail(f"{cid}: bad counts_as")
        min_credits = c.get("min_credits", 0)
        if not _is_int(min_credits) or min_credits < 0:
            _fail(f"{cid}: bad min_credits")
        courses[cid] = _Course(cid, title, credits, groups,
                               frozenset(offered), tuple(tags), recommended,
                               counts_as, min_credits)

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

    by_id = {r.id: r for r in reqs if r.type == "sequence"}
    for path in admission.paths if admission else ():
        for r in path.requirements:
            if r.type == "sequence" and r.id in by_id:
                missing = ({o.id for o in by_id[r.id].options}
                           - {o.id for o in r.options})
                if missing:
                    _fail(f"{path.id}: {r.id} has no option {sorted(missing)}")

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
    stand_ins: dict[str, tuple] = {}
    for cid, c in courses.items():
        if c.counts_as is not None:
            stand_ins[c.counts_as] = (*stand_ins.get(c.counts_as, ()), cid)
    return Catalog(name, courses, reqs, unlocks_t, names, gen_ed, starting,
                   {k: frozenset(v) for k, v in overlaps.items()},
                   blocked, majors_only, admission,
                   _needing(courses, unlocks_t, blocked),
                   _needing(courses, unlocks_t, blocked | majors_only),
                   stand_ins)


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
    # sequence id -> the option this plan uses
    _picked: Mapping = field(default_factory=dict, compare=False, repr=False)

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


def _slots_of(option: _SequenceOption) -> set[str]:
    return {c for slot in option.slots for c in slot}


def _candidates(courses: dict, req: _Req, C: set, done: set,
                choice: str | None) -> list[_SequenceOption]:
    """The options of a sequence that may be planned, the best one first.

    C has the completed courses, and done also what they count as.
    Without a choice, the options of the first choice are allowed, unless a
    completed course is only in options of other choices: then all are.
    """
    if choice is None and req.choices:
        first = req.choices[0][0]
        usual_courses = set().union(
            *(_slots_of(o) for o in req.options if o.choice == first))
        others = set().union(*map(_slots_of, req.options)) - usual_courses
        if C.isdisjoint(others):
            choice = first
    allowed = [o for o in req.options if choice in (None, o.choice)]
    default = allowed[0]
    usual = _slots_of(default)

    def order(o: _SequenceOption) -> tuple:
        left = sum(courses[slot[0]].credits for slot in o.slots
                   if done.isdisjoint(slot))
        return left, -sum(courses[c].credits for c in _slots_of(o) & C)

    # Another option only counts if the student has started it.
    return sorted([default] + [o for o in allowed[1:]
                               if not C.isdisjoint(_slots_of(o) - usual)],
                  key=order)


def _chosen_sequences(catalog: Catalog, sequences) -> dict[str, str]:
    """The caller's sequence choices, checked."""
    if sequences is None:
        return {}
    if not isinstance(sequences, Mapping):
        raise InputError("sequences must be a mapping")
    asked = {r.id: [c for c, _ in r.choices]
             for r in catalog._requirements if r.question is not None}
    chosen = {}
    for k, v in sequences.items():
        if k not in asked:
            raise InputError(f"unknown sequence: {k!r}")
        if not isinstance(v, str) or v not in asked[k]:
            raise InputError(f"bad choice for {k!r}: {v!r}")
        chosen[k] = v
    return chosen


def _sequence_questions(catalog: Catalog) -> list[dict]:
    """The sequences that the student is asked about."""
    return [{"id": r.id, "question": r.question,
             "choices": [{"id": c, "label": label} for c, label in r.choices]}
            for r in catalog._requirements if r.question is not None]


def _completed_courses(courses: dict, completed: list) -> tuple[set, set, set]:
    """(all ids given, those in the catalog, those and what they count as)."""
    normed = {_normalize(x) for x in completed}
    C = {x for x in normed if x in courses}
    done = C | {courses[c].counts_as for c in C if courses[c].counts_as}
    return normed, C, done


def _picked_options(catalog: Catalog, chosen: dict, C: set,
                    done: set) -> dict[str, _SequenceOption]:
    """The first pick for each sequence of the degree."""
    return {r.id: _candidates(catalog._courses, r, C, done, chosen.get(r.id))[0]
            for r in catalog._requirements if r.type == "sequence"}


def _other_picks(catalog: Catalog, chosen: dict, completed: list):
    """The other ways to pick from the candidates, in the order to try them:
    by the sum of the positions, then the last sequence changes first."""
    _, C, done = _completed_courses(catalog._courses, completed)
    sequences = [r for r in catalog._requirements if r.type == "sequence"]
    candidates = [_candidates(catalog._courses, r, C, done, chosen.get(r.id))
                  for r in sequences]
    positions = sorted(product(*(range(len(c)) for c in candidates)),
                       key=lambda p: (sum(p), p))
    for way in positions[1:]:  # the first is all first picks
        yield {r.id: c[i] for r, c, i in zip(sequences, candidates, way)}


def _resolve_sequences(catalog: Catalog, sequences=None,
                       completed: Iterable[str] = (),
                       plan: Plan | None = None) -> list[dict]:
    """The option used for each sequence that has a question: the plan's, or
    without a plan the first pick."""
    chosen = _chosen_sequences(catalog, sequences)
    _, C, done = _completed_courses(catalog._courses,
                                    _completed_list(completed))
    picked = (plan._picked if plan is not None
              else _picked_options(catalog, chosen, C, done))
    return [{"id": r.id, "choice": picked[r.id].choice,
             "option": picked[r.id].id, "label": picked[r.id].label,
             "assumed": r.id not in chosen}
            for r in catalog._requirements if r.question is not None]


def _plain(catalog: Catalog, requirements: tuple, picked: dict, C: set,
           done: set) -> list[_Req]:
    """The requirements with each sequence replaced by its picked option:
    an all_of of its one-course slots and an n_of for each other slot."""

    def option_of(r: _Req) -> _SequenceOption:
        """The option with the picked one's id, in an admission path too."""
        if r.id not in picked:
            return _candidates(catalog._courses, r, C, done, None)[0]
        return next(o for o in r.options if o.id == picked[r.id].id)

    # The courses that a labeled requirement takes by itself.
    claimed: set[str] = set()
    for r in requirements:
        if r.own and r.type == "all_of":
            claimed.update(r.courses)
        elif r.own and r.type == "sequence":
            claimed.update(x[0] for x in option_of(r).slots if len(x) == 1)

    result = []
    for r in requirements:
        if r.type != "sequence":
            result.append(r)
            continue
        ones: list[str] = []
        several: list[tuple[str, ...]] = []
        for slot in option_of(r).slots:
            if len(slot) == 1:
                ones.append(slot[0])
                continue
            # A completed course that only counts as one of the slot's fills
            # it, which an n_of wouldn't see.
            stood_for = None
            if C.isdisjoint(slot):
                stood_for = next((c for c in slot if c in done
                                  and not (r.own and c in claimed)), None)
            if stood_for is None:
                several.append(slot)
            else:
                ones.append(stood_for)
                if r.own:
                    claimed.add(stood_for)
        if ones:
            result.append(_Req("all_of", tuple(ones), own=r.own))
        result.extend(_Req("n_of", slot, 1, (slot[0],), r.own)
                      for slot in several)
    return result


def make_plan(catalog: Catalog, start: str, graduate_by: str,
              completed: Iterable[str] = (), max_credits: int = 15,
              include_summer: bool = False,
              completed_credits: Mapping[str, int] | None = None,
              starting_points: Mapping[str, str] | None = None,
              admission: str | None = None,
              sequences: Mapping[str, str] | None = None) -> Plan:
    if isinstance(completed, Iterator):
        completed = list(completed)  # it may be read more than once

    def attempt(other: dict, first_picks: bool = False) -> Plan | None:
        return _plan_with(
            other, first_picks, catalog, start, graduate_by, completed,
            max_credits, include_summer, completed_credits, starting_points,
            admission, sequences)

    try:
        return attempt({}, True)
    except InfeasiblePlanError as first:
        # Second try: the other options that the student has started.
        others = _other_picks(
            catalog, _chosen_sequences(catalog, sequences),
            _completed_list(completed))
        for other in islice(others, _MAX_SECOND_TRIES):
            try:
                plan = attempt(other)
            except InfeasiblePlanError:
                continue
            if plan is not None:
                return plan
        raise first


@contextmanager
def _shared_preparation():
    """Within this, make_plan selects the courses only once for calls that
    differ just in the credit limit, the quarters or the credits earned."""
    token = _PREPARED.set({})
    try:
        yield
    finally:
        _PREPARED.reset(token)


def _select(catalog: Catalog, path: _Path | None, waiting: bool,
            picked: dict, requirements: list, C: set, done: set, starts: list,
            honors: bool, stand_ins: Mapping) -> tuple:
    """The courses to plan, and what their order depends on.

    Neither the quarters nor the credit limit plays a part, and scheduling
    changes nothing of what is returned.
    """
    courses = catalog._courses
    overlaps, blocked = catalog._overlaps, catalog._blocked
    # Completed courses can open a way around the courses that are limited.
    barred, gated = catalog._barred, catalog._gated
    if not barred.isdisjoint(done):
        barred = _needing(courses, catalog._unlocks, blocked, frozenset(done))
    if waiting and not gated.isdisjoint(done):
        gated = _needing(courses, catalog._unlocks,
                         blocked | catalog._majors_only, frozenset(done))
    path_requirements = (
        _plain(catalog, path.requirements, picked, C, done) if waiting else [])
    # The courses of the picked options, as a prerequisite can be one of them.
    # Those of one-course slots come before the suggested ones of other slots.
    in_slots: dict[str, int] = {}
    for r in catalog._requirements:
        if r.type == "sequence":
            for slot in picked[r.id].slots:
                rank = int(len(slot) > 1)
                in_slots[slot[0]] = min(rank, in_slots.get(slot[0], rank))
    # True while planning what may have to be finished before admission.
    before_admission = waiting

    S: dict[str, None] = {}

    def have(x: str, extra=None) -> bool:
        return x in C or x in S or (extra is not None and x in extra)

    def satisfied(x: str, extra=None) -> bool:
        """Whether a prerequisite that names x is met."""
        return have(x, extra) or any(have(h, extra)
                                     for h in stand_ins.get(x, ()))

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
        if in_slots:
            # Otherwise a course of another option might be planned, too.
            group = sorted(group, key=lambda p: in_slots.get(p, 2))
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
            if not any(satisfied(p, extra) for p in g):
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

    def preference(r: _Req, c: str, taken=None) -> tuple:
        """Suggested courses first, in their order. Overlapping ones last, and
        after them those that need another major's course."""
        if c in r.suggested:
            rank = (0, r.suggested.index(c), 0)
        else:
            rank = (1, cost(c), r.courses.index(c))
        return (c in barred, before_admission and c in gated,
                overlapping(c, taken), *rank)

    def pick(r: _Req, taken=frozenset()) -> str | None:
        """The best course that isn't planned yet, or in taken."""
        return min((c for c in r.courses if not have(c) and c not in taken),
                   key=lambda c: preference(r, c, taken), default=None)

    suggested: list[str] = []

    def counted_for(r: _Req, forced: list) -> list[str]:
        """The courses that count for a requirement without own_courses."""
        return catalog._count_once(
            [c for c in r.courses if c in C],
            [c for c in S if c in r.courses and c not in forced])[0] + forced

    def amount_of(r: _Req, counted: list) -> int:
        return (len(counted) if r.type == "n_of"
                else sum(courses[c].credits for c in counted))

    def fill(r: _Req, forced: list | None = None) -> list[str]:
        """Plan the courses for a requirement; return those that count.

        forced gets the ones picked because nothing else was left.
        """
        if r.type == "all_of":
            for c in r.courses:
                if c not in done:
                    add(c)
            return list(r.courses)
        forced = [] if forced is None else forced
        while True:
            counted = counted_for(r, forced)
            if amount_of(r, counted) >= r.amount:
                return counted
            best = pick(r)
            if best is None:
                return counted
            if overlapping(best):
                forced.append(best)
            if best in r.suggested:
                suggested.append(best)
            add(best)

    # Requirements with own_courses are met together. With only one of them
    # there is nothing to keep apart, so it is filled like any other.
    labeled = [r for r in requirements if r.own]
    if len(labeled) < 2:
        labeled = []
    # A completed course that stands in for one of an all_of is kept for it.
    reserved = frozenset(
        c if c in C or c not in done
        else next(h for h in stand_ins[c] if h in C)
        for r in labeled if r.type == "all_of" for c in r.courses)
    shared = [r for r in labeled if r.type != "all_of"]
    # Set by build() for one way of giving out the completed courses.
    taken = reserved  # reserved, and the completed courses given out
    shut: frozenset = frozenset()  # the courses that overlap one of taken
    needs: list[int] = []  # what each of shared met so far gets from S
    exempt: set[tuple[str, int]] = set()  # picked as nothing else was left
    added: list[str] = []  # planned for a labeled requirement
    answers: dict = {}  # of fits(): the ways ask many of the same questions

    def fits(amounts: list, extra=(), also=frozenset()) -> bool:
        """Whether the first of shared can get these amounts."""
        available, free = frozenset(S).union(extra), frozenset(exempt) | also
        key = tuple(amounts), available, free, shut
        if key not in answers:
            answers[key] = _can_share(courses, overlaps, shared[:len(amounts)],
                                      amounts, available, taken, free)
        return answers[key]

    def plan_own(j: int, c: str) -> None:
        """Plan a course from the list of shared[j]."""
        if have(c):
            return
        if overlapping(c, taken):
            exempt.add((c, j))
        if c in shared[j].suggested:
            suggested.append(c)
        before = len(S)
        add(c)
        added.extend(list(S)[before:])

    def most() -> int:
        """The most that the last one can get, when short of its amount."""
        low, high = 0, needs[-1] - 1
        while low < high:
            mid = (low + high + 1) // 2
            if fits(needs[:-1] + [mid]):
                low = mid
            else:
                high = mid - 1
        return low

    def make_room() -> bool:
        """When the last one has no course left to add: add courses for the
        earlier ones, so that they can give up one that it lists."""
        more = needs[:-1] + [most() + 1]
        for overlapped in (False, True):
            found = [
                (j, c) for j, r in enumerate(shared[:len(needs) - 1])
                for c in sorted(r.courses, key=lambda c: preference(r, c, taken))
                if not have(c) and c not in taken
                and (overlapped or not overlapping(c, taken))
            ]

            def helps(pairs) -> bool:
                return fits(more, [c for _j, c in pairs],
                            {(c, j) for j, c in pairs if overlapping(c, taken)})

            if not helps(found):
                continue
            # Drop every course that isn't needed, the least wanted first.
            for pair in reversed(list(found)):
                rest = [p for p in found if p != pair]
                if helps(rest):
                    found = rest
            for j, c in found:
                plan_own(j, c)
            return True
        return False

    def fill_own(r: _Req, got: int) -> None:
        needs.append(r.amount - got)
        while not fits(needs):
            best = pick(r, taken)
            if best is not None:
                plan_own(len(needs) - 1, best)
            elif not make_room():
                needs[-1] = most()  # treated as met with what it can get
                return

    def drop_unneeded(others: list) -> None:
        """Take out the courses that nothing needs, the last added first.

        others has (requirement, forced, total) of those without own_courses.
        """
        kept = {c for r in requirements if r.type == "all_of"
                for c in r.courses}
        nonlocal exempt
        changed = True
        while changed:
            changed = False
            for x in reversed(added):
                if x not in S or x in kept:
                    continue
                before, had_exempt = dict(S), exempt
                stands_for = courses[x].counts_as if honors else None
                # Without x, something else is left on the lists that have it,
                # unless it was itself one picked for want of anything else.
                if not overlapping(x, taken):
                    exempt = {(c, j) for c, j in exempt
                              if x not in shared[j].courses}
                del S[x]
                if (all(any(satisfied(p) for p in g)
                        for d in S for g in courses[d].prereqs
                        if x in g or stands_for in g)
                        and all(amount_of(r, counted_for(
                                    r, [] if x in r.courses and x not in forced
                                    else [c for c in forced if have(c)]))
                                >= min(r.amount, had)
                                for r, forced, had in others)
                        and fits(needs)):
                    changed = True
                else:
                    S.clear()
                    S.update(before)
                    exempt = had_exempt

    def build(got: tuple, given: frozenset) -> tuple:
        """Plan the degree requirements with these completed courses given.

        Returns what each of shared is short, when it can't be met.
        """
        nonlocal taken, shut
        taken = reserved | given
        shut = frozenset().union(*(overlaps.get(c, ()) for c in taken))
        needs.clear()
        exempt.clear()
        added.clear()
        others = []
        for r in requirements:
            if r in labeled and r.type != "all_of":
                fill_own(r, got[len(needs)])
                continue
            forced: list[str] = []
            before = len(S)
            counted = fill(r, forced)
            if r in labeled:  # an all_of, whose prerequisites may not stay
                added.extend(list(S)[before:])
            if r.type != "all_of":
                others.append((r, forced, amount_of(r, counted)))
        drop_unneeded(others)
        return tuple(r.amount - g - n for r, g, n in zip(shared, got, needs))

    def build_shortest() -> None:
        """Build with each way, and keep the best plan: the one that leaves the
        requirements least short, earlier ones first, then has the fewest
        courses."""
        ways, exact = _ways(courses, overlaps, shared, C, reserved)
        base, base_suggested = dict(S), list(suggested)
        # Every plan has these.
        fixed = set(base).union(
            c for r in requirements if r.type == "all_of"
            for c in r.courses if c not in done)
        open_to = [[c for c in r.courses if c not in C and c not in reserved]
                   for r in shared]
        anyway = len(fixed.difference(*open_to))  # count for none of shared
        # If new courses alone can meet all of shared, then each way's plan
        # has a different one for everything that it still needs.
        can_bound = _can_share(
            courses, overlaps, shared, [r.amount for r in shared],
            set(base).union(*open_to), reserved, set())
        largest = [sorted((1 if r.type == "n_of" else courses[c].credits
                           for c in cs), reverse=True)
                   for r, cs in zip(shared, open_to)]

        def got(i: int, down: tuple) -> tuple:
            return tuple(levels[k] for levels, k in zip(ways[i][0], down))

        def entry(i: int, down: tuple) -> tuple:
            """(lower bound on the courses in the plan, order, way)."""
            count = 0
            for r, g, values in (zip(shared, got(i, down), largest)
                                 if can_bound else ()):
                left = r.amount - g
                for v in values:
                    if left <= 0:
                        break
                    left -= v
                    count += 1
            return max(len(fixed), anyway + count), sum(down), i, down

        # The ways as they are, and then with less given out, step by step.
        queue = [entry(i, (0,) * len(shared)) for i in range(len(ways))]
        heapify(queue)
        seen = {(got(i, down), ways[i][1]) for _, _, i, down in queue}
        best = None  # (short, number of courses), then the plan
        enough = (0,) * len(shared)
        filled = withheld = 0
        while queue:
            bound, steps, i, down = heappop(queue)
            if best is not None and (
                    best[0][0] == enough and bound >= best[0][1]
                    or not exact and filled >= _MAX_WAYS_FILLED):
                break
            if steps and withheld >= _MAX_WITHHELD:
                continue
            filled += 1
            withheld += steps > 0
            S.clear()
            S.update(base)
            suggested[:] = base_suggested
            rank = build(got(i, down), ways[i][1]), len(S)
            if best is None or rank < best[0]:
                best = rank, dict(S), [c for c in suggested if c in S]
            for j, levels in enumerate(ways[i][0]):
                if down[j] + 1 < len(levels):
                    less = down[:j] + (down[j] + 1,) + down[j + 1:]
                    key = got(i, less), ways[i][1]
                    if key not in seen:
                        seen.add(key)
                        heappush(queue, entry(i, less))
        S.clear()
        S.update(best[1])
        suggested[:] = best[2]

    chains: list[list[str]] = []  # of starting courses, in the order taken
    needed: set[str] = set()  # to be finished before applying

    def gather(active: set) -> None:
        """Fill S, with the starting courses of the starting points whose
        numbers are in active."""
        nonlocal before_admission
        before_admission = waiting
        S.clear()
        suggested.clear()
        chains.clear()
        needed.clear()
        for i, (sp, resolved) in enumerate(zip(catalog._starting_points,
                                               starts)):
            if i not in active:
                continue
            options = [o.course for o in sp.options]
            first = options.index(resolved["start"])
            for c in options[first:]:
                add(c)
            # Include the option before start, in case something else needs it.
            chains.append(options[max(first - 1, 0):])

        # The planned courses that must be finished before applying.
        for r in path_requirements:
            total = 0
            for c in fill(r):
                if r.type != "all_of" and total >= r.amount:
                    break
                total += 1 if r.type == "n_of" else courses[c].credits
                if c in S:
                    needed.add(c)
        before_admission = False

        if shared:
            build_shortest()
        else:
            for r in requirements:
                fill(r)

    open_points = {i for i, resolved in enumerate(starts)
                   if resolved["start"] is not None}
    active = open_points
    # In a degree with a sequence, a starting point applies only if one of its
    # courses is needed: a requirement that completed courses don't meet asks
    # for or suggests it, or it gets planned anyway, say as a prerequisite.
    if any(r.type == "sequence" for r in catalog._requirements):
        wanted: set[str] = set()
        for r in [*requirements, *path_requirements]:
            if r.type == "all_of":
                wanted.update(c for c in r.courses if c not in done)
            elif amount_of(r, [c for c in r.courses if c in C]) < r.amount:
                wanted.update(r.suggested or r.courses)
        active = {i for i in open_points
                  if any(o.course in wanted
                         for o in catalog._starting_points[i].options)}
        if active != open_points:
            gather(active)
            active |= {i for i in open_points - active
                       if any(o.course in S
                              for o in catalog._starting_points[i].options)}
    gather(active)

    counted, skipped = catalog._count_once(C, S)
    # after[c]: the option that must be in an earlier quarter than c.
    after: dict[str, str] = {
        nxt: prev for seq in chains for prev, nxt in zip(seq, seq[1:])
        if prev in S and nxt in S
    }

    dependents: dict[str, list[str]] = {c: [] for c in S}
    for d in S:
        links = {p for g in courses[d].prereqs for p in g}
        for g in courses[d].prereqs:
            if not any(p in C or p in S for p in g):
                links.update(h for p in g for h in stand_ins.get(p, ()))
        if d in after:
            links.add(after[d])
        for p in links:
            if p in dependents:
                dependents[p].append(d)
    heights: dict[str, int] = {}

    def height(c: str) -> int:
        if c not in heights:
            heights[c] = 1  # ends a loop that counts_as could close
            heights[c] = 1 + max((height(d) for d in dependents[c]), default=0)
        return heights[c]

    for c in S:
        height(c)

    # The prerequisites of the admission courses come first too.
    stack = list(needed)
    while stack:
        c = stack.pop()
        before = [
            next((x for x in S if x in g),
                 next((x for p in g for x in stand_ins.get(p, ()) if x in S),
                      None))
            for g in map(without_majors_only, courses[c].prereqs)
            if done.isdisjoint(g)]
        before.append(after.get(c))
        for p in before:
            if p is not None and p not in needed:
                needed.add(p)
                stack.append(p)
    return S, counted, skipped, suggested, after, heights, needed


def _plan_with(other: dict, first_picks: bool, catalog: Catalog,
               start: str, graduate_by: str,
               completed, max_credits: int, include_summer: bool,
               completed_credits, starting_points, admission,
               sequences) -> Plan | None:
    """A plan with the options in other in place of the first picks.

    Without first_picks, None when it is clear early that there is no plan:
    the reason isn't reported then.
    """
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
    chosen_sequences = _chosen_sequences(catalog, sequences)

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
    # done: what completed courses satisfy, themselves and what they count as.
    normed, C, done = _completed_courses(courses, comp_raw)
    ignored = tuple(sorted(normed - C))
    # Stand-ins matter only to a student who completed one: for anyone else,
    # also when the plan itself has such a course, nothing changes.
    honors = any(courses[c].counts_as for c in C)
    stand_ins = catalog._stand_ins if honors else {}
    waiting = (path is not None and path.waits
               and C.isdisjoint(catalog._majors_only))
    picked = _picked_options(catalog, chosen_sequences, C, done)
    picked.update(other)
    requirements = _plain(catalog, catalog._requirements, picked, C, done)
    if not first_picks:
        # The courses of the all_of requirements are planned in any case.
        fixed = {c for r in requirements if r.type == "all_of"
                 for c in r.courses if c not in done}
        if sum(courses[c].credits for c in fixed) > len(window) * max_credits:
            return None

    prepared = _PREPARED.get()
    key = (id(catalog), frozenset(C), tuple(r["start"] for r in starts),
           None if path is None else path.id,
           tuple((k, o.id) for k, o in picked.items()))
    selected = None if prepared is None else prepared.get(key)
    if selected is None:
        selected = _select(catalog, path, waiting, picked, requirements, C,
                           done, starts, honors, stand_ins)
        if prepared is not None:
            prepared[key] = selected
    S, counted, skipped, suggested, after, heights, needed = selected

    slot_queue: list[str] = []
    slot_cr = 0
    if ge is not None:
        slot_cr = ge.slot_credits
        order = [k[0] for k in ge.categories]
        need = {code: credits - cc.get(code, 0) for code, _n, credits in ge.categories}
        twice = ge.count_twice
        in_degree = {c for r in requirements for c in r.courses}
        # So is a course that stands in for one that an all_of names.
        in_degree.update(
            h for r in requirements if r.type == "all_of"
            for c in r.courses if c not in C
            for h in stand_ins.get(c, ()) if h in C)
        limit = ge.limit
        left_of_limit = limit.credits if limit else 0
        for cid in sorted(counted):
            matching = _categories_of(ge, courses[cid].gen_ed)
            # What the course is worth to each category: less than its
            # credits where its department's limit is nearly used up.
            worth = dict.fromkeys(matching, courses[cid].credits)
            limited: frozenset = frozenset()
            if limit and cid.rsplit(" ", 1)[0] == limit.department:
                limited = limit.categories
                for k in limited.intersection(matching):
                    worth[k] = min(worth[k], left_of_limit)
            used = 0  # of the limit, once even for two of its categories
            if twice is not None:
                for k in matching:
                    if k in twice:
                        if k in limited and need[k] > 0:
                            used = worth[k]
                        need[k] = max(0, need[k] - worth[k])
                matching = ([] if cid in in_degree
                            else [k for k in matching if k not in twice])
            t = [k for k in matching if need[k] > 0 and worth[k] > 0]
            if t:
                best = max(t, key=lambda k: (need[k], -order.index(k)))
                need[best] = max(0, need[best] - worth[best])
                if best in limited:
                    used = worth[best]
            left_of_limit -= used
        for code in order:
            slot_queue.extend([code] * -(-max(0, need[code]) // slot_cr))
        total_cc = cc.get("TOTAL", sum(v for k, v in cc.items() if k != "TOTAL"))
        so_far = (sum(courses[x].credits for x in counted)
                  + total_cc + slot_cr * len(slot_queue))
        slot_queue.extend(["ELECTIVE"] * -(-max(0, ge.total_credits - so_far) // slot_cr))

    first_slots = path.gen_ed if waiting else frozenset()

    min_credits = path.min_credits if waiting else 0
    # Credits that count toward the degree: earned, and then planned.
    counting = set(counted)
    earned = (
        sum(courses[c].credits for c in counting & C)
        + cc.get("TOTAL", sum(v for k, v in cc.items() if k != "TOTAL")))
    start_number = sy * 4 + so

    def schedule(senior: bool) -> tuple:
        """Put S and the slots into quarters.

        With senior, a course waits for its min_credits.
        """
        scheduled: set[str] = set()
        slots = list(slot_queue)
        credits_by_now = earned

        def ready_to_apply() -> bool:
            return (needed <= scheduled and first_slots.isdisjoint(slots)
                    and credits_by_now >= min_credits)

        opening = None  # (quarter number, code) once the opening is known
        if waiting and ready_to_apply():
            opening = _opening(path, start_number, None)

        result: list[PlannedQuarter] = []
        for code, term in window:
            number = int(code[2:]) * 4 + _TERM_ORDER[term]
            applying = waiting and opening is None
            closed = waiting and (opening is None or number < opening[0])
            prior = C | scheduled
            met = prior
            if honors:
                met = prior | {courses[c].counts_as for c in prior}
            eligible = [
                c for c in S
                if c not in scheduled and term in courses[c].offered
                and all(any(p in met for p in g) for g in courses[c].prereqs)
                and (c not in after or after[c] in prior)
                and not (closed and c in catalog._majors_only)
                and not (senior and courses[c].min_credits > credits_by_now)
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
                for slot in [x for x in slots if x in first_slots]:
                    if used + slot_cr <= max_credits:
                        slots.remove(slot)
                        placed.append(slot)
                        used += slot_cr
                take([c for c in eligible if c not in needed])
            else:
                take(eligible)
            scheduled.update(chosen)
            while slots and used + slot_cr <= max_credits:
                placed.append(slots.pop(0))
                used += slot_cr
            credits_by_now += (
                sum(courses[c].credits for c in chosen if c in counting)
                + slot_cr * len(placed))
            result.append(PlannedQuarter(code, tuple(sorted(chosen)), used,
                                         tuple(placed)))
            if applying and ready_to_apply():
                opening = _opening(path, start_number, number)
        return result, opening, [c for c in S if c not in scheduled], slots

    result, opening, left, unplaced = schedule(True)
    # min_credits never makes a plan fail.
    if (left or unplaced) and any(courses[c].min_credits for c in S):
        result, opening, left, unplaced = schedule(False)
    if left or unplaced:
        raise InfeasiblePlanError("could not schedule all required courses",
                                  left, unplaced)

    last = max((i for i, q in enumerate(result) if q.courses or q.slots), default=-1)
    quarters = tuple(result[: last + 1])
    status = None
    if path is not None:
        status = {"path": path.id, "assumed": admission is None,
                  "opens": None if opening is None else opening[1]}
    return Plan(catalog.degree_name, quarters, ignored,
                sum(q.credits for q in quarters), tuple(skipped), status,
                tuple(suggested), picked)
