# AI University Advisor

An AI advisor for University of Washington students. The AI handles routine questions, such as course plans and prerequisites, and escalates anything that needs authentication or advisor access to a human advisor. It supports the Computer Science B.S. and, as drafts that no adviser of those departments has checked, the Human Centered Design & Engineering (HCDE) B.S., the Economics B.A., the Physics B.S. (Comprehensive), the Mathematics B.A. (Standard), the Chemistry B.S. (not ACS-certified) and the Biology B.S. (for students applying in Autumn 2026 or later).

## What it does

- Builds a quarter-by-quarter course plan from a start quarter and a graduation date.
- Respects prerequisites, when courses are offered, and per-quarter credit limits.
- Counts courses you have already taken and credits earned elsewhere.
- Adds general-education slots (for example "take one A&H") to reach 180 credits.
- Says when a degree also needs a foreign language, which the plan doesn't include.
- Looks up a course's prerequisites and what it unlocks.
- Answers questions about each major's admissions, degree requirements and policies from official UW pages (`/ask`), citing its sources and refusing when it doesn't know.
- Has a website with a chat (the first screen) and a Plan section. Chat answers stream in as they are written, with progress messages, and you can ask follow-up questions.
- In the Plan section the plan updates as you change the settings and says what moved. If a plan doesn't fit, the site looks for a credit limit that does; on the first try, with the credit slider untouched, it shows that plan right away and says so. Choosing a class shows which planned classes come before and after it.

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

`GET /majors` lists the majors. `/plan`, `/ask` and `/ask/stream` take a `major` (`biology`, `chemistry`, `cs`, `econ`, `hcde`, `math` or `physics`); it can be left out only when the API runs with one degree file (`ADVISOR_CATALOG`). Each file in `data/degrees/` is one major.

Optional fields of a degree file for UW rules:

- `gen_ed.department_limit` (`{"department", "credits", "categories"}`): at most this many credits from that department count toward those gen-ed categories together.
- `gen_ed.foreign_language`: the major needs a foreign language, up to this many credits. It only adds a note.
- `min_credits` in an admission path: the admission courses count as finished once completed and planned credits also reach this number.
- `placement` in a starting point: the options are placement levels, so one needn't be a prerequisite of the next.
- A requirement of type `sequence` (`{"name", "type", "id", "options"}`): choose one whole sequence. Each option (`{"id", "label", "slots"}`) needs one course from every slot, and courses of different options never combine. The first option is the default; a student who has started another one continues it. If no plan fits that way, the other options the student has started (and the default) are tried. With `question` and `choices` (`{"id", "label"}`; each option then names its `choice`) the student can pick, and `/plan` and the chat tool take `sequences`, for example `{"chemistry": "short"}`. An admission path's sequence has only `id` and `options` with `id` and `slots`, and follows the degree's option.
- A starting point only applies to a plan that needs one of its courses.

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

The address keeps the section (`?major=biology&tab=plan`). The figure on the start page runs on the engine of [`@lucasmarkes/hairline`](https://www.npmjs.com/package/@lucasmarkes/hairline), copied into `frontend/src/hairline/`.

Run the tests with `python3 -m pytest tests/` and `npm --prefix frontend test`.

## Status

The planner, UW CS data, draft HCDE, Economics, Physics, Mathematics, Chemistry and Biology data, web API, knowledge base, course and planner tools, orchestrator and advisor agents, streamed answers, and the website (chat and Plan section) are done. Appointment booking is planned.

This is not an official UW tool. Confirm your plan with an advisor.
