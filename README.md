# AI University Advisor

## Goal

An AI advisor for University of Washington students, in two tiers:

1. **Tier 1:** the AI answers routine questions, such as course plans and prerequisites.
2. **Tier 2:** anything that needs authentication or advisor access is escalated to a human advisor.

## Planned product

A website with a ChatGPT-style chat as the home page, plus a tab that builds a quarter-by-quarter course plan from a degree and a graduate-by date.

Stack: Python planning engine, FastAPI backend, React frontend.

## Status

v1 scope is the Computer Science B.S.

- **Catalog data** (`data/uw_cs_bs.json`): 103 courses (credits, prerequisites, quarters offered from the UW Time Schedule), the CS B.S. major requirements (Allen School requirements, Fall 2023 PDF), and the UW College of Arts & Sciences graduation requirements (C 5, RSN 5, W 10, A&H 20, SSc 20, NSc 20, DIV 5, 180 credits total). Checked course by course against UW sources; see `data/uw_cs_bs.verification.md`.
- **Planning engine** (`src/advisor/planner.py`): `load_catalog()` and `make_plan()`. Given a start quarter, a graduate-by quarter, completed courses, credits earned elsewhere and a max credits per quarter, it builds a plan that respects prerequisites, offered quarters and credit limits. It adds generic gen-ed/elective slots (for example "take one A&H") to reach 180 credits, and raises an error if the plan can't fit.

```python
from advisor.planner import load_catalog, make_plan

catalog = load_catalog("data/uw_cs_bs.json")
plan = make_plan(
    catalog,
    start="AU2026",
    graduate_by="SP2030",
    completed=["CSE 121"],
    max_credits=15,
    completed_credits={"TOTAL": 10},  # credits earned elsewhere
)
for q in plan.quarters:
    print(q.term, q.courses, q.slots, q.credits)
print(plan.total_credits)
plan.to_dict()  # JSON-friendly dict
```

- **Web API** (`src/advisor/api.py`): FastAPI backend exposing the planner: `GET /health`, `GET /courses`, `GET /courses/{id}` (prereqs, offered quarters, gen-ed tags, what it unlocks), `POST /plan` (returns `{"feasible": true, "plan": ...}` or `{"feasible": false, ...}` listing what didn't fit). No database or login; the catalog is loaded from the JSON at startup (override with `ADVISOR_CATALOG`). CORS allows the React dev server on `localhost:5173`.

Quarter codes are `AU`, `WI`, `SP` or `SU` plus the year (for example `WI2027`). Summer quarters need `include_summer=True`.

## Running the API

```
python3 -m pip install fastapi uvicorn   # or: pip install -e ".[dev]"
uvicorn advisor.api:app --app-dir src --reload
```

Then open http://127.0.0.1:8000/docs. Example:

```
curl -X POST http://127.0.0.1:8000/plan \
  -H "Content-Type: application/json" \
  -d '{"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}'
```

Bad input returns 422 `{"error": "invalid_input", "message": ...}`; an unknown course returns 404.

## Running tests

```
python3 -m pip install -e ".[dev]"
python3 -m pytest tests/
```

Requires `pytest` and `httpx` (the `dev` extra). `pyproject.toml` sets `pythonpath = ["src"]`.

## Project layout

- `specs/`: specs for each component
- `src/advisor/`: planning engine and API
- `data/`: catalog data and verification report
- `tests/planner/`, `tests/uw_cs_data/`, `tests/api/`: tests

## Known limitations

- The extra 15 "any Areas of Inquiry" credits are not modeled.
- Gen-ed slots tend to land at the end of the plan.
- Plans fill quarters early rather than spreading out to the graduation date.
- Variable-credit courses are counted at their minimum credits.
- Some courses use default offered quarters.
- The requirements PDF is from Fall 2023.
- Non-CSE technical electives, honors math and AP routes are not included.

## Next steps

React frontend, LLM chat.

## Disclaimer

This is not an official UW tool. Confirm your plan with an academic advisor.
