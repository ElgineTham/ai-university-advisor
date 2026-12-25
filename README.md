# AI University Advisor

An AI advisor for University of Washington students. The AI handles routine questions, such as course plans and prerequisites, and escalates anything that needs authentication or advisor access to a human advisor. It supports the Computer Science B.S. and, as drafts that no adviser of those departments has checked, the Human Centered Design & Engineering (HCDE) B.S., the Economics B.A. and the Physics B.S. (Comprehensive).

## What it does

- Builds a quarter-by-quarter course plan from a start quarter and a graduation date.
- Respects prerequisites, when courses are offered, and per-quarter credit limits.
- Counts courses you have already taken and credits earned elsewhere.
- Adds general-education slots (for example "take one A&H") to reach 180 credits.
- Says when a degree also needs a foreign language, which the plan doesn't include.
- Looks up a course's prerequisites and what it unlocks.
- Answers questions about each major's admissions, degree requirements and policies from official UW pages (`/ask`), citing its sources and refusing when it doesn't know.
- Has a website with a chat (the home page) and a Plan tab. Chat answers stream in as they are written, with progress messages, and you can ask follow-up questions.

## Quick start

```
python3 -m pip install -e ".[dev]"
python3 -m uvicorn advisor.api:app --app-dir src --reload
```

Then open http://127.0.0.1:8000/docs and try the planner:

```
curl -X POST http://127.0.0.1:8000/plan \
  -H "Content-Type: application/json" \
  -d '{"major": "cs", "start": "AU2026", "graduate_by": "SP2030", "max_credits": 18}'
```

`GET /majors` lists the majors. `/plan`, `/ask` and `/ask/stream` take a `major` (`cs`, `econ`, `hcde` or `physics`); it can be left out only when the API runs with one degree file (`ADVISOR_CATALOG`). Each file in `data/degrees/` is one major.

Optional fields of a degree file for UW rules:

- `gen_ed.department_limit` (`{"department", "credits", "categories"}`): at most this many credits from that department count toward those gen-ed categories together.
- `gen_ed.foreign_language`: the major needs a foreign language, up to this many credits. It only adds a note.
- `min_credits` in an admission path: the admission courses count as finished once completed and planned credits also reach this number.
- `placement` in a starting point: the options are placement levels, so one needn't be a prerequisite of the next.

### AI answers

Create a `.env` file in the project root with `ANTHROPIC_API_KEY=your-key` (never commit it; it is gitignored). Build the knowledge base once (one index for every file in `data/degrees/`; rebuild it after changing data or source pages), then ask a question:

```
python3 -m advisor.knowledge.ingest
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"major": "cs", "question": "How do I apply to the Allen School as a transfer student?"}'
```

#### How it works

An orchestrator replies to greetings, refuses private or off-topic requests, asks for a missing start or graduation quarter, and hands everything else to an advisor agent. The advisor uses the search, course and planner tools, then the orchestrator writes and streams the answer with sources.

- `POST /ask` returns the whole answer.
- `POST /ask/stream` takes the same body and sends progress and text, one JSON object per line.

Both agents default to `claude-sonnet-5-6`; change them with `ADVISOR_ORCHESTRATOR_MODEL` and `ADVISOR_AGENT_MODEL`. `ADVISOR_LLM_MODEL` (default `claude-sonnet-5-5`) covers only the evaluation judge and the older single-agent and knowledge-answer code.

Check the whole advisor with `python3 -m advisor.agent.evaluate` (needs a key and costs API credit). Check the knowledge answers alone with `python3 -m advisor.knowledge.evaluate` (add `--retrieval-only` to skip Claude; no key needed).

### Website

```
npm --prefix frontend install
npm --prefix frontend run dev
```

Then open http://localhost:5173 with the API running. The site expects the API on port 8000; set `VITE_API_URL` to change that. The API only accepts the site from port 5173.

Run the tests with `python3 -m pytest tests/` and `npm --prefix frontend test`.

## Status

The planner, UW CS data, draft HCDE, Economics and Physics data, web API, knowledge base, course and planner tools, orchestrator and advisor agents, streamed answers, and the website (chat and Plan tab) are done. Appointment booking is planned.

This is not an official UW tool. Confirm your plan with an advisor.
