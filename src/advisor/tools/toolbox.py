"""Toolbox: four JSON-in / JSON-out tools over the planner and knowledge base."""

from __future__ import annotations

import copy
import functools
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from advisor.catalog_files import read_catalog
from advisor.knowledge import KnowledgeError
from advisor.knowledge.ingest import _used_courses
from advisor.knowledge.retriever import HybridRetriever
from advisor.knowledge.store import ChunkStore
from advisor.majors import load_major
from advisor.planner import (
    CatalogError,
    InfeasiblePlanError,
    InputError,
    _categories_of,
    _resolve_sequences,
    _shared_preparation,
    _sequence_questions,
    make_plan,
    parse_catalog,
    resolve_starting_points,
)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_OFFERED_ORDER = ("AU", "WI", "SP", "SU")
_MAX_ID = 20
_MAX_QUERY = 1000
_INTERNAL = "Unexpected error in tool."
_MAX_CREDITS = 400
# Above this, a plan needs the student's agreement.
_MAX_UNASKED_LIMIT = 18
_SOURCES = ("included", "extra", "unclear")

TOOL_NAMES: tuple[str, ...] = (
    "get_course", "get_unlocks", "make_plan", "search_knowledge")


def _short_names(catalog_path) -> dict[str, str]:
    """Id to short name, for the degree files next to `catalog_path`."""
    names = {}
    for f in Path(catalog_path).resolve().parent.glob("*.json"):
        try:
            degree = json.loads(f.read_text(encoding="utf-8"))["degree"]
            major, short = degree.get("id"), degree.get("short")
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue  # not a degree file
        if isinstance(major, str) and isinstance(short, str):
            names[major] = short
    return names


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    content: dict


class _ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> ToolResult:
    return ToolResult(False, {"error": code, "message": message or code})


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _compact(s: str) -> str:
    return re.sub(r"[\s\-]+", "", s.upper())


def _either(names: list[str]) -> str:
    """['A', 'B', 'C'] as 'A, B or C'."""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} or {names[-1]}"


def _is_credits(v) -> bool:
    return _is_int(v) and 0 <= v <= _MAX_CREDITS


def _check_area_credits(items, areas) -> dict:
    """Return {(area, source): credits} for the area_credits input."""
    if items is None:
        return {}
    if not isinstance(items, list):
        raise _ToolError("invalid_input",
                         "area_credits must be an array or null")
    reported: dict = {}
    for item in items:
        if (not isinstance(item, dict)
                or set(item) != {"area", "credits", "source"}):
            raise _ToolError(
                "invalid_input",
                "each area_credits item needs exactly area, credits, source")
        area, credits, source = item["area"], item["credits"], item["source"]
        if not isinstance(area, str) or area not in areas:
            raise _ToolError("invalid_input", f"unknown area: {area!r}")
        if not isinstance(source, str) or source not in _SOURCES:
            raise _ToolError("invalid_input", f"unknown source: {source!r}")
        if not _is_credits(credits):
            raise _ToolError(
                "invalid_input",
                f"area credits must be an integer from 0 to {_MAX_CREDITS}")
        reported[area, source] = reported.get((area, source), 0) + credits
    for area in areas:
        if sum(reported.get((area, s), 0) for s in _SOURCES) > _MAX_CREDITS:
            raise _ToolError(
                "invalid_input",
                f"area_credits for {area} add up to more than {_MAX_CREDITS}")
    return reported


def _split_area_credits(reported, areas, in_area, add_unexplained):
    """Split the reported area credits into three {area: credits} dicts:
    surely extra, undecided, and not added if the undecided ones aren't.

    in_area is what the listed courses can explain. add_unexplained says
    whether "included" credits beyond that are extra or left out.
    """
    extra, undecided, not_added = {}, {}, {}
    for area in areas:
        included = reported.get((area, "included"), 0)
        unclear = reported.get((area, "unclear"), 0)
        included_inside = min(included, in_area[area])
        unclear_inside = min(unclear, in_area[area] - included_inside)
        included_extra = included - included_inside if add_unexplained else 0
        extra[area] = (reported.get((area, "extra"), 0) + included_extra
                       + unclear - unclear_inside)
        undecided[area] = unclear_inside
        not_added[area] = included - included_extra + unclear_inside
    return extra, undecided, not_added


def _planner_credits(areas: dict, room) -> dict | None:
    """completed_credits for the planner; room is None when unlimited."""
    credits = {area: n for area, n in areas.items() if n}
    if room is not None:
        credits["TOTAL"] = room
    return credits or None


def _same_outcome(build, first_credits, second_credits) -> bool:
    def outcome(credits):
        try:
            return build(credits)
        except InfeasiblePlanError as e:
            return e.unscheduled, e.unscheduled_slots

    return outcome(first_credits) == outcome(second_credits)


def _quarter_facts(plan) -> dict:
    """What a plan dict (or None) says about its quarters."""
    quarters = plan["quarters"] if plan is not None else []
    with_courses = [q["term"] for q in quarters if q["courses"]]
    used = [q["term"] for q in quarters if q["courses"] or q["slots"]]
    heaviest = None
    if plan is not None:
        heaviest = max((q["credits"] for q in quarters), default=0)
    return {
        "last_course_quarter": with_courses[-1] if with_courses else None,
        "last_quarter": used[-1] if used else None,
        "heaviest_quarter_credits": heaviest,
        "summer_quarters": [t for t in used if t.startswith("SU")],
    }


_SCHEMAS = [
    {
        "name": "get_course",
        "description": (
            "Look up one UW course by its id (for example 'CSE 332'). Returns "
            "the title, credits, prerequisites (a list of groups; every group "
            "is required and any one course in a group satisfies it), the "
            "recommended courses (same grouping; advised by the catalog, not "
            "required), the "
            "quarters the course is offered (AU, WI, SP, SU), gen-ed "
            "categories, the courses it unlocks, and the catalog description "
            "with its source URL, plus any overlaps or major-only limit. Use "
            "it when the student asks about a specific course."),
        "input_schema": {
            "type": "object",
            "properties": {"course_id": {"type": "string"}},
            "required": ["course_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_unlocks",
        "description": (
            "List the courses that a given course directly unlocks, meaning "
            "the courses that name it in a prerequisite group. It lists only "
            "the direct unlocks, not the whole chain of later courses. It also "
            "lists recommended_for: courses for which the given course is "
            "recommended, not required. Use it "
            "when the student asks what taking a course lets them take next."),
        "input_schema": {
            "type": "object",
            "properties": {"course_id": {"type": "string"}},
            "required": ["course_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "make_plan",
        "description": (
            "Build a quarter-by-quarter course plan for the UW CS B.S. It "
            "needs a start quarter and a graduation quarter in the AU2026 "
            "format (AU, WI, SP or SU followed by a four-digit year). "
            "Optionally pass completed courses, a per-quarter credit cap, "
            "whether summer quarters may be used, and reported credits "
            "(area_credits, other_credits); the planner decides what counts. "
            "Returns the plan, or feasible=false with the "
            "courses that could not be scheduled. The result also has facts: "
            "the lowest credit limit that works with and without summer, the "
            "last quarter with named courses, the last quarter of the plan, "
            "the heaviest quarter's credits and the summers used. It has "
            "notes to follow and, if it doesn't fit, options; or it is only "
            "ask_student, a question to ask."),
        "input_schema": {
            "type": "object",
            "properties": {
                "start": {"type": "string"},
                "graduate_by": {"type": "string"},
                "completed": {"type": "array", "items": {"type": "string"}},
                "max_credits": {"type": "integer"},
                "include_summer": {"type": "boolean"},
                "area_credits": {
                    "type": ["array", "null"],
                    "items": {
                        "type": "object",
                        "properties": {
                            "area": {"type": "string"},
                            "credits": {"type": "integer"},
                            "source": {"type": "string",
                                       "enum": list(_SOURCES)},
                        },
                        "required": ["area", "credits", "source"],
                        "additionalProperties": False,
                    },
                    "description": (
                        "Credits the student said are in a gen-ed area; report "
                        "only what they said. included: they said they are from "
                        "the listed courses, or \"of the credits\" or \"of "
                        "those credits\", as in \"10 of the credits are in "
                        "natural sciences\". extra: they said another, "
                        "additional, more, on top of or besides, or are "
                        "answering about unused credits. unclear: only without "
                        "any such words, as in \"I have 10 credits in natural "
                        "sciences\"."),
                },
                "other_credits": {
                    "type": ["integer", "null"],
                    "description": (
                        "Credits the student said they have on top of the "
                        "listed courses, when they gave no overall total; "
                        "includes any extra area credits."),
                },
                "total_credits_earned": {
                    "type": ["integer", "null"],
                    "description": (
                        "Every credit the student says they have earned so "
                        "far, including the courses in completed. Copy the "
                        "number they gave, now or earlier in the "
                        "conversation; don't add or subtract anything. null "
                        "if they never gave a total. Not the per-quarter limit. "
                        "Keep passing it in follow-ups."),
                },
            },
            "required": ["start", "graduate_by", "total_credits_earned"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_knowledge",
        "description": (
            "Search the UW knowledge base and return the most relevant text "
            "passages with their sources. Use it for questions about "
            "admissions, degree requirements, policies and other general UW "
            "information that the other tools do not cover."),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
]


def _load_json(path, what: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeError, TypeError, ValueError) as e:
        raise CatalogError(f"cannot read {what}: {e}") from e
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as e:
        raise CatalogError(f"invalid JSON in {what}: {e}") from e


class Toolbox:
    def __init__(self, catalog_path=None, descriptions_path=None,
                 retriever=None):
        if catalog_path is None:
            catalog_path = _PROJECT_ROOT / "data" / "degrees" / "cs.json"
        if descriptions_path is None:
            descriptions_path = (_PROJECT_ROOT / "data" / "knowledge"
                                 / "course_descriptions.json")
        try:
            raw = read_catalog(catalog_path)
        except (OSError, TypeError, ValueError) as e:
            raise CatalogError(f"cannot read catalog: {e}") from e
        try:
            self._catalog = parse_catalog(raw)
        except CatalogError:
            raise
        except Exception as e:
            raise CatalogError(f"invalid catalog: {e}") from e
        self.major = load_major(raw)
        self._short_names = {**_short_names(catalog_path),
                             self.major.id: self.major.short}
        self._courses: dict = raw["courses"]
        self._used = set(_used_courses(raw))
        self._degree_credits: int = raw.get("gen_ed", {}).get(
            "total_credits", 0)

        desc = _load_json(descriptions_path, "descriptions file")
        if not isinstance(desc, dict):
            raise CatalogError("descriptions file must be a JSON object")
        for k, v in desc.items():
            if (not isinstance(v, dict)
                    or not isinstance(v.get("description"), str)
                    or not isinstance(v.get("source"), str)):
                raise CatalogError(
                    f"descriptions entry {k!r} must have string "
                    "'description' and 'source'")
        self._desc = desc

        # direct unlocks, computed from the catalog prereq groups
        unlocks: dict[str, set[str]] = {cid: set() for cid in self._courses}
        for cid, c in self._courses.items():
            for group in c["prereqs"]:
                for p in group:
                    if p in unlocks:
                        unlocks[p].add(cid)
        self._unlocks = {k: sorted(v) for k, v in unlocks.items()}

        by_compact: dict[str, list[str]] = {}
        for cid in self._courses:
            by_compact.setdefault(_compact(cid), []).append(cid)
        self._by_compact = {k: v[0] for k, v in by_compact.items()
                            if len(v) == 1}

        self._retriever = retriever
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def schemas(self) -> list[dict]:
        schemas = copy.deepcopy(_SCHEMAS)
        tool = next(s for s in schemas if s["name"] == "make_plan")
        tool["description"] = tool["description"].replace(
            "UW CS B.S.", f"UW {self.major.short} {self.major.degree_type}")
        if self.major.id != "cs" and self.major.example_course:
            # The example is a CS course.
            lookup = next(s for s in schemas if s["name"] == "get_course")
            lookup["description"] = lookup["description"].replace(
                "CSE 332", self.major.example_course)
        areas = list(self._catalog.gen_ed_names)
        if areas:
            item = tool["input_schema"]["properties"]["area_credits"]["items"]
            item["properties"]["area"]["enum"] = areas
        points = self._catalog.starting_points
        if points:
            tool["input_schema"]["properties"]["starting_points"] = {
                "type": ["object", "null"],
                "additionalProperties": {"type": "string"},
            }
            texts = []
            for p in points:
                options = ", ".join(f"{o['course']} ({o['label']})"
                                    for o in p["options"])
                texts.append(f"'{p['id']}' ({p['question']}) takes one of "
                             f"{options}; default {p['default']}")
            tool["description"] += (
                " Optionally pass starting_points, an object mapping an id to "
                "the course the student starts in: " + ". ".join(texts) + ".")
        questions = _sequence_questions(self._catalog)
        if questions:
            tool["input_schema"]["properties"]["sequences"] = {
                "type": ["object", "null"],
                "additionalProperties": {"type": "string"},
            }
            texts = []
            for q in questions:
                choices = ", ".join(f"'{c['id']}' ({c['label']})"
                                    for c in q["choices"])
                texts.append(f"'{q['id']}' ({q['question']}) takes one of "
                             f"{choices}")
            tool["description"] += (
                " Optionally pass sequences, an object mapping an id to the "
                "choice the student named, and leave out the others: "
                + ". ".join(texts) + ".")
        admission = self._catalog._admission
        if admission is not None:
            ids = [p.id for p in admission.paths]
            tool["input_schema"]["properties"]["admission"] = {
                "type": ["string", "null"], "enum": ids + [None]}
            tool["input_schema"]["required"].append("admission")
            labels = ", ".join(f"'{p.id}' ({p.label})" for p in admission.paths)
            tool["description"] += (
                f" Pass admission, the answer to '{admission.question}': one "
                f"of {labels}, or null if the student hasn't said.")
        return schemas

    def starting_points(self) -> list[dict]:
        return self._catalog.starting_points

    def run(self, name, input) -> ToolResult:
        try:
            if not isinstance(name, str) or name not in TOOL_NAMES:
                return _err("unknown_tool", f"unknown tool: {name!r}")
            content = getattr(self, "_" + name)(input)
            json.dumps(content, allow_nan=False)
            return ToolResult(True, content)
        except _ToolError as e:
            return _err(e.code, e.message)
        except InputError as e:
            return _err("invalid_input", str(e) or "invalid input")
        except KnowledgeError:
            return _err("knowledge_base_unavailable",
                        "The knowledge base is unavailable.")
        except Exception:
            return _err("internal_error", _INTERNAL)

    # ------------------------------------------------------------------
    @staticmethod
    def _check_keys(input, props, required):
        if not isinstance(input, dict):
            raise _ToolError("invalid_input", "input must be an object")
        extra = sorted(str(k) for k in input if k not in props)
        if extra:
            raise _ToolError("invalid_input",
                             f"unknown field(s): {', '.join(extra)}")
        for r in required:
            if r not in input:
                raise _ToolError("invalid_input",
                                 f"missing required field: {r}")

    def _resolve(self, value: str) -> str | None:
        norm = " ".join(value.split()).upper()
        if norm in self._courses:
            return norm
        return self._by_compact.get(_compact(value))

    def _course_id(self, input) -> str:
        self._check_keys(input, ("course_id",), ("course_id",))
        raw = input["course_id"]
        if not isinstance(raw, str):
            raise _ToolError("invalid_input", "course_id must be a string")
        if not 1 <= len(raw.strip()) <= _MAX_ID:
            raise _ToolError("invalid_input",
                             f"course_id must be 1 to {_MAX_ID} characters")
        cid = self._resolve(raw)
        if cid is None:
            raise _ToolError("unknown_course", f"unknown course: {raw!r}")
        return cid

    def _get_course(self, input) -> dict:
        cid = self._course_id(input)
        c = self._courses[cid]
        offered = set(c["offered"])
        d = self._desc.get(cid)
        result = {
            "id": cid,
            "title": c["title"],
            "credits": c["credits"],
            "prereqs": [list(g) for g in c["prereqs"]],
            "recommended": [list(g) for g in c.get("recommended", [])],
            "offered": [t for t in _OFFERED_ORDER if t in offered],
            "offered_verified": c.get("offered_verified", False) is True,
            "gen_ed": list(c.get("gen_ed", [])),
            "unlocks": list(self._unlocks[cid]),
            "description": d["description"] if d else None,
            "source": d["source"] if d else None,
        }
        if cid in self._catalog._overlaps:
            others = sorted(self._catalog._overlaps[cid])
            result["overlaps"] = others
            result["credit_note"] = (
                "UW doesn't give full credit for both this course and "
                f"{_either(others)}.")
        majors = c.get("majors_only")
        if majors:
            result["majors_only"] = list(majors)
            result["majors_note"] = (
                "Only students admitted to "
                + _either([self._short_names.get(m, m.upper())
                           for m in majors])
                + " can take this course.")
        self._add_honors_note(result, cid, c["prereqs"])
        return result

    def _add_honors_note(self, result: dict, cid: str, prereqs=()) -> None:
        sentences = []
        regular = self._courses[cid].get("counts_as")
        if regular is not None:
            sentences.append(f"{cid} counts as {regular} wherever {regular} "
                             "is needed as a prerequisite.")
        pairs = [(honors, p) for group in prereqs for p in group
                 for honors in sorted(self._catalog._stand_ins.get(p, ()))
                 if honors not in group]
        sentences += [f"{honors} also meets the {p} prerequisite."
                      for honors, p in dict.fromkeys(pairs)]
        if sentences:
            result["honors_note"] = " ".join(sentences)

    def _get_unlocks(self, input) -> dict:
        cid = self._course_id(input)
        unlocks = self._unlocks[cid]
        recommended_for = sorted(
            k for k, c in self._courses.items()
            if k not in unlocks
            and any(cid in g for g in c.get("recommended", [])))

        def titled(ids):
            return [{"id": u, "title": self._courses[u]["title"]} for u in ids]

        others = [u for u in unlocks if u not in self._used]
        result = {"id": cid,
                  "unlocks": titled([u for u in unlocks if u in self._used]),
                  "other_unlocks": others,
                  "recommended_for": titled(recommended_for)}
        if others:
            courses = ("course that isn't" if len(others) == 1
                       else "courses that aren't")
            result["note"] = (
                f"Say in one sentence that it also unlocks {len(others)} other "
                f"{courses} part of the {self.major.short} degree, naming at "
                "most three.")
        self._add_honors_note(result, cid)
        return result

    def _make_plan(self, input) -> dict:
        # The search for a fitting credit limit plans the same courses often.
        with _shared_preparation():
            return self._planned(input)

    def _planned(self, input) -> dict:
        props = ("start", "graduate_by", "completed", "max_credits",
                 "include_summer", "area_credits", "other_credits",
                 "starting_points", "sequences", "total_credits_earned")
        rules = self._catalog._admission
        if rules is not None:
            props += ("admission",)
        self._check_keys(input, props, ("start", "graduate_by"))
        if "total_credits_earned" not in input:
            raise _ToolError(
                "invalid_input",
                "missing required field: total_credits_earned (pass the "
                "student's total, or null if they never gave one)")
        total = input["total_credits_earned"]
        if total is not None and not _is_credits(total):
            raise _ToolError(
                "invalid_input",
                "total_credits_earned must be an integer from 0 to 400 or null")
        for k in ("start", "graduate_by"):
            if not isinstance(input[k], str):
                raise _ToolError("invalid_input", f"{k} must be a string")
        completed = input.get("completed", [])
        if (not isinstance(completed, list)
                or not all(isinstance(x, str) for x in completed)):
            raise _ToolError("invalid_input",
                             "completed must be an array of strings")
        max_credits = input.get("max_credits", 15)
        if not _is_int(max_credits):
            raise _ToolError("invalid_input", "max_credits must be an integer")
        include_summer = input.get("include_summer", False)
        if not isinstance(include_summer, bool):
            raise _ToolError("invalid_input",
                             "include_summer must be a boolean")
        areas = self._catalog.gen_ed_names
        reported = _check_area_credits(input.get("area_credits"), areas)
        other = input.get("other_credits")
        if other is not None and not _is_credits(other):
            raise _ToolError(
                "invalid_input",
                "other_credits must be an integer from 0 to 400 or null")
        if other is not None and total is not None:
            raise _ToolError(
                "invalid_input",
                "pass total_credits_earned or other_credits, not both")

        sp = input.get("starting_points")
        if sp is not None and (not isinstance(sp, dict)
                               or not all(isinstance(k, str)
                                          and isinstance(v, str)
                                          for k, v in sp.items())):
            raise _ToolError(
                "invalid_input",
                "starting_points must be an object of strings or null")

        sequences = input.get("sequences")
        if sequences is not None and (
                not isinstance(sequences, dict)
                or not all(isinstance(k, str) and isinstance(v, str)
                           for k, v in sequences.items())):
            raise _ToolError(
                "invalid_input",
                "sequences must be an object of strings or null")

        admission = input.get("admission")
        if rules is not None:
            if "admission" not in input:
                raise _ToolError(
                    "invalid_input",
                    "missing required field: admission (pass a path id, or "
                    "null if the student hasn't said)")
            if admission is None:
                labels = "; ".join(p.label for p in rules.paths)
                return {"ask_student": f"{rules.question} {labels}"}
            if admission not in [p.id for p in rules.paths]:
                raise _ToolError("invalid_input",
                                 f"unknown admission: {admission!r}")

        def lenient(x: str) -> str:
            cid = self._resolve(x) if len(x.strip()) <= _MAX_ID else None
            return cid if cid is not None else x

        resolved = [lenient(x) for x in completed]
        if sp is not None:
            sp = {k: lenient(v) for k, v in sp.items()}

        # The planner's own id normalization: count what it will count.
        done = {" ".join(x.split()).upper() for x in resolved}
        # Overlapping courses give credit only once.
        counted = self._catalog._count_once(
            [cid for cid in done if cid in self._courses])[0]
        known = [self._courses[cid] for cid in counted]
        listed = sum(c["credits"] for c in known)

        def build(credits, limit: int = max_credits,
                  summer: bool = include_summer):
            return make_plan(self._catalog, input["start"],
                             input["graduate_by"], completed=resolved,
                             max_credits=limit, include_summer=summer,
                             completed_credits=copy.deepcopy(credits),
                             starting_points=sp, admission=admission,
                             sequences=sequences)

        # Decide which of the reported credits are on top of the courses.
        if total is not None and total < listed:
            return {"ask_student": (
                f"You said you have {total} credits in total, but the courses "
                f"you listed already add up to {listed}. Which is right?")}
        room = other if total is None else total - listed
        ge = self._catalog._gen_ed
        in_area = dict.fromkeys(areas, 0)
        for c in known:
            for a in _categories_of(ge, c.get("gen_ed", [])) if ge else ():
                in_area[a] += c["credits"]
        extra, undecided, not_added = _split_area_credits(
            reported, areas, in_area,
            add_unexplained=room is not None
            or any(cid not in self._courses for cid in done))
        sure = sum(extra.values())
        if room is not None and sure > room:
            if total is None:
                return {"ask_student": (
                    f"You said you have {other} credits on top of your "
                    f"courses, but the areas you named add up to {sure}. "
                    "Which is right?")}
            return {"ask_student": (
                f"You said you have {total} credits in total, but the courses "
                "you listed and your other credits add up to "
                f"{listed + sure}. Which is right?")}
        planner_cc = _planner_credits(extra, room)
        maybe = sum(undecided.values())
        if maybe and (room is None or sure + maybe <= room):
            all_added = {a: extra[a] + undecided[a] for a in areas}
            if not _same_outcome(build, planner_cc,
                                 _planner_credits(all_added, room)):
                asked = {a: reported[a, "unclear"]
                         for a in areas if undecided[a]}
                return {"ask_student": (
                    f"Are your {self._area_list(asked)} credits from the "
                    "courses you listed, or extra credits on top of them?")}

        built = []  # the plans that the student is shown
        try:
            built.append(build(planner_cc))
            result = {"feasible": True, "plan": built[0].to_dict()}
        except InfeasiblePlanError as e:
            result = {
                "feasible": False,
                "message": str(e),
                "unscheduled": list(e.unscheduled),
                "unscheduled_slots": list(e.unscheduled_slots),
            }
        if self._catalog.starting_points:
            result["starting_points"] = resolve_starting_points(
                self._catalog, sp, resolved)
        if _sequence_questions(self._catalog):
            result["sequences"] = _resolve_sequences(
                self._catalog, sequences, resolved, *built)
        build_with = functools.partial(build, planner_cc)
        facts = self._plan_facts(build_with, max_credits, include_summer,
                                 result.get("plan"))
        earned = self._earned_credits(listed, planner_cc, result.get("plan"))
        facts["earned_credits"] = earned
        result["facts"] = facts
        result["notes"] = self._notes(
            bool(known), earned, {a: n for a, n in not_added.items() if n})
        if not result["feasible"]:
            result["options"] = self._options(
                build_with, max_credits, include_summer,
                facts["lowest_credit_limit"], built)
        # The student sees the plan, or else the plans among the options.
        shown = ([result["plan"]] if result["feasible"] else
                 [o["plan"] for o in result["options"] if o["plan"]])
        result["notes"] += self._plan_notes(shown)
        used = [_resolve_sequences(self._catalog, sequences, resolved, p)
                for p in built]
        result["notes"] += self._choice_notes(result, shown, used, done)
        if self.major.foreign_language is not None and shown:
            result["notes"].append(
                "Say that the degree also needs a foreign language (up to "
                f"{self.major.foreign_language} credits, or none with enough "
                "high school classes), and that the plan doesn't include it.")
        if self.major.draft and shown:
            result["notes"].append(
                f"Say that {self.major.short} plans are a draft that no "
                f"{self.major.short} adviser has checked yet, so the student "
                "should confirm the plan with an adviser.")
        return result

    def _choice_notes(self, result: dict, shown: list, used: list,
                      done: set) -> list:
        """Instructions about starting courses and sequences.

        used has, for each plan in shown, the option of each sequence.
        """
        notes = []
        planned = {c for plan in shown for q in plan["quarters"]
                   for c in q["courses"]}
        planned.update(result.get("unscheduled", ()))
        for point, resolved in zip(self._catalog.starting_points,
                                   result.get("starting_points", ())):
            options = {o["course"] for o in point["options"]}
            if (shown and resolved["start"] is not None
                    and options.isdisjoint(planned | done)):
                notes.append(
                    "Don't say that a starting course was assumed for "
                    f"\"{point['question']}\": this plan needs none of them.")
        for i, question in enumerate(_sequence_questions(self._catalog)):
            # Plans with different credit limits can use different options.
            for resolved in {u[i]["option"]: u[i] for u in used}.values():
                if not resolved["assumed"]:
                    continue
                others = _either([c["label"] for c in question["choices"]
                                  if c["id"] != resolved["choice"]])
                note = (
                    f"Say that the plan assumes \"{resolved['label']}\" "
                    f"for the {question['id']} sequence, and that the student "
                    f"can choose instead: {others}.")
                if note not in notes:
                    notes.append(note)
        return notes

    def _area_list(self, credits: dict) -> str:
        """{area: credits} as '10 Natural Sciences and 5 Social Sciences'."""
        names = self._catalog.gen_ed_names
        parts = [f"{n} {names[a]}" for a, n in credits.items()]
        if len(parts) == 1:
            return parts[0]
        return f"{', '.join(parts[:-1])} and {parts[-1]}"

    @staticmethod
    def _plan_notes(plans: list) -> list[str]:
        """Instructions to Claude about overlaps, admission and suggestions."""
        notes = []
        for plan in plans:
            planned = {c for q in plan["quarters"] for c in q["courses"]}
            for o in plan.get("overlaps", ()):
                advice = (
                    f"to check with an adviser whether they need {o['course']}"
                    if o["course"] in planned else
                    "that the plan counts only one")
                notes.append(
                    f"Say that {o['course']} and {o['with']} overlap, that UW "
                    f"doesn't give full credit for both, and {advice}.")
            opens = (plan.get("admission") or {}).get("opens")
            if opens:
                notes.append(
                    "Say that the plan assumes the student is admitted to the "
                    f"major for {opens}, which is the earliest possible and "
                    "not guaranteed.")
            if plan.get("suggested"):
                notes.append(
                    f"Say that {', '.join(plan['suggested'])} are suggestions, "
                    "and that other courses count too.")
        return list(dict.fromkeys(notes))

    def _notes(self, has_courses: bool, earned: dict,
               not_added: dict) -> list[str]:
        """Instructions to Claude about the credits in this result."""
        notes = []
        if has_courses or earned["total"]:
            notes.append(
                "Say that the plan's total counts only what is left to take, "
                "and never suggest that the student ends up short of "
                f"{self._degree_credits or 180} credits because of it.")
        if earned["other"] > 0:
            notes.append(f"Say that the plan counts {earned['total']} earned "
                         "credits.")
        if (earned["not_used_yet"] or 0) > 0:
            notes.append(
                f"Say that {earned['not_used_yet']} of the student's credits "
                "aren't used yet, because you don't know which requirements "
                "they cover, and ask whether any were in a gen-ed area, so "
                "that the plan can be shortened.")
        if not_added:
            notes.append(
                "Say in one short sentence that the "
                f"{self._area_list(not_added)} credits were treated as part of "
                "the listed courses, so that the student can correct it.")
        return notes

    @staticmethod
    def _options(build, max_credits, include_summer, lowest,
                 built: list) -> list[dict]:
        """Ways to fit a plan that doesn't, without summer first.

        built gets the plans among them.
        """
        candidates = []
        if lowest["without_summer"] is not None:
            candidates.append((lowest["without_summer"], False))
        if lowest["with_summer"] is not None:
            candidates.append((max(max_credits, lowest["with_summer"]), True))

        options = []
        for limit, summer in candidates:
            if (limit, summer) == (max_credits, include_summer):
                continue
            plan = facts = None
            if limit <= max(_MAX_UNASKED_LIMIT, max_credits):
                try:
                    found = build(limit, summer)
                except (InfeasiblePlanError, InputError):
                    continue
                built.append(found)
                plan = found.to_dict()
                facts = _quarter_facts(plan)
            options.append({"credit_limit": limit, "include_summer": summer,
                            "plan": plan, "facts": facts})
        return options

    def _earned_credits(self, listed, planner_cc, plan) -> dict:
        cc = planner_cc or {}
        areas = sum(v for k, v in cc.items() if k != "TOTAL")
        other = cc.get("TOTAL", areas)
        total = listed + other
        not_used = None
        if plan is not None:
            not_used = 0
            if not any("ELECTIVE" in q["slots"] for q in plan["quarters"]):
                planned = {c for q in plan["quarters"] for c in q["courses"]}
                lost = sum(self._courses[o["course"]]["credits"]
                           for o in plan.get("overlaps", ())
                           if o["course"] in planned)
                surplus = (total + plan["total_credits"] - lost
                           - self._degree_credits)
                not_used = max(0, min(other - areas, surplus))
        return {"total": total, "from_listed_courses": listed,
                "other": other, "not_used_yet": not_used}

    @staticmethod
    def _plan_facts(build, max_credits, include_summer, plan) -> dict:
        def lowest(summer: bool) -> int | None:
            # Scan upwards: the greedy planner need not be monotonic.
            for limit in range(1, 21):
                try:
                    build(limit, summer)
                    return limit
                except InfeasiblePlanError:
                    continue
                except InputError:
                    break
            return None

        return {
            "credit_limit": max_credits,
            "include_summer": include_summer,
            "lowest_credit_limit": {"without_summer": lowest(False),
                                    "with_summer": lowest(True)},
            **_quarter_facts(plan),
        }

    # ------------------------------------------------------------------
    def _search_knowledge(self, input) -> dict:
        self._check_keys(input, ("query",), ("query",))
        q = input["query"]
        if not isinstance(q, str):
            raise _ToolError("invalid_input", "query must be a string")
        q = q.strip()
        if not 1 <= len(q) <= _MAX_QUERY:
            raise _ToolError("invalid_input",
                             f"query must be 1 to {_MAX_QUERY} characters")
        results = self._get_retriever().retrieve(q)
        return {"results": [
            {"id": r.chunk.id, "title": r.chunk.title,
             "source": r.chunk.source, "text": r.chunk.text}
            for r in results
        ]}

    def _get_retriever(self):
        with self._lock:
            if self._retriever is not None:
                return self._retriever
            env = os.environ.get("ADVISOR_KB_DB")
            path = (Path(env) if env
                    else _PROJECT_ROOT / "data" / "knowledge" / "chroma")
            if not path.is_dir():
                raise _ToolError("knowledge_base_unavailable",
                                 f"knowledge base not found: {path}")
            store = ChunkStore(path)
            if store.count() == 0:
                raise _ToolError("knowledge_base_unavailable",
                                 f"knowledge base is empty: {path}")
            major = self.major.id
            if not any(major in c.degrees for c in store.all_chunks(major)):
                raise _ToolError("knowledge_base_unavailable",
                                 f"knowledge base has nothing for {major}: "
                                 f"{path}")
            self._retriever = HybridRetriever(store, degree=major)
            return self._retriever
