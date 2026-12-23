# Spec: Counting a student's total credits

## Goal
When a student says how many credits they have ("I have 60 credits, including CSE 121 and MATH 124"), the plan counts all of them, not only the listed courses. The code does the subtraction, and the answer says which credits couldn't be used yet and asks what they were.

Measured before the build with the real Claude: of 9 kinds of messages where this matters, 0 were handled correctly.

## Interface Contract
Python, `advisor.tools.Toolbox` and `advisor.agent.AGENT_SYSTEM_PROMPT`. The planner, `/plan`, the website, the other tools and the answer keys in `eval/` don't change.

### 1. `make_plan` tool input
- New property `total_credits_earned`: `{"type": ["integer", "null"], "description": <text>}`, added to `required` after `start` and `graduate_by`. Text: "Every credit the student says they have earned so far, including the courses in completed. Copy the number they gave, now or earlier in the conversation; don't add or subtract anything. null if they never gave a total."
- `completed_credits` gains the description: "Credits per gen-ed category (C, RSN, W, A&H, SSc, NSc, AoI, DIV), when the student said which categories their credits are in. If the student gave a number of credits on top of the courses in completed instead of an overall total, pass null in total_credits_earned and that number as TOTAL here; TOTAL includes any category credits. No other keys are allowed."
- The existing tool description keeps every sentence.

### 2. Rules in `Toolbox.run("make_plan", ...)`
Definitions: `listed` = the catalog credits of the distinct courses in `completed` that the catalog knows (after the existing id matching). `areas` = the sum of `completed_credits` without `TOTAL`.

Errors are `ok=False` with `error: "invalid_input"`, and no plan is built:
- key missing: message contains `total_credits_earned` and says to pass the total or null;
- not an int (bools count as not an int) or null, or outside 0 to 400;
- an int together with `TOTAL` in `completed_credits`;
- total < `listed`: the message contains both numbers;
- total < `listed` + `areas`: the message contains the total and that sum.

With an int, the planner gets `completed_credits` plus `TOTAL = total - listed`. With null, the planner gets `completed_credits` exactly as today. The input is never mutated. This also applies to the lowest-limit search behind `facts`.

### 3. `facts.earned_credits`
Always present in `facts`, for feasible and infeasible results:
- `total`: `listed + other`;
- `from_listed_courses`: `listed`;
- `other`: the `TOTAL` the planner got, or `areas` if there was none (0 if neither);
- `not_used_yet`: null when infeasible. Otherwise the credits with no category that the plan had no room for: `max(0, min(other - areas, total + plan total_credits - 180))` when the plan has no `ELECTIVE` slots, and 0 when it has any. 180 stands for the catalog's own total; with a catalog that has no gen-ed section it is 0 (there an int total is `invalid_input`, because the planner can't count credits without one).

### 4. `AGENT_SYSTEM_PROMPT`
Keeps every rule, and also says:
- When the student has said how many credits they have in total, now or earlier in the conversation, pass that exact number as total_credits_earned in every make_plan call; otherwise pass null. Never work out the number yourself, and don't confuse it with a per-quarter credit limit.
- If make_plan says that the total is lower than the listed courses, don't guess: tell the student both numbers and ask which is right. Don't call it again with other numbers.
- When facts.earned_credits.other is above 0, say how many earned credits the plan counts (`total`).
- When facts.earned_credits.not_used_yet is above 0, say that this many of the student's credits aren't used yet, because you don't know which requirements they cover, and ask whether any were in a gen-ed area, so that the plan can be shortened.
- When the student then names an area, pass it in completed_credits, together with the same total.
- Don't ask about areas, or mention unused credits, when not_used_yet is 0 or null.

### File layout and commands
- Developer: `src/advisor/tools/`, `src/advisor/agent/__init__.py`. Tester: `tests/credits/` (new), and updates to existing tests that this makes outdated (calls to the tool without the new key, exact `facts`, schema checks).
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`. No new dependencies.

## Acceptance Criteria
All on the real UW catalog, AU2026 to SP2030, `max_credits` 18, unless stated. FOUR = CSE 121, CSE 122, MATH 124, MATH 125 (18 credits).

### Correct behavior
- AC-1: FOUR with total 60: feasible, plan `total_credits` 137, and `earned_credits` = `{total: 60, from_listed_courses: 18, other: 42, not_used_yet: 17}`.
- AC-2: FOUR with null: plan `total_credits` 162, and `{18, 18, 0, 0}`, the same plan as before this change.
- AC-3: FOUR with total 60 and `{"SSc": 15}`: the same plan as the planner gives for `{"SSc": 15, "TOTAL": 42}`, and shorter than AC-1.
- AC-4: null with `{"TOTAL": 40}` and CSE 121, MATH 124 counts 49 in total.
- AC-5: Total 30 with CSE 121, MATH 124, ENGL 131: ENGL 131 is still in `ignored_completed`, `from_listed_courses` is 9 and `other` is 21.
- AC-6: The schema has the property, its description, and the required list; `completed_credits` has its description.
- AC-7: The prompt has each rule in section 4. Removing or inverting any one fails a test. Robust to small rewording.

### Invalid input
- AC-8: Each error in section 2 gives `invalid_input` with the stated message content, and the planner isn't called.
- AC-9: The agents pass such an error back to Claude as a tool error, and the conversation continues.

### Edge cases
- AC-10: Total equal to `listed` works, with `other` 0; one less is an error. Total equal to `listed + areas` works; one less is an error.
- AC-11: 0 with no courses, and 400, work; -1 and 401 are errors.
- AC-12: Duplicates and other spellings (`cse121`, `CSE 121`) count once.
- AC-13: Infeasible results have `earned_credits` with `not_used_yet: null`. The lowest limits in `facts` use the total too.
- AC-14: While the plan still has free electives, `not_used_yet` is 0. Try the values just around the point where the last elective goes.
- AC-15: Over a range of totals and areas, the listed credits, other credits and plan credits together reach at least 180, and a higher total never gives a plan with more credits.

### Checked with the real Claude (by the orchestrator session, not automated)
- AC-16: 11 kinds of messages, 3 times each: the planner gets the right total and areas every time, "10 credits" with 18 credits of courses leads to a question instead of a plan, and answers mention unused credits only when there are some. Asking which areas a course outside our data counts toward is fine at any time.
- AC-17: The existing evaluation still meets every target.

## Out of scope
- Working out areas for courses that aren't in our data.
- UW's limits on transfer credits, and credits in progress.
- Changing the Plan tab.
- Reporting rounding (up to 4 credits, because free electives come in blocks of 5) or surplus credits within a named area.
