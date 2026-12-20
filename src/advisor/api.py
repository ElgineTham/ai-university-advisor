"""FastAPI backend exposing the planner engine over HTTP."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from advisor.planner import (
    CatalogError,
    InfeasiblePlanError,
    InputError,
    make_plan,
    parse_catalog,
)

__all__ = ["create_app", "app"]

_OFFERED_ORDER = ("AU", "WI", "SP", "SU")
_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
_ALLOWED_FIELDS = {"start", "graduate_by", "completed", "max_credits",
                   "include_summer", "completed_credits"}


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
    return {"start": data["start"], "graduate_by": data["graduate_by"],
            "completed": completed, "max_credits": max_credits,
            "include_summer": include_summer, "completed_credits": cc}


def create_app(catalog_path: str | os.PathLike) -> FastAPI:
    with open(catalog_path, "r", encoding="utf-8") as f:
        text = f.read()
    try:
        raw = json.loads(text)
    except ValueError as e:
        raise CatalogError(f"invalid JSON: {e}") from e
    catalog = parse_catalog(raw)
    raw_courses = raw["courses"]

    summaries = [
        {"id": cid, "title": c["title"], "credits": c["credits"]}
        for cid, c in sorted(raw_courses.items())
    ]
    health = {"status": "ok", "degree_name": catalog.degree_name,
              "course_count": len(raw_courses)}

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
        except ValueError as e:
            return _error(422, "invalid_input", str(e))
        try:
            plan = make_plan(catalog, kwargs.pop("start"),
                             kwargs.pop("graduate_by"), **kwargs)
        except InputError as e:
            return _error(422, "invalid_input", str(e))
        except InfeasiblePlanError as e:
            return _json(200, {
                "feasible": False,
                "message": str(e),
                "unscheduled": list(e.unscheduled),
                "unscheduled_slots": list(e.unscheduled_slots),
            })
        return _json(200, {"feasible": True, "plan": plan.to_dict()})

    return app


def _default_catalog_path() -> Path:
    env = os.environ.get("ADVISOR_CATALOG")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data" / "uw_cs_bs.json"


app = create_app(_default_catalog_path())
