# Spec: Moving credit decisions from the prompt into code

## Goal
13 of the prompt's 34 rules are about counting credits, and two of them conflict. Claude should only report what the student said; the code decides what it means, and the planner's result tells Claude what to say. This makes the prompt shorter and the decisions the same every time.

Replaces the prompt rules in section 4 of `specs/total-credits.md`, all of `specs/area-credits.md`, and the "call make_plan again" rule from `specs/plan-facts.md`. The planner (`src/advisor/planner.py`), `/plan`, the website, the other tools and `eval/` don't change.

## Interface Contract
Python: `advisor.tools.Toolbox` (`make_plan` tool) and `advisor.agent.AGENT_SYSTEM_PROMPT`. No new dependencies, no side effects, inputs are never mutated.

### 1. Tool input
`completed_credits` is removed from the tool (passing it is `invalid_input`, unknown field). New optional properties:
- `area_credits`: array or null. Each item is an object with exactly `area` (string, enum of the catalog's category codes: C, RSN, W, A&H, SSc, NSc, AoI, DIV), `credits` (integer) and `source` (enum `included`, `extra`, `unclear`), all required, no other keys. Description, in substance: credits the student said are in a gen-ed area; report only what they said. `included`: they said the credits are from the listed courses, or are part "of the credits" or "of those credits", with the example "10 of the credits are in natural sciences". `extra`: they said another, additional, more, on top of or besides, or they are answering a question about unused credits. `unclear`: anything else, such as "I have 10 credits in natural sciences".
- `other_credits`: integer or null. Description, in substance: credits the student said they have on top of the listed courses, when they gave no overall total; includes any extra area credits.

`total_credits_earned` stays required, with its description plus: it isn't the per-quarter credit limit; and in follow-ups, keep passing the same total.
The main tool description keeps every sentence, except that the two about credits per gen-ed category and not including listed courses are replaced by wording that fits these inputs, and it mentions `ask_student`, `notes` and `options`.

Errors, `ok=False`, `invalid_input`: wrong types (bools aren't integers), unknown area or source, missing or extra item keys, `credits` or `other_credits` outside 0 to 400, `other_credits` together with an integer total. The existing errors for `total_credits_earned` (missing, type, range) stay.
Several items may name the same area; items with the same area and source are added up. If all items of an area together are above 400, that is `invalid_input` too, with a message that names `area_credits` and 400.

### 2. Decisions
Definitions:
- `listed`: as today, the catalog credits of the distinct known courses in `completed`.
- `unknown`: true if `completed` has a course the catalog doesn't know.
- `in_area(a)`: the catalog credits of the distinct known courses in `completed` whose `gen_ed` contains `a`.
- `room`: `total - listed` with a total; else `other_credits` if given; else unlimited.

Steps, in order:
1. total < `listed`: ask **T1**.
2. Split each area's credits into sure extra credits and undecided credits:
   - `extra` items: all sure extra.
   - `included` and `unclear` items of an area are taken together against `in_area(a)`, `included` first. The part within `in_area(a)` is not added for `included`, and undecided for `unclear`. The part beyond it can't be from those courses, so it is sure extra, except for `included` credits when `room` is unlimited and `unknown` is false: those aren't added.
3. The sum of sure extra credits > `room`: ask **T2** (total given) or **T3** (`other_credits` given).
4. If there are undecided credits: when sure extra + undecided > `room`, they are included. Otherwise build the plan both ways (none added, all added). If the outcomes are the same (equal plans, or both infeasible with equal unscheduled lists) they are included. If they differ, ask **T4**.
5. Build the plan. The planner gets the sure extra credits per area, plus `TOTAL = room` when room is limited; or null when there is nothing to pass. This also applies to the lowest-limit search and to `options`.

Asking means `ok=True` and the content is exactly `{"ask_student": <text>}`, with no plan:
- T1: "You said you have {total} credits in total, but the courses you listed already add up to {listed}. Which is right?"
- T2: "You said you have {total} credits in total, but the courses you listed and your other credits add up to {listed + sure extra}. Which is right?"
- T3: "You said you have {other} credits on top of your courses, but the areas you named add up to {sure extra}. Which is right?"
- T4: "Are your {n} {area name} credits from the courses you listed, or extra credits on top of them?" With several areas: "{n} {name} and {m} {name} credits" in catalog order, or "a, b and c" for three or more; only areas that still have undecided credits are named. n is the full number reported as unclear for that area.
Area names are the catalog's category names.

### 3. Result
`feasible`, `plan`, `starting_points`, `facts` (with `earned_credits`) and the infeasible fields stay as they are. `earned_credits` keeps its definitions, using what the planner got. New keys:

`notes`: always present, a list of strings, each an instruction to Claude, only when it applies, in this order:
- N1, any known completed course or any earned credits: the plan's total counts only what is left to take; say so, and never suggest that the student ends up short of 180 credits because of it.
- N2, `earned_credits.other` > 0: say that the plan counts {total} earned credits.
- N3, `not_used_yet` > 0: say that {n} of the student's credits aren't used yet, because you don't know which requirements they cover, and ask whether any were in a gen-ed area, so that the plan can be shortened.
- N4, area credits that were reported as `included` or `unclear` and not added: say in one short sentence that the {n} {area name} credits were treated as part of the listed courses, so that the student can correct it. {n} is the number not added; several areas are listed in one note.
Each note contains the numbers and area names given here. No other notes.

`options`: only when `feasible` is false; a list with up to two items, without summer first:
- without summer, at `lowest_credit_limit.without_summer`, if that isn't null;
- with summer, at the requested limit if `with_summer` is at or below it, otherwise at `with_summer`, if that isn't null.
- An option equal to the request (same limit and summer setting) is left out.
Each item: `{"credit_limit": int, "include_summer": bool, "plan": <plan dict or null>, "facts": <dict or null>}`. `plan` and `facts` are null when `credit_limit` is above both 18 and the requested limit; otherwise `plan` is the planner's plan with those settings, and `facts` holds that plan's `last_course_quarter`, `last_quarter`, `heaviest_quarter_credits` and `summer_quarters`. If the planner can't build an option after all, it is left out.

### 4. `AGENT_SYSTEM_PROMPT`
Remove these rules: the "When make_plan returns feasible: false ... call make_plan again" rule; "When the student already has credits or completed courses ..."; and all 12 rules from "When the student has said how many credits they have in total" to "When you treated area credits as already included".
Replace "Offer every option that worked ..." and add, so that the prompt says:
- In make_plan, report what the student said, now or earlier in the conversation. Never add, subtract or correct credits yourself.
- If a result has ask_student, don't call make_plan again: reply starting with the word ASK, followed by that question.
- Follow every item in a result's notes, without quoting the notes or mentioning them.
- If a result has options, offer each one the student hasn't ruled out, with its credit limit; when it has no plan, only say how many credits per quarter it needs. Say something is the only way, the lowest limit, or impossible only if facts shows it.
Every other sentence stays exactly as it is. The result has at most 24 rules (lines starting with "- ").

### File layout and commands
- Developer: `src/advisor/tools/`, `src/advisor/agent/__init__.py`. Tester: `tests/`, including removing or rewriting tests of the replaced rules, input and errors.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`

## Acceptance Criteria
Real UW catalog, AU2026 to SP2030, `max_credits` 18, unless stated. SIX = CSE 121, CSE 122, MATH 124, MATH 125, PHYS 121, CHEM 142 (28 credits, all in NSc). FOUR = the first four (18).

### Correct behavior
- AC-1: SIX, total 28, NSc 10 `unclear`: the same plan as without the area (152 credits), with N4.
- AC-2: SIX, null total, NSc 10 `extra`: the planner gets `{"NSc": 10}` (142 credits), no N4.
- AC-3: SIX, null total, NSc 10 `unclear`: T4 with "10 Natural Sciences", because the plans differ.
- AC-4: SIX, total 48, NSc 10 `unclear`: no question if both plans are equal, otherwise T4. Compare with the planner directly.
- AC-5: SIX, total 48, SSc 10 `unclear` or `included`: the planner gets `{"SSc": 10, "TOTAL": 20}`.
- AC-6: completed PHYS 121 and CHEM 142, total 30, NSc 15 `included`: the planner gets `{"NSc": 5, "TOTAL": 20}`, and N4 says 10.
- AC-7: FOUR, total 60, no areas: 137 credits, N1, N2 with 60, N3 with 17. With SSc 15 `extra`: 122 credits.
- AC-8: CSE 121 and MATH 124, null total, `other_credits` 40: 49 earned credits.
- AC-9: No courses and no credits: `notes` is empty.
- AC-10: Infeasible requests: `options` match the planner called directly, for requests with and without summer, and for a lowest limit at 18, above 18, and null.
- AC-11: The prompt meets section 4: each new rule present (removing or inverting one fails a test), removed rules gone, all others word for word, at most 24 rules.
- AC-12: Both agents pass `ask_student` on so that the reply is a `clarify` answer (with a fake client).

### Questions and errors
- AC-13: SIX, total 28, SSc 10 with any source: T2 with 28 and 38. NSc 10 `extra`: T2 as well.
- AC-14: FOUR, total 10: T1 with 10 and 18. `other_credits` 10 with SSc 15 `extra`: T3 with 10 and 15.
- AC-15: Every error in section 1, without calling the planner.

### Edge cases
- AC-16: Sure extra credits exactly equal to `room` work; one more is a question. Undecided credits exactly filling the room are compared; one more is included.
- AC-17: Unknown courses: PSYCH 101 and CSE 121, null total, SSc 5 `included`: the planner gets `{"SSc": 5}`. CSE 121 alone with the same area: nothing is added, with N4.
- AC-18: Several areas and sources at once, the same area twice, 0 credits, null and empty lists.
- AC-19: Sweep over courses, totals, areas and sources: a feasible plan plus the earned credits always reaches 180, and results are deterministic.
- AC-20: With no area credits and no `other_credits`, plans and `facts` are identical to those from before this change.

### Checked with the real Claude (by the orchestrator session, not automated)
- AC-21: The messages from both earlier credit fixes, plus the conflicting case, the partly included case and plans that don't fit, before and after.
- AC-22: The 70-question evaluation still meets every target.

## Out of scope
- Changing how the planner counts. Changing `/plan` or the website.
