"""Read a catalog from its files: a degree file plus per-department courses."""

from __future__ import annotations

import json
import os
from pathlib import Path

from advisor.planner import CatalogError

__all__ = ["read_catalog"]


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except UnicodeError as e:
        raise CatalogError(f"invalid UTF-8 in {path}: {e}") from e
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as e:
        raise CatalogError(f"invalid JSON in {path}: {e}") from e


def _course_file_name(course_id: str) -> str:
    department = course_id.rsplit(" ", 1)[0]
    return department.lower().replace(" ", "_") + ".json"


def _read_courses(folder: Path) -> dict:
    try:
        files = sorted(p for p in folder.iterdir() if p.name.endswith(".json"))
    except OSError as e:
        raise CatalogError(f"cannot read courses folder {folder}: {e}") from e
    if not files:
        raise CatalogError(f"no course files in courses folder {folder}")

    courses: dict = {}
    found_in: dict = {}
    for file in files:
        try:
            content = _read_json(file)
        except OSError as e:
            raise CatalogError(f"cannot read course file {file}: {e}") from e
        if not isinstance(content, dict):
            raise CatalogError(f"course file {file} must be a JSON object")
        for cid, course in content.items():
            if cid in found_in:
                raise CatalogError(
                    f"course {cid!r} is in two files: {found_in[cid]} and {file}")
            if file.name != _course_file_name(cid):
                raise CatalogError(
                    f"course {cid!r} is in the wrong department's file: {file}")
            courses[cid] = course
            found_in[cid] = file
    return dict(sorted(courses.items()))


def read_catalog(path: str | os.PathLike) -> dict:
    """The whole catalog as one dict, as `parse_catalog` takes it.

    A degree file (`degree` without `courses`) gets `courses` from the
    `courses` folder next to its own folder. Any other content is returned
    unchanged.
    """
    data = _read_json(path)
    if not isinstance(data, dict) or "courses" in data or "degree" not in data:
        return data
    degree_file = Path(os.path.abspath(os.fsdecode(path)))
    courses = _read_courses(degree_file.parent.parent / "courses")
    catalog: dict = {}
    for key, value in data.items():
        catalog[key] = value
        if key == "degree":
            catalog["courses"] = courses
    return catalog
