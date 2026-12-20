# AI University Advisor

An AI advisor for University of Washington students. The AI handles routine questions, such as course plans and prerequisites, and escalates anything that needs authentication or advisor access to a human advisor. It currently supports the Computer Science B.S.

## What it does

- Builds a quarter-by-quarter course plan from a start quarter and a graduation date.
- Respects prerequisites, when courses are offered, and per-quarter credit limits.
- Counts courses you have already taken and credits earned elsewhere.
- Adds general-education slots (for example "take one A&H") to reach 180 credits.
- Looks up a course's prerequisites and what it unlocks.

## Quick start

```
python3 -m pip install -e ".[dev]"
python3 -m uvicorn advisor.api:app --app-dir src --reload
```

Then open http://127.0.0.1:8000/docs and try the planner:

```
curl -X POST http://127.0.0.1:8000/plan \
  -H "Content-Type: application/json" \
  -d '{"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}'
```

Run the tests with `python3 -m pytest tests/`.

## Status

The planning engine, UW CS data and web API are done. The React website and AI chat are next.

This is not an official UW tool. Confirm your plan with an advisor.
