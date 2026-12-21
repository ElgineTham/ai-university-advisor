# AI University Advisor

An AI advisor for University of Washington students. The AI handles routine questions, such as course plans and prerequisites, and escalates anything that needs authentication or advisor access to a human advisor. It currently supports the Computer Science B.S.

## What it does

- Builds a quarter-by-quarter course plan from a start quarter and a graduation date.
- Respects prerequisites, when courses are offered, and per-quarter credit limits.
- Counts courses you have already taken and credits earned elsewhere.
- Adds general-education slots (for example "take one A&H") to reach 180 credits.
- Looks up a course's prerequisites and what it unlocks.
- Answers questions about UW CS admissions, degree requirements and policies from official UW pages (`/ask`), citing its sources and refusing when it doesn't know.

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

### AI answers

Create a `.env` file in the project root with `ANTHROPIC_API_KEY=your-key` (never commit it; it is gitignored). Build the knowledge base once, then ask a question:

```
python3 -m advisor.knowledge.ingest
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How do I apply to the Allen School as a transfer student?"}'
```

The default model is `claude-sonnet-5-5`; set `ADVISOR_LLM_MODEL` to change it.

Check answer quality with `python3 -m advisor.knowledge.evaluate` (add `--retrieval-only` to skip Claude; no key needed).

### Website

```
npm --prefix frontend install
npm --prefix frontend run dev
```

Run the tests with `python3 -m pytest tests/`.

## Status

The planner, UW CS data, web API, website, knowledge base and question answering (`/ask`) are done. Next: tools so the AI can look up courses and build plans, then the chat page.

This is not an official UW tool. Confirm your plan with an advisor.
