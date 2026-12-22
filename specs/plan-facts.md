# Spec: plan-facts

## Goal
The `make_plan` tool works out the facts Claude used to guess (when named courses end, the lowest credit limit that works), so its plan answers are correct. This also covers trying heavier quarters and summers together.

This spec replaces, in `specs/starting-course.md`, the four "When a plan doesn't fit" bullets and AC-25. In `specs/advisor-tools.md` AC-7 and AC-8, "equal to the `/plan` body" now means equal after removing `facts`.

## Interface Contract
Python 3.12, installed package `advisor`. No new dependencies.

### 1. Tool result (`advisor.tools.Toolbox.run("make_plan", input)`)
Every `ok=True` result, feasible or not, gains one top-level key, `facts`. All other keys and values are unchanged, and so are the tool's input schema properties and defaults. `ok=False` results are unchanged and have no `facts`.

`facts` has exactly these keys:
- `credit_limit`: int. The `max_credits` used, including the default.
- `include_summer`: bool. The value used, including the default.
- `lowest_credit_limit`: `{"without_summer": int | null, "with_summer": int | null}`. Each is the smallest `max_credits` in 1..20 for which the planner finds a plan with `include_summer` false or true respectively, all other inputs being the same. It is `null` if none works, or if the planner rejects that variant (such as a summer start without summer). It doesn't depend on the `max_credits` or `include_summer` passed.
- `last_course_quarter`: str | null. The term of the latest quarter in `plan` that has at least one entry in `courses`. `null` if there is none or the plan isn't feasible.
- `last_quarter`: str | null. The term of the latest quarter in `plan` that has at least one course or slot. `null` if there is none or the plan isn't feasible.
- `heaviest_quarter_credits`: int | null. The largest `credits` of any quarter in `plan`; `0` for a feasible plan with no quarters; `null` if not feasible.
- `summer_quarters`: list of str. The SU terms in `plan` that have at least one course or slot, in order. `[]` if none or not feasible.

Guarantees: deterministic, JSON-serializable, inputs not mutated, no files or network. On the real catalog a call takes under 1 second.

The tool description of `make_plan` also mentions `facts` and the lowest credit limit.

`advisor.planner.make_plan`, `POST /plan` and the website do not change: `/plan` has no `facts`.

### 2. Agent (`advisor.agent.AGENT_SYSTEM_PROMPT`)
The prompt changes; the agent loop doesn't. All rules unrelated to plans that don't fit stay. The rules for plans tell Claude:
- When `make_plan` returns `feasible: false`, read `facts.lowest_credit_limit` and call `make_plan` again for the options that work and that the student hasn't ruled out, before answering:
  - without summer, at the `without_summer` limit;
  - with summer, at the original credit limit if `with_summer` is at or below it, otherwise at the `with_summer` limit (heavier quarters and summers together).
- Never exceed or override a credit limit or summer preference the student stated.
- Don't build a plan above 18 credits unless the student agreed to it. If an option needs 19 or 20, say how many credits it needs instead.
- Offer every option that worked, with its credit limit. Say something is the only way, the lowest limit, or impossible only if `facts` shows it.
- Take statements about when named courses end, when the plan ends, the heaviest quarter and the summers used from `facts`, not from its own reading of the list. The slots left after `last_course_quarter` are still required for the degree, so don't say the requirements are finished then.

### File layout and test command
- Developer: `src/advisor/tools/toolbox.py`, `src/advisor/agent/__init__.py`.
- Tester: `tests/plan_facts/` (new), and updates to existing files in `tests/` that this spec makes outdated.
- Test command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`

## Acceptance Criteria
Unless stated, ACs use the real catalog through `Toolbox().run("make_plan", ...)`.

### Correct behavior
- AC-1: `{"start": "AU2026", "graduate_by": "SP2030"}` (default CSE 121) is infeasible with `facts` equal to `{"credit_limit": 15, "include_summer": false, "lowest_credit_limit": {"without_summer": 17, "with_summer": 15}, "last_course_quarter": null, "last_quarter": null, "heaviest_quarter_credits": null, "summer_quarters": []}`.
- AC-2: The same with `include_summer: true` is feasible, with `last_course_quarter` `"AU2028"`, `last_quarter` `"AU2029"`, `heaviest_quarter_credits` 15, `summer_quarters` `["SU2027","SU2028","SU2029"]`, and the same `lowest_credit_limit` as AC-1.
- AC-3: Starting at CSE 123, `lowest_credit_limit` is `{"without_summer": 18, "with_summer": 15}`.
- AC-4: `lowest_credit_limit` agrees with brute force over `advisor.planner.make_plan` for 1..20 and both summer values, for several windows, starting points and completed lists, on the real catalog and a small one. It is the same whatever `max_credits` and `include_summer` are passed.
- AC-5: On feasible results, the other facts agree with values recomputed from the returned `plan`.
- AC-6: Removing `facts` from the tool result gives exactly the `/plan` 200 body for the same input. `/plan` has no `facts`.
- AC-7: The `make_plan` description contains `facts` and "lowest credit limit" (case-insensitive). Its schema properties are unchanged.
- AC-8: `AGENT_SYSTEM_PROMPT` contains `lowest_credit_limit`, `without_summer`, `with_summer`, `last_course_quarter`, `18` and `facts`. It has an instruction for infeasible plans, one to respect limits the student stated, and one against claiming "only" or "impossible" without support. The rules on starting points, REFUSE, ASK and citations stay. The check is robust to wording.

### Invalid input
- AC-9: Every input that gave `invalid_input` before still does, with content exactly `{"error", "message"}`.

### Edge cases
- AC-10: A window too short for any limit (AU2026 to AU2028) gives `null` for both limits and never raises.
- AC-11: AU2026 to SP2029 (default start) gives `{"without_summer": null, "with_summer": 19}`.
- AC-12: A summer start (SU2026 to SP2030, `include_summer: true`) gives `without_summer: null` and `with_summer: 14`.
- AC-13: When everything is completed so the plan is feasible with no quarters (small catalog), `last_course_quarter` and `last_quarter` are `null`, `heaviest_quarter_credits` is 0, `summer_quarters` is `[]`, and both lowest limits are 1.
- AC-14: A window of more than 24 quarters with summer, but not without, gives `with_summer: null` and an integer or `null` for `without_summer`, and doesn't raise.
- AC-15: `max_credits` 1 and 20 both return `facts` with `credit_limit` 1 and 20.
- AC-16: Equal calls return equal results, the input is unchanged, and changing a returned result doesn't affect later calls.
- AC-17: `Agent` with a scripted client passes `facts` to Claude in the `make_plan` tool result text.

## Out of scope
- `facts` in `/plan` or on the website.
- Suggesting later graduation dates or different starting courses.
- Checking Claude's sentences automatically.
