"""Toolbox: four JSON-in / JSON-out tools over the planner and knowledge base."""

from __future__ import annotations

import copy
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from advisor.knowledge import KnowledgeError
from advisor.knowledge.retriever import HybridRetriever
from advisor.knowledge.store import ChunkStore
from advisor.planner import (
    CatalogError,
    InfeasiblePlanError,
    InputError,
    make_plan,
    parse_catalog,
    resolve_starting_points,
)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_OFFERED_ORDER = ("AU", "WI", "SP", "SU")
_MAX_ID = 20
_MAX_QUERY = 1000
_INTERNAL = "Unexpected error in tool."

TOOL_NAMES: tuple[str, ...] = (
    "get_course", "get_unlocks", "make_plan", "search_knowledge")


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
            "with its source URL. Use it when the student asks about a "
            "specific course."),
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
            "whether summer quarters may be used, and credits already earned "
            "per gen-ed category. Don't include credits from courses already "
            "listed in completed: the planner counts those automatically. "
            "Returns the plan, or feasible=false with the "
            "courses that could not be scheduled. The result also has facts: "
            "the lowest credit limit that works with and without summer, the "
            "last quarter with named courses, the last quarter of the plan, "
            "the heaviest quarter's credits and the summers used."),
        "input_schema": {
            "type": "object",
            "properties": {
                "start": {"type": "string"},
                "graduate_by": {"type": "string"},
                "completed": {"type": "array", "items": {"type": "string"}},
                "max_credits": {"type": "integer"},
                "include_summer": {"type": "boolean"},
                "completed_credits": {
                    "type": ["object", "null"],
                    "additionalProperties": {"type": "integer"},
                    "description": (
                        "Credits per gen-ed category (C, RSN, W, A&H, SSc, "
                        "NSc, AoI, DIV), when the student said which "
                        "categories their credits are in. If the student gave "
                        "a number of credits on top of the courses in "
                        "completed instead of an overall total, pass null in "
                        "total_credits_earned and that number as TOTAL here; "
                        "TOTAL includes any category credits. No other keys "
                        "are allowed."),
                },
                "total_credits_earned": {
                    "type": ["integer", "null"],
                    "description": (
                        "Every credit the student says they have earned so "
                        "far, including the courses in completed. Copy the "
                        "number they gave, now or earlier in the "
                        "conversation; don't add or subtract anything. null "
                        "if they never gave a total."),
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
            catalog_path = _PROJECT_ROOT / "data" / "uw_cs_bs.json"
        if descriptions_path is None:
            descriptions_path = (_PROJECT_ROOT / "data" / "knowledge"
                                 / "course_descriptions.json")
        raw = _load_json(catalog_path, "catalog")
        try:
            self._catalog = parse_catalog(raw)
        except CatalogError:
            raise
        except Exception as e:
            raise CatalogError(f"invalid catalog: {e}") from e
        self._courses: dict = raw["courses"]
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
        points = self._catalog.starting_points
        if points:
            tool = next(s for s in schemas if s["name"] == "make_plan")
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
        return {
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

    def _get_unlocks(self, input) -> dict:
        cid = self._course_id(input)
        unlocks = self._unlocks[cid]
        recommended_for = sorted(
            k for k, c in self._courses.items()
            if k not in unlocks
            and any(cid in g for g in c.get("recommended", [])))

        def titled(ids):
            return [{"id": u, "title": self._courses[u]["title"]} for u in ids]

        return {"id": cid, "unlocks": titled(unlocks),
                "recommended_for": titled(recommended_for)}

    def _make_plan(self, input) -> dict:
        props = ("start", "graduate_by", "completed", "max_credits",
                 "include_summer", "completed_credits", "starting_points",
                 "total_credits_earned")
        self._check_keys(input, props, ("start", "graduate_by"))
        if "total_credits_earned" not in input:
            raise _ToolError(
                "invalid_input",
                "missing required field: total_credits_earned (pass the "
                "student's total, or null if they never gave one)")
        total = input["total_credits_earned"]
        if total is not None and not (_is_int(total) and 0 <= total <= 400):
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
        cc = input.get("completed_credits")
        if cc is not None and (not isinstance(cc, dict)
                               or not all(_is_int(v) for v in cc.values())):
            raise _ToolError(
                "invalid_input",
                "completed_credits must be an object of integers or null")

        sp = input.get("starting_points")
        if sp is not None and (not isinstance(sp, dict)
                               or not all(isinstance(k, str)
                                          and isinstance(v, str)
                                          for k, v in sp.items())):
            raise _ToolError(
                "invalid_input",
                "starting_points must be an object of strings or null")

        def lenient(x: str) -> str:
            cid = self._resolve(x) if len(x.strip()) <= _MAX_ID else None
            return cid if cid is not None else x

        resolved = [lenient(x) for x in completed]
        if sp is not None:
            sp = {k: lenient(v) for k, v in sp.items()}

        # The planner's own id normalization: count what it will count.
        listed = sum(
            self._courses[cid]["credits"]
            for cid in {" ".join(x.split()).upper() for x in resolved}
            if cid in self._courses)
        planner_cc = self._planner_credits(total, listed, cc)

        def build(limit: int, summer: bool):
            return make_plan(self._catalog, input["start"],
                             input["graduate_by"], completed=resolved,
                             max_credits=limit, include_summer=summer,
                             completed_credits=copy.deepcopy(planner_cc),
                             starting_points=sp)

        try:
            plan = build(max_credits, include_summer)
            result = {"feasible": True, "plan": plan.to_dict()}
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
        result["facts"] = self._plan_facts(build, max_credits, include_summer,
                                           result.get("plan"))
        result["facts"]["earned_credits"] = self._earned_credits(
            listed, planner_cc, result.get("plan"))
        return result

    @staticmethod
    def _planner_credits(total, listed, cc):
        """completed_credits for the planner: TOTAL is what a stated total
        leaves over after the listed courses."""
        if total is None:
            return cc
        cc = dict(cc or {})
        if "TOTAL" in cc:
            raise _ToolError(
                "invalid_input",
                "pass total_credits_earned or TOTAL in completed_credits, "
                "not both")
        if total < listed:
            raise _ToolError(
                "invalid_input",
                f"total_credits_earned is {total}, but the courses in "
                f"completed already add up to {listed} credits")
        needed = listed + sum(cc.values())
        if total < needed:
            raise _ToolError(
                "invalid_input",
                f"total_credits_earned is {total}, but the courses in "
                "completed and the category credits already add up to "
                f"{needed} credits")
        cc["TOTAL"] = total - listed
        return cc

    def _earned_credits(self, listed, planner_cc, plan) -> dict:
        cc = planner_cc or {}
        areas = sum(v for k, v in cc.items() if k != "TOTAL")
        other = cc.get("TOTAL", areas)
        total = listed + other
        not_used = None
        if plan is not None:
            not_used = 0
            if not any("ELECTIVE" in q["slots"] for q in plan["quarters"]):
                surplus = total + plan["total_credits"] - self._degree_credits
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

        quarters = plan["quarters"] if plan is not None else []
        with_courses = [q["term"] for q in quarters if q["courses"]]
        used = [q["term"] for q in quarters if q["courses"] or q["slots"]]
        heaviest = None
        if plan is not None:
            heaviest = max((q["credits"] for q in quarters), default=0)
        return {
            "credit_limit": max_credits,
            "include_summer": include_summer,
            "lowest_credit_limit": {"without_summer": lowest(False),
                                    "with_summer": lowest(True)},
            "last_course_quarter": with_courses[-1] if with_courses else None,
            "last_quarter": used[-1] if used else None,
            "heaviest_quarter_credits": heaviest,
            "summer_quarters": [t for t in used if t.startswith("SU")],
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
            self._retriever = HybridRetriever(store)
            return self._retriever
