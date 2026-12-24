"""Shared helpers and fixtures data for tests/starting_course (spec: specs/starting-course.md)."""
import copy
import json
from pathlib import Path

from real_catalog import REAL_PATH, real_data  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS = ROOT / "data" / "knowledge" / "course_descriptions.json"
# Plans recorded from the planner as it was BEFORE this spec was implemented (AC-6).
PRECHANGE = json.loads((Path(__file__).parent / "prechange_plans.json").read_text(encoding="utf-8"))

REAL_RECOMMENDED = {
    "CSE 122": [["CSE 121"]],
    "CSE 123": [["CSE 122"]],
    "CSE 447": [["MATH 208"], ["CSE 446"]],
    "CSE 453": [["CSE 451", "CSE 452"]],
    "CSE 478": [["CSE 312"], ["MATH 208"]],
}

REAL_STARTING_POINTS = [{
    "id": "programming",
    "question": "Where are you starting in programming?",
    "default": "CSE 121",
    "options": [
        {"course": "CSE 121", "label": "New to programming", "done_by": ["CSE 142"]},
        {"course": "CSE 122", "label": "Some experience", "done_by": []},
        {"course": "CSE 123", "label": "A lot of experience", "done_by": ["CSE 143"]},
    ],
}]

START_POINT = {
    "id": "prog",
    "question": "Where do you start?",
    "default": "P 101",
    "options": [
        {"course": "P 101", "label": "Beginner label", "done_by": ["P 110"]},
        {"course": "P 102", "label": "Middle label", "done_by": []},
        {"course": "P 103", "label": "Expert label", "done_by": ["P 113"]},
    ],
}


def course(prereqs=(), recommended=None, **extra):
    c = {"title": "T", "credits": 4, "prereqs": [list(g) for g in prereqs],
         "offered": ["AU", "WI", "SP", "SU"], "offered_verified": True}
    if recommended is not None:
        c["recommended"] = [list(g) for g in recommended]
    c.update(extra)
    return c


def start_data():
    """The START fixture from the spec (fresh copy)."""
    courses = {
        "P 101": course(),
        "P 102": course(recommended=[["P 101"]]),
        "P 103": course(recommended=[["P 102"]]),
        "P 110": course(),
        "P 113": course(),
        "X 200": course(prereqs=[["P 103", "P 113"]]),
    }
    for cid, c in courses.items():
        c["title"] = f"Title {cid}"
    return {"courses": courses,
            "degree": {"name": "Start Degree",
                       "requirements": [{"type": "n_of", "n": 1, "courses": ["P 103", "P 113"]},
                                        {"type": "all_of", "courses": ["X 200"]}],
                       "starting_points": [copy.deepcopy(START_POINT)]}}


LANG_POINT = {
    "id": "lang",
    "question": "Where do you start in language?",
    "default": "Q 101",
    "options": [{"course": "Q 101", "label": "None", "done_by": []},
                {"course": "Q 102", "label": "Lots", "done_by": []}],
}


def two_point_data():
    d = start_data()
    d["courses"]["Q 101"] = course()
    d["courses"]["Q 102"] = course(recommended=[["Q 101"]])
    d["degree"]["starting_points"].append(copy.deepcopy(LANG_POINT))
    return d


def plain_data():
    """START without any recommended / starting_points."""
    d = start_data()
    del d["degree"]["starting_points"]
    for c in d["courses"].values():
        c.pop("recommended", None)
    return d


def write(tmp_path, data, name="cat.json"):
    p = Path(tmp_path) / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def without_facts(content):
    """A successful make_plan result minus `facts`, `notes` and `options`, which /plan does not
    have (specs/plan-facts.md, specs/credit-logic-in-code.md)."""
    assert "facts" in content and "notes" in content, content
    assert ("options" in content) is (content["feasible"] is False), content
    return {k: v for k, v in content.items() if k not in ("facts", "notes", "options")}


def quarters(plan):
    """[(term, [courses])] from a Plan or a to_dict() dict."""
    d = plan if isinstance(plan, dict) else plan.to_dict()
    return [(q["term"], q["courses"]) for q in d["quarters"]]


def flat(plan):
    return [c for _, cs in quarters(plan) for c in cs]


def state(pid, start, assumed):
    return {"id": pid, "start": start, "assumed": assumed}


BAD_STARTING_POINTS = [
    [],
    "P 101",
    {"x": "P 101"},
    {"prog": "X 200"},
    {"prog": 5},
    {"prog": None},
]
