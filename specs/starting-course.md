# Spec: starting-course

## Goal
Plans should suit beginners. UW's catalog recommends CSE 121 before 122, and 122 before 123, but today's planner only follows strict prerequisites, so it starts everyone in CSE 123. This adds the catalog's recommendations to the data and lets a student choose the programming course they start in. The default is CSE 121. The question and its options live in the degree data, so another degree could have different ones.

## Interface Contract

Python 3.12 and the existing React website. No new dependencies. Behavior not mentioned here stays as in the earlier specs.

### 1. Data (`data/uw_cs_bs.json`)

**`recommended`** is an optional course key. It has the same shape as `prereqs`: a list of groups, where every group is recommended and any one course in a group satisfies it. A missing key means `[]`. It covers courses the catalog text recommends taking before (or alongside) the course. Exactly these five courses get it:

| Course | `recommended` |
|---|---|
| CSE 122 | `[["CSE 121"]]` |
| CSE 123 | `[["CSE 122"]]` |
| CSE 447 | `[["MATH 208"], ["CSE 446"]]` |
| CSE 453 | `[["CSE 451", "CSE 452"]]` |
| CSE 478 | `[["CSE 312"], ["MATH 208"]]` |

- CHEM 142 and CHEM 143 recommend "MATH 120 or MATH 124". They don't get the key, because MATH 120 isn't in our course list and naming only MATH 124 would be misleading.
- Recommendations of placement tests or high-school courses are not recorded.

**`degree.starting_points`** is an optional list. A missing key means `[]`. The CS file has exactly this one:
```json
"starting_points": [{
  "id": "programming",
  "question": "Where are you starting in programming?",
  "default": "CSE 121",
  "options": [
    {"course": "CSE 121", "label": "New to programming", "done_by": ["CSE 142"]},
    {"course": "CSE 122", "label": "Some experience", "done_by": []},
    {"course": "CSE 123", "label": "A lot of experience", "done_by": ["CSE 143"]}
  ]
}]
```
- `options` are in the order the courses are taken.
- `done_by` lists other courses that count as having done that option. The catalog says CSE 142 overlaps 121, and CSE 143 overlaps both 122 and 123.

Nothing else in the data file changes.

### 2. Planner (`advisor.planner`)

**Validation.** `parse_catalog` raises `CatalogError` if:
- a `recommended` value breaks any rule that applies to `prereqs` groups (shape, empty group, duplicates, unknown course, the course itself). Cycles made only of recommendations are allowed;
- `starting_points` isn't a list, or an entry isn't an object with exactly the keys `id`, `question`, `default`, `options`;
- `id` or `question` isn't a non-empty str, or an `id` is repeated;
- `options` isn't a list of at least 2 objects with exactly the keys `course`, `label`, `done_by`;
- an option's `course` isn't a catalog course, or is an option more than once across all starting points; `label` isn't a non-empty str; or `done_by` isn't a list of distinct catalog courses, or includes one of that starting point's own options;
- `default` isn't one of the option courses;
- an option after the first doesn't name the previous option's course in any of its `recommended` or `prereqs` groups;
- prerequisites plus the "previous option before next option" links form a cycle.

**`Catalog.starting_points`**: a read-only property returning a new list of new dicts, in the data's shape and order (`[]` if none).

**`resolve_starting_points(catalog, starting_points=None, completed=()) -> list[dict]`** (public, in `__all__`). It returns one dict per starting point, in catalog order: `{"id": str, "start": str | None, "assumed": bool}`.
- `starting_points` is `None` or a mapping of id to course id. Course ids are normalized like `completed`. An omitted id uses its default.
- An option is **done** if its course, one of its `done_by` courses, or any later option is done. `completed` courses are normalized the same way.
- `start` is the first course the planner will schedule: the later of the chosen option and the first option that isn't done. It is `None` if every option is done.
- `assumed` is true only if the caller omitted that id **and** no option is done.
- `InputError` if `starting_points` is neither `None` nor a mapping, has an unknown id, or has a value that isn't a str naming one of that point's options. For a catalog with no starting points, any non-empty mapping is an error.

**`make_plan(..., completed_credits=None, starting_points=None)`**: a new last parameter, validated as above. For each starting point whose `start` isn't `None`:
- `start` and every later option are added to the courses to schedule, before the degree requirements are processed. Their own missing prerequisites are added in the usual way.
- Each of these courses can only be scheduled in a later quarter than the option before it. These links count like prerequisites when working out which courses are most urgent.
- Options before `start` are not added.

The courses count toward credits, gen-ed areas and requirements like any other scheduled course. Everything else, including `Plan.to_dict()`'s keys, is unchanged. `recommended` has no other effect on plans: it is information only. `Catalog.unlocks` still covers prerequisites only.

### 3. API (`advisor.api`)
- **`GET /starting-points`** returns 200 `{"starting_points": [{"id", "question", "default", "options": [{"course", "label"}]}]}`, in catalog order, `[]` if none. `done_by` is not included.
- **`GET /courses/{id}`** gains the key `"recommended"`: the groups, `[]` if none.
- **`POST /plan`** accepts the optional field `starting_points`: an object of string to string, or `null` (same as omitted). A wrong type is 422 `invalid_input`; so is any `InputError` from the planner.
- For a catalog with at least one starting point, both 200 bodies (feasible and infeasible) gain a top-level key `"starting_points"`, equal to `resolve_starting_points(...)` for that request. For a catalog with none, the bodies are exactly as before.

### 4. Tools (`advisor.tools`)
- **`get_course`** content gains `"recommended"`, as in the API.
- **`get_unlocks`** content gains `"recommended_for": [{"id", "title"}]`: the courses naming this one in a `recommended` group, sorted by id. A course already in `unlocks` is left out.
- **`make_plan`** accepts optional `starting_points`, an object of string to string, or `null`. Wrong types give `invalid_input`. Values are matched leniently, like `completed` (`"cse122"` works). The result has the same `starting_points` key as the API, under the same condition.
- **Descriptions** in `schemas()`:
  - `get_course` mentions recommended courses.
  - `get_unlocks` says `recommended_for` means recommended, not required.
  - `make_plan` explains `starting_points` and names each id, its option courses with labels, and its default, taken from the loaded catalog. For a catalog with none, the property and that text are left out.

### 5. Agent (`advisor.agent`)
`AGENT_SYSTEM_PROMPT` also tells Claude to:
- pass `starting_points` to `make_plan` when the student says how much programming they've done or where they placed;
- not reply with ASK only because the student hasn't said. It uses the default, and if the result says `assumed: true`, it states which course it assumed and that the student can start later if they placed higher;
- call recommended courses recommended, never required.

**Evaluation.** In argument accuracy, a `make_plan` item whose expected input has `starting_points` compares it after normalizing course ids (uppercase, whitespace and hyphens removed) and filling in omitted ids with their defaults. The defaults come from a new `Toolbox.starting_points()` method, which returns the same value as `Catalog.starting_points`. If the given toolbox has no such method, no defaults are filled in. So leaving out the default matches naming it. A malformed call value never matches and never raises.

When a plan doesn't fit (`feasible: false`), the prompt also tells Claude to:
- If the student gave no credit limit, call `make_plan` again with `max_credits: 18` and without summer.
- If the student didn't rule out summer, also try `include_summer: true` with the original credit limit.
- Respect any credit limit or summer preference the student stated. Never exceed or override it.
- Offer every option that worked (heavier quarters, summers), naming the credit limit used, and never say something is the only way, or is impossible, unless the alternatives were tried.

The planner, the tools, their defaults and the agent loop don't change.

**Reply limit.** The default `max_tokens` of `Agent` becomes `2048` (was `1024`), because answers with two plans came close to the old limit. `AnthropicLLM` keeps `1024`.

### 6. Website
- On load it also fetches `GET /starting-points`. For each one, the form shows a `<select>` labelled with `question`, placed after "Graduate by". Options read `"<course>: <label>"`, in order, with `default` selected. The help text is "Courses you've already taken are skipped."
- `/plan` requests include `starting_points` with every shown selection. "Raise credits" and "Graduate later" keep it.
- If the fetch fails, or the list is empty, no select is shown, the field is omitted, and the rest of the form works as before.
- The course dialog shows `"Recommended first: <courses>"` after "Prerequisites", formatted like prerequisites, only if there are any.

### File layout and test commands
- Developer: `src/`, `frontend/src/`, and `data/uw_cs_bs.json` (only the changes in section 1).
- Tester: `tests/`, `frontend/tests/`, `eval/`. New Python tests go in `tests/starting_course/`. The tester also updates earlier tests that pin a contract changed here (exact `/courses/{id}` keys, tool content and schemas, website request bodies, real-data plans).
- Python: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`
- Website: `npm --prefix frontend test`

**Answer key** (`eval/tool_questions.jsonl`): tool-11 ("what does cse121 lead to?") must now also mention CSE 122. Add at least two plan questions: one from a student who has never programmed, and one from a student who placed into CSE 122. Recheck all plan items against the new plans.

### Test fixture `START`
Every course has 4 credits, is offered in all four quarters, and has no gen-ed. The catalog has no `gen_ed` section.
- `P 101`, `P 110`, `P 113`: no prereqs. `P 102`: recommended `[["P 101"]]`. `P 103`: recommended `[["P 102"]]`. `X 200`: prereqs `[["P 103", "P 113"]]`.
- Requirements: `n_of` 1 from `["P 103", "P 113"]`, then `all_of` `["X 200"]`.
- One starting point: id `prog`, default `P 101`, options `P 101` (done_by `["P 110"]`), `P 102` (`[]`), `P 103` (`["P 113"]`).

## Acceptance Criteria

### Correct behavior
- AC-1: START, AU2026 to AU2028, no other arguments: AU2026 `[P 101]`, WI2027 `[P 102]`, SP2027 `[P 103]`, AU2027 `[X 200]`; 16 credits.
- AC-2: Same with `starting_points={"prog": "P 102"}`: P 102, P 103, X 200 in three quarters. With `"P 103"`: P 103, X 200.
- AC-3: Same with `completed`:

  | completed | courses, in order | `start` | `assumed` |
  |---|---|---|---|
  | none | P 101, P 102, P 103, X 200 | P 101 | true |
  | P 101 | P 102, P 103, X 200 | P 102 | false |
  | P 110 | P 102, P 103, X 200 | P 102 | false |
  | P 102 | P 103, X 200 | P 103 | false |
  | P 103 | X 200 | None | false |
  | P 113 | X 200 | None | false |

- AC-4: A choice and completed courses combine to the later one: choosing P 101 with P 102 completed starts at P 103; choosing P 103 with P 101 completed starts at P 103. `assumed` is false in both.
- AC-5: Real data, AU2026 to SP2030, 18 credits, default: feasible, 180 credits. CSE 121 is in AU2026, CSE 122 in WI2027, CSE 123 in SP2027.
- AC-6: Real data, `{"programming": "CSE 123"}`: the plan is identical to the one from before this change. For AU2026 to SP2030 at 18 credits that is 182 credits, with CSE 123, MATH 124 and MATH 208 in AU2026.
- AC-7: The real data has exactly the `recommended` values and starting point in section 1. Every recommended course is named in that course's text in `data/knowledge/course_descriptions.json`.
- AC-8: A catalog without `recommended` or `starting_points` (e.g. MINI and MINI_GE) gives the same plans and the same `/plan` bodies as before.
- AC-9: `GET /starting-points` returns the exact body for START and the real data, and `[]` for MINI.
- AC-10: `POST /plan` on START returns the same plan as a direct `make_plan`, plus `starting_points == [{"id": "prog", "start": "P 101", "assumed": true}]`. An infeasible request (AU2026 to SP2027) also has that key, with `unscheduled == ["X 200"]`.
- AC-11: `GET /courses/CSE 123` gives `recommended == [["CSE 122"]]`, and CSE 332 gives `[]`. The `get_course` tool agrees.
- AC-12: `get_unlocks` on real data: CSE 121 has `recommended_for` equal to CSE 122 with its title, and `unlocks` unchanged. CSE 332 gives `[]`.
- AC-13: The `make_plan` tool accepts `{"programming": "cse122"}` and gives the same plan as `"CSE 122"`. Its description names `programming`, all three courses and the default.
- AC-14: `AGENT_SYSTEM_PROMPT` mentions `starting_points`, assumed starting courses, and recommended versus required. The check is robust to wording.
- AC-15: Argument accuracy: expected `{"programming": "CSE 122"}` matches `"cse 122"`, not `"CSE 121"` or an omitted field. Expected `{"programming": "CSE 121"}` also matches an omitted or `null` field.
- AC-16: Website: the select shows the question and three options, with the default chosen. Submitting sends `starting_points: {"programming": "CSE 121"}`; after choosing CSE 123, it sends that, and so does "Graduate later".
- AC-17: The course dialog shows "Recommended first: CSE 122" for CSE 123 and no such line for a course with none.

### Invalid input
- AC-18: Each validation rule in section 2 raises `CatalogError`, one test per rule.
- AC-19: `starting_points` of `[]`, `"P 101"`, `{"x": "P 101"}`, `{"prog": "X 200"}`, `{"prog": 5}`, `{"prog": None}`, and `{"prog": "P 101"}` on MINI each raise `InputError` in `make_plan` and `resolve_starting_points`. Through `/plan` each gives 422 `invalid_input`, and through the tool each gives `invalid_input`. Never a 500.

### Edge cases
- AC-20: `starting_points` of `None` or `{}` behaves as omitted, everywhere, including the tool on a catalog with no starting points (where the schema leaves the property out).
- AC-21: Two consecutive options are never in the same quarter, even at `max_credits=20`.
- AC-22: Changing a list or dict returned by `Catalog.starting_points` or `resolve_starting_points` doesn't affect later calls. No call changes its inputs.
- AC-23: A catalog with two starting points schedules both sequences, and choosing one leaves the other at its default.
- AC-24: Website: when `/starting-points` fails or returns `[]`, there is no select and the request has no `starting_points`. Building a plan still works.
- AC-25: `AGENT_SYSTEM_PROMPT` contains `max_credits`, the number `18` and `include_summer`, and has an instruction for plans that aren't feasible, one to respect limits the student stated, and one against claiming "only" for untried options. The check is robust to wording.
- AC-26: On the real catalog, AU2026 to SP2030 without summer, starting at CSE 121 or CSE 122: `make_plan` through the tool is infeasible with the default credit limit and feasible with `max_credits: 18`, with no quarter over 18 credits and no SU quarter.
- AC-27: `Agent` without `max_tokens` sends `max_tokens=2048` on every API call; a given value is still sent as is.

## Out of scope
- Other degrees, and any starting question besides programming.
- Using recommendations to change plans beyond the starting sequence. For example, CSE 453 doesn't pull in CSE 451.
- Placement tests, and choosing between the old (142/143) and new (121/122/123) sequences.
- Asking the student a follow-up question in chat about their experience.
- Fixing the CSE 143 data conflict.
