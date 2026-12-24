# Spec: Choose a major

## Goal
Students choose CS or HCDE once, above both tabs. The chat, the Plan tab and the search then work for that major. Code decides which major is used, never Claude. Adding a third major later should need only data and source pages. For CS students, plans and search results stay exactly as they are.

## Interface Contract

### 1. Data (`data/degrees/<id>.json`)
New fields in `degree`:

| Field | CS | HCDE |
|---|---|---|
| `id` | `cs` | `hcde` (exists) |
| `short` | `CS` | `HCDE` |
| `title` | `Computer Science` | `Human Centered Design & Engineering` |
| `audience` | `Allen School CS B.S.` | `HCDE B.S.` |
| `adviser` | `an Allen School academic adviser` | `an HCDE academic adviser` |
| `advising` | `{"label": "Contact Allen School advising", "url": "https://www.cs.washington.edu/academics/undergraduate/advising/"}` | `{"label": "Contact HCDE advising", "url": "https://www.hcde.washington.edu/advising"}` |
| `examples` | the three in `Chat.tsx` today | `Make me a plan from autumn 2026 to spring 2030 with 18 credits a quarter.`, `What do I need to take before HCDE 310?`, `How do I apply to the HCDE major?` |
| `draft` | not present | `true` |

**`advisor.majors`:**
- `Major`: frozen dataclass with the fields above (`advising_label`, `advising_url`, `examples` as a tuple, `draft` false if missing) and `has_starting_points: bool`.
- `load_major(catalog) -> Major`, from the dict that `read_catalog` returns. A missing field falls back to the CS value, so small test catalogs keep working. A field of the wrong type raises `CatalogError`.

### 2. API
- `create_app(catalog_path, answerer=None, streamer=None)`: `catalog_path` is one path or a list of paths. `answerer` and `streamer` are a callable, or a dict from major id to callable. Two files with the same `id` raise `CatalogError`.
- The default app loads every `data/degrees/*.json`, sorted by file name. `ADVISOR_CATALOG` still limits it to one file.
- Each major has its own `Toolbox`, `AdvisorAgent` and `Orchestrator`, built when it is first asked something.
- **`GET /majors`** returns `{"majors": [...]}` in load order, each with exactly:
  `id`, `short`, `title`, `draft`, `examples`, `advising` (`{label, url}`), `starting_points` (as `GET /starting-points` returns today), `admission` (null, or `{question, default, options: [{id, label}]}`), `areas` (`[{code, name}]` from `gen_ed.categories`, those with more than 0 credits, in data order).
- **`GET /starting-points` is removed.** `/majors` replaces it.
- **`major`** is a new field in the body of `POST /plan`, `/ask` and `/ask/stream`.
  - Missing or null: used automatically if the app has one major. With several: 422 `invalid_input`, `major is required`.
  - Not a string, or unknown: 422 `invalid_input`, `unknown major: 'xyz'`.
- `GET /courses` and `GET /courses/{id}` need no major and don't change.
- `GET /health` also has `majors` (list of ids). Its `degree_name` is that of the first major.

### 3. Chat
- `Toolbox.major` is the `Major` of its catalog. `Orchestrator(..., major=None)`: None means the CS values.
- **Prompts** are templates filled in from the `Major`: `audience` in the advisor prompt, `short` in the routing prompt, the off-topic text and the tool descriptions, `adviser` in the refusal text. The two rules about starting courses are included only if `has_starting_points`.
- The existing constants (`AGENT_SYSTEM_PROMPT`, `ROUTE_PROMPT`, `ADVISOR_PROMPT`, `WRITE_PROMPT`, `OFF_TOPIC_MESSAGE`, `REFUSAL_MESSAGE`) keep their names and hold the CS version. Only the routing prompt's text changes for CS, in two places:
  - Rule 3 becomes: `Unrelated to UW {short} advising, and not about another UW major: reply with the single word OFFTOPIC. Judge follow-ups by the earlier messages.`
  - This new rule 4 follows it, and the old rules 4 and 5 become 5 and 6:
  > Asks for a degree plan, the requirements or the admission rules of a different major: reply with the single word OTHERMAJOR. Comparing majors, applying to {short}, and courses of any department are not this.
- **OTHERMAJOR** ends the message after that one call, like OFFTOPIC. The answer has status `refused`, reason `other_major`, and this text from code: `This chat is about {short}. I can also help with {others}: choose it at the top of the page.` Several others are joined by commas and "or". If the app has only one major: `I can only help with {short} so far.`
  The `Orchestrator` gets the other majors' `short` names as `other_majors: list[str] = []`.
- `make_plan` always uses the toolbox's own major. It has no major field, so Claude can't choose another one.
- **Gen-ed names:** where a category has `accepts`, its meaning differs from UW's usual one, so its `name` from the degree file replaces the fixed name in the chat's plan table and in the advisor prompt's list of requirement names. For HCDE that is "Additional Arts and Humanities or Social Sciences (AoI)" instead of "Areas of Inquiry (AoI)". `Major` has them as `area_names: dict[str, str]` (code to name, empty for CS), and `plan_table(plan, n, names=None)` takes them. CS tables and prompts don't change.
- **Draft note:** if `draft`, the notes of every `make_plan` result with a plan include: `Say that {short} plans are a draft that no {short} adviser has checked yet, so the student should confirm the plan with an adviser.`
- **`get_unlocks`:** `unlocks` lists only courses that the major uses, and `other_unlocks` the ids of the rest. If there are any, `note` is: `Say in one sentence that it also unlocks N other courses that aren't part of the {short} degree, naming at most three.` (`1 other course that isn't` for one.) A course that the major uses is one in its requirements, admission paths or starting points, or a prerequisite of one, as in the search index.

### 4. Search
- `advisor.knowledge.ingest` builds one index for all majors; `--catalog` can be given several times and defaults to every file in `data/degrees/`. `build_index` takes one catalog path or a list.
- Every chunk made from a degree file is tagged with that degree's `id` only, **including the gen-ed chunk**, because the credits differ per major.
- CS keeps its chunk ids, titles and texts. Other majors' ids start with `<id>-`, and "CS B.S. requirement" becomes "{short} B.S. requirement".
- A source page's `degrees` may be `all`, ids of the loaded majors, or ids of other degree files in the same folder as a loaded one. Anything else is a `SourceError`. A page only for majors that aren't loaded is skipped, so `--catalog data/degrees/cs.json` alone works.
- `uw-gen-ed.md` is tagged `cs`, because it is the College of Arts and Sciences' page and HCDE belongs to Engineering.
- `Toolbox` searches with its own major's id. If the index has nothing for that major: `knowledge_base_unavailable`.
- **New source pages** in `data/knowledge/sources/`, in the same format as the CS ones, tagged `hcde`, saved from UW's public pages:

| Page | Address |
|---|---|
| Requirements, natural sciences, engineering fundamentals | `www.hcde.washington.edu/bs/requirements/2024`, `/natural-sciences`, `/engineering-fundamentals` |
| Admission, policies, schedule | `www.hcde.washington.edu/bs/admissions`, `/bs/policies`, `/bs/schedule` |
| Advising | `www.hcde.washington.edu/advising` |
| Engineering placement | `www.engr.washington.edu/current/engineering-undeclared/placement-requirements`, `/placement-faqs` |

  Text is copied, not summarized. Names, emails and phone numbers of individual staff or students are left out; shared addresses may stay. A row per page goes into `sources.verification.md`.

### 5. Website
- **Title:** "UW Advisor", also in the browser tab.
- **Start:** loads `/majors`. On failure: "Can't reach the advisor. Is the API running?" and a "Try again" button.
- **No major yet** (no `?major=`, or an unknown one): only the heading "What's your major?" and one button per major, labelled with its `title`. No tabs. With only one major, it is chosen automatically.
- **Major chosen:** a "Major" dropdown with the `short` names above both tabs, and `?major=<id>` in the address (`history.replaceState`; other parameters stay).
- **Switching:** if a message was sent, a plan was built or the form was changed, a dialog asks "Switch to HCDE? This clears your chat and plan." with "Switch" and "Cancel". Otherwise it switches at once. Cancel and Escape change nothing. Switching empties the chat, form and results, and stops an answer that is still arriving. The open tab stays open.
- **Requests:** `major` goes with every `/plan` and `/ask/stream` request.
- **Chat:** heading "Ask about your {short} degree", examples and advising link from `/majors`. An `other_major` reply is shown as a normal message, without the "Best for a human adviser" box.
- **Plan tab:**
  - If the major has `admission`: a dropdown with its question and labels, set to the default and always sent as `admission`.
  - "Advanced" shows only the major's `areas`. Their `name` is used there, in the plan table and in the CSV. The course details use the same names. A code that isn't in `areas`, such as NSc for HCDE, gets the fixed name from `labels.ts`; an unknown code is shown as it is.
  - Notes below the table, in this order after the overlap notes, each only if it applies:
    - `admission.opens`: `This plan assumes you're admitted for Autumn 2027. That's the earliest possible, and it isn't guaranteed.`
    - `suggested`: `These courses are suggestions, and others count too: MATH 124, STAT 220.`
    - `draft`: `HCDE plans are a draft. No HCDE adviser has checked them yet, so confirm yours with one.`
  - "Not in the CS course list, ignored" becomes "Not in our course list, ignored".

### 6. General
- **Side effects:** none beyond today's. The major isn't stored anywhere except in the address.
- **Test commands:** `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`, `npm --prefix frontend test`, `npm --prefix frontend run build`
- **File layout:** implementation `src/`, `frontend/src/`, `frontend/index.html`, `data/degrees/`, `data/knowledge/`, `README.md`; tests `tests/`, `frontend/tests/`, `eval/`

## Acceptance Criteria

### Correct behavior
- AC-1: `GET /majors` returns `cs` and `hcde` in that order with exactly the fields above. CS: `admission` null and 8 areas. HCDE: no starting points, three admission options, and areas C, W, A&H, SSc, AoI, DIV.
- AC-2: The same `/plan` body with `major` `cs` and `hcde` gives a plan for that degree.
- AC-3: `/ask` and `/ask/stream` reach only the chosen major's agent. Two majors asked at the same time don't mix.
- AC-4: The prompts and tool schemas sent for HCDE contain "HCDE" and no "CS B.S." or "Allen School", and nothing about starting courses.
- AC-5: OTHERMAJOR gives the exact text with one other, two others and none, after one Claude call.
- AC-6: `get_unlocks("MATH 126")` for CS lists only courses CS uses; `unlocks` and `other_unlocks` together are the full list of today.
- AC-7: An HCDE search returns only chunks tagged `hcde` or `all`, a CS search only `cs` or `all`.
- AC-8: The draft note is in HCDE plan results, also with options, and never in CS results.
- AC-9: The website shows the choice first, puts the major in the address, and opens directly with `?major=hcde`.
- AC-10: Switching asks first, then clears chat, form and results. A late answer from the old major never appears.
- AC-11: The admission dropdown is sent as `admission`, and each of the three notes appears exactly when it applies, with the exact text.

### CS stays the same
- AC-12: CS plans equal the recorded ones for all cases in `tests/major_rules/old_cs_plans.json`.
- AC-13: Every CS chunk has the same id, title and text as before. Only the tags of the gen-ed chunk and of the chunks of `uw-gen-ed.md` change, from `all` to `cs`.
- AC-14: The constants of section 3 equal today's text, except the routing prompt.

### Invalid input
- AC-15: Two majors and no `major`, or null: 422 `major is required`. Unknown, empty or a number: 422 `unknown major: ...`. No agent is called.
- AC-16: Two degree files with the same id, or a new field of the wrong type: `CatalogError`.
- AC-17: A source page tagged with an unknown major: `SourceError`.
- AC-18: `GET /starting-points` is 404.

### Edge cases
- AC-19: An app with one catalog needs no `major`, and accepts its own id.
- AC-20: `?major=xyz` and `?major=` show the choice. Other address parameters are kept.
- AC-21: Choosing the current major again does nothing. Nothing used yet: no dialog.
- AC-22: Cancel keeps an answer that is still arriving.
- AC-23: `/majors` fails, then "Try again" works.
- AC-24: No `other_unlocks`: no `note`. Exactly one: singular.
- AC-26: An HCDE plan shows "Additional Arts and Humanities or Social Sciences" for AoI and "Writing" for W on the Plan tab, in "Advanced" and in the CSV, and the first of them in the chat's table. CS shows the same names as before.
- AC-27: Indexing only `cs.json` with the real source pages works and gives the same chunks as the CS part of the full index.
- AC-28: For HCDE, the course details show "Natural Sciences" and "Reasoning", never NSc or RSN alone, and the major's own name for AoI.
- AC-25: A plan without `suggested` or with `opens` null shows neither note.

## Out of scope
- Double majors, minors and Computer Engineering.
- Saving chats or the major on a server, and logins.
- Several majors in one chat.
- Checking the HCDE data with an HCDE adviser.
