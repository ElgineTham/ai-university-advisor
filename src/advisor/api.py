"""FastAPI backend exposing the planner engine over HTTP."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from advisor.advisor_agent import AdvisorAgent
from advisor.agent import AgentAnswer, _check_history
from advisor.catalog_files import read_catalog
from advisor.knowledge.errors import (
    KnowledgeError,
    LLMError,
    LLMNotConfigured,
)
from advisor.majors import Major, load_major
from advisor.orchestrator import Orchestrator
from advisor.tools import Toolbox
from advisor.planner import (
    Catalog,
    CatalogError,
    InfeasiblePlanError,
    InputError,
    _resolve_sequences,
    _sequence_questions,
    make_plan,
    parse_catalog,
    resolve_starting_points,
)

__all__ = ["create_app", "app"]

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_PROJECT_ROOT / ".env", override=False)
_MAX_QUESTION = 1000

_OFFERED_ORDER = ("AU", "WI", "SP", "SU")
_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
_ALLOWED_FIELDS = {"start", "graduate_by", "completed", "max_credits",
                   "include_summer", "completed_credits", "starting_points",
                   "admission", "major", "sequences"}


@dataclass(frozen=True)
class _Degree:
    """One degree file of the app."""
    path: str | os.PathLike
    major: Major
    catalog: Catalog
    raw: dict
    starting_points: list


def _load_degree(path) -> _Degree:
    raw = read_catalog(path)
    catalog = parse_catalog(raw)
    starting_points = [
        {"id": p["id"], "question": p["question"], "default": p["default"],
         "options": [{"course": o["course"], "label": o["label"]}
                     for o in p["options"]]}
        for p in catalog.starting_points
    ]
    return _Degree(path, load_major(raw), catalog, raw, starting_points)


def _major_summary(degree: _Degree) -> dict:
    major, rules = degree.major, degree.catalog._admission
    categories = (degree.raw.get("gen_ed") or {}).get("categories", [])
    return {
        "id": major.id,
        "short": major.short,
        "title": major.title,
        "draft": major.draft,
        "foreign_language": major.foreign_language,
        "examples": list(major.examples),
        "advising": {"label": major.advising_label, "url": major.advising_url},
        "starting_points": degree.starting_points,
        "sequences": _sequence_questions(degree.catalog),
        "admission": None if rules is None else {
            "question": rules.question,
            "default": rules.default,
            "options": [{"id": p.id, "label": p.label} for p in rules.paths],
        },
        "areas": [{"code": c["code"], "name": c["name"]}
                  for c in categories if c["credits"] > 0],
    }


def _pick_major(data: dict, degrees: dict) -> _Degree:
    """The degree a request body asks for, or raise ValueError(message)."""
    wanted = data.get("major")
    if wanted is None:
        if len(degrees) > 1:
            raise ValueError("major is required")
        return next(iter(degrees.values()))
    if not isinstance(wanted, str) or wanted not in degrees:
        raise ValueError(f"unknown major: {wanted!r}")
    return degrees[wanted]


def _normalize(course_id: str) -> str:
    return " ".join(course_id.split()).upper()


def _json(status: int, body) -> Response:
    # ensure_ascii keeps lone surrogates from breaking UTF-8 encoding.
    return Response(json.dumps(body), status_code=status,
                    media_type="application/json")


def _error(status: int, code: str, message: str) -> Response:
    return _json(status, {"error": code, "message": message or code})


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _validate_plan_body(data) -> dict:
    """Return plan kwargs, or raise ValueError(message) on bad input."""
    if not isinstance(data, dict):
        raise ValueError("request body must be a JSON object")
    extra = sorted(set(data) - _ALLOWED_FIELDS)
    if extra:
        raise ValueError(f"unknown field(s): {', '.join(extra)}")
    for name in ("start", "graduate_by"):
        if name not in data:
            raise ValueError(f"missing required field: {name}")
        if not isinstance(data[name], str):
            raise ValueError(f"{name} must be a string")
    completed = data.get("completed", [])
    if (not isinstance(completed, list)
            or not all(isinstance(x, str) for x in completed)):
        raise ValueError("completed must be an array of strings")
    max_credits = data.get("max_credits", 15)
    if not _is_int(max_credits):
        raise ValueError("max_credits must be an integer")
    include_summer = data.get("include_summer", False)
    if not isinstance(include_summer, bool):
        raise ValueError("include_summer must be a boolean")
    cc = data.get("completed_credits")
    if cc is not None:
        if not isinstance(cc, dict) or not all(_is_int(v) for v in cc.values()):
            raise ValueError(
                "completed_credits must be an object of integers or null")
    sp = data.get("starting_points")
    if sp is not None:
        if (not isinstance(sp, dict)
                or not all(isinstance(v, str) for v in sp.values())):
            raise ValueError(
                "starting_points must be an object of strings or null")
    sequences = data.get("sequences")
    if sequences is not None:
        if (not isinstance(sequences, dict)
                or not all(isinstance(v, str) for v in sequences.values())):
            raise ValueError("sequences must be an object of strings or null")
    admission = data.get("admission")
    if admission is not None and not isinstance(admission, str):
        raise ValueError("admission must be a string or null")
    return {"start": data["start"], "graduate_by": data["graduate_by"],
            "completed": completed, "max_credits": max_credits,
            "include_summer": include_summer, "completed_credits": cc,
            "starting_points": sp, "admission": admission,
            "sequences": sequences}


def _validate_ask_body(data) -> tuple[str, list | None]:
    """Return (stripped question, history), or raise ValueError(message)."""
    if not isinstance(data, dict):
        raise ValueError("request body must be a JSON object")
    extra = sorted(set(data) - {"question", "history", "major"})
    if extra:
        raise ValueError(f"unknown field(s): {', '.join(extra)}")
    if "question" not in data:
        raise ValueError("missing required field: question")
    q = data["question"]
    if not isinstance(q, str):
        raise ValueError("question must be a string")
    q = q.strip()
    if not q:
        raise ValueError("question must not be empty")
    if len(q) > _MAX_QUESTION:
        raise ValueError(f"question must be at most {_MAX_QUESTION} characters")
    history = data.get("history")
    _check_history(history)
    return q, history


def _build_default_orchestrator(degree: _Degree,
                                other_majors: list[str]) -> Orchestrator:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LLMNotConfigured("ANTHROPIC_API_KEY is not set")
    agent = AdvisorAgent(Toolbox(catalog_path=degree.path))
    return Orchestrator([agent], major=degree.major, other_majors=other_majors)


def _failure(e: Exception) -> tuple[int, str, str]:
    """(HTTP status, error code, message) for a failed question."""
    if isinstance(e, LLMNotConfigured):
        return 503, "llm_not_configured", str(e) or "llm_not_configured"
    if isinstance(e, LLMError):
        return 502, "llm_error", str(e) or "llm_error"
    if isinstance(e, KnowledgeError):
        return 503, "knowledge_base_unavailable", str(e) or "knowledge_base_unavailable"
    return 503, "internal_error", "Unexpected error while answering."


def _answer_body(ans: AgentAnswer) -> dict:
    retrieved, seen = [], set()
    for src in ans.sources:
        if src.kind == "chunk" and src.id not in seen:
            seen.add(src.id)
            retrieved.append({"id": src.id, "title": src.title,
                              "source": src.source})
    return {
        "answer": ans.answer,
        "status": ans.status,
        "refused": ans.status == "refused",
        "refusal_reason": ans.refusal_reason,
        "citations": [
            {"n": c.n, "kind": c.kind, "id": c.id, "title": c.title,
             "source": c.source}
            for c in ans.citations
        ],
        "retrieved": retrieved,
        "tool_calls": [
            {"name": t.name, "input": t.input, "ok": t.ok}
            for t in ans.tool_calls
        ],
    }


def _line(body: dict) -> str:
    return json.dumps(body) + "\n"


async def _ndjson(start: Callable[[], Iterator[dict]]):
    """One line per event, ending with a done or an error line."""
    events = None
    try:
        # The iterator blocks, so each step runs in a worker thread.
        events = await run_in_threadpool(lambda: iter(start()))
        while True:
            event = await run_in_threadpool(next, events, None)
            if event is None:
                raise RuntimeError("the stream ended without an answer")
            if event["type"] == "done":
                yield _line({"type": "done",
                             "result": _answer_body(event["answer"])})
                return
            yield _line(event)
    except Exception as e:
        _, code, message = _failure(e)
        yield _line({"type": "error", "error": code, "message": message})
    finally:
        # Also reached when the client goes away: no further steps are run.
        close = getattr(events, "close", None)
        if close is not None:
            close()


class _LineResponse(StreamingResponse):
    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            # A failed send leaves the generator open.
            await self.body_iterator.aclose()


def create_app(
    catalog_path: str | os.PathLike | list,
    answerer: Callable[..., AgentAnswer] | dict | None = None,
    streamer: Callable[..., Iterator[dict]] | dict | None = None,
) -> FastAPI:
    paths = ([catalog_path] if isinstance(catalog_path, (str, os.PathLike))
             else list(catalog_path))
    if not paths:
        raise CatalogError("no catalog files")
    degrees: dict[str, _Degree] = {}
    for path in paths:
        degree = _load_degree(path)
        if degree.major.id in degrees:
            raise CatalogError(
                f"two catalog files have the id {degree.major.id!r}")
        degrees[degree.major.id] = degree

    # Every degree file reads the same courses, so the first one stands for all.
    first = next(iter(degrees.values()))
    catalog = first.catalog
    raw_courses = first.raw["courses"]

    summaries = [
        {"id": cid, "title": c["title"], "credits": c["credits"]}
        for cid, c in sorted(raw_courses.items())
    ]
    health = {"status": "ok", "degree_name": catalog.degree_name,
              "course_count": len(raw_courses), "majors": list(degrees)}
    majors = [_major_summary(d) for d in degrees.values()]

    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError):
        return _error(422, "invalid_input", "invalid request")

    @app.get("/health")
    def get_health():
        return _json(200, health)

    @app.get("/majors")
    def get_majors():
        return _json(200, {"majors": majors})

    @app.get("/courses")
    def get_courses():
        return _json(200, {"courses": summaries})

    @app.get("/courses/{course_id}")
    def get_course(course_id: str):
        cid = _normalize(course_id)
        c = raw_courses.get(cid)
        if c is None:
            return _error(404, "unknown_course", f"unknown course: {cid!r}")
        offered = set(c["offered"])
        return _json(200, {
            "id": cid,
            "title": c["title"],
            "credits": c["credits"],
            "prereqs": [list(g) for g in c["prereqs"]],
            "recommended": [list(g) for g in c.get("recommended", [])],
            "offered": [t for t in _OFFERED_ORDER if t in offered],
            "gen_ed": list(c.get("gen_ed", [])),
            "unlocks": catalog.unlocks(cid),
        })

    @app.post("/plan")
    async def post_plan(request: Request):
        body = await request.body()
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            return _error(422, "invalid_input", "request body is not valid JSON")
        try:
            kwargs = _validate_plan_body(data)
            degree = _pick_major(data, degrees)
        except ValueError as e:
            return _error(422, "invalid_input", str(e))
        chosen, completed = kwargs["starting_points"], kwargs["completed"]
        sequences = kwargs["sequences"]

        def respond(result: dict, plan=None) -> Response:
            if degree.starting_points:
                result["starting_points"] = resolve_starting_points(
                    degree.catalog, chosen, completed)
            if _sequence_questions(degree.catalog):
                result["sequences"] = _resolve_sequences(
                    degree.catalog, sequences, completed, plan)
            return _json(200, result)

        try:
            plan = make_plan(degree.catalog, kwargs.pop("start"),
                             kwargs.pop("graduate_by"), **kwargs)
        except InputError as e:
            return _error(422, "invalid_input", str(e))
        except InfeasiblePlanError as e:
            return respond({
                "feasible": False,
                "message": str(e),
                "unscheduled": list(e.unscheduled),
                "unscheduled_slots": list(e.unscheduled_slots),
            })
        return respond({"feasible": True, "plan": plan.to_dict()}, plan)

    orchestrators: dict[str, Orchestrator] = {}
    build_lock = threading.Lock()

    def default_orchestrator(major: str) -> Orchestrator:
        with build_lock:
            if major not in orchestrators:
                others = [d.major.short for i, d in degrees.items()
                          if i != major]
                orchestrators[major] = _build_default_orchestrator(
                    degrees[major], others)
            return orchestrators[major]

    def given(callables, major: str):
        if isinstance(callables, dict):
            return callables.get(major)
        return callables

    def call_answerer(major: str, q: str, history: list | None) -> AgentAnswer:
        answer = given(answerer, major) or default_orchestrator(major).ask
        return answer(q, history) if history else answer(q)

    def call_streamer(major: str, q: str,
                      history: list | None) -> Iterator[dict]:
        stream = given(streamer, major) or default_orchestrator(major).stream
        return stream(q, history) if history else stream(q)

    async def read_question(request: Request):
        """Return ((major, question, history), None), or (None, the 422)."""
        body = await request.body()
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            return None, _error(422, "invalid_input",
                                "request body is not valid JSON")
        try:
            question, history = _validate_ask_body(data)
            major = _pick_major(data, degrees).major.id
            return (major, question, history), None
        except ValueError as e:
            return None, _error(422, "invalid_input", str(e))

    @app.post("/ask")
    async def post_ask(request: Request):
        asked, invalid = await read_question(request)
        if invalid is not None:
            return invalid
        try:
            ans = await run_in_threadpool(call_answerer, *asked)
        except Exception as e:
            return _error(*_failure(e))
        return _json(200, _answer_body(ans))

    @app.post("/ask/stream")
    async def post_ask_stream(request: Request):
        asked, invalid = await read_question(request)
        if invalid is not None:
            return invalid
        return _LineResponse(_ndjson(lambda: call_streamer(*asked)),
                             media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache"})

    return app


def _default_catalog_path() -> Path | list[Path]:
    env = os.environ.get("ADVISOR_CATALOG")
    if env:
        return Path(env)
    return sorted((_PROJECT_ROOT / "data" / "degrees").glob("*.json"))


app = create_app(_default_catalog_path())
