# Spec: Plan tables and credit questions straight from code

## Goal
Today Claude retypes the planner's table and repeats the credit questions that our code already wrote. The code should produce both, so that answers finish sooner, cost less, and a course can't be copied wrong.

## Interface Contract
Python. Only the orchestrator path changes (`Orchestrator`, `AdvisorAgent`), which is what the website uses. The planner, the toolbox, `AGENT_SYSTEM_PROMPT`, `ROUTE_PROMPT`, the older `Agent` class, `/plan`, the event types, the website and `eval/` don't change. No new dependencies.

### 1. `advisor.plan_table.plan_table(plan: dict, n: int) -> str`
New module. `plan` is a plan dict as `make_plan` returns it, `n` the source number (1 or more). Returns a Markdown table without leading or trailing newlines:

    | Quarter | Courses | Credits |
    |---|---|---|
    | Autumn 2026 | CSE 122, MATH 124, MATH 208, 1 English Composition (C) course | 18 |
    | Winter 2030 | 3 free electives | 15 |
    | **Total** | | **176** [1] |

- One row per quarter that has courses or slots, in plan order; the others are left out.
- Quarters in full: Autumn, Winter, Spring, Summer and the year.
- Courses first, in plan order, then slots grouped by requirement in order of first appearance: `1 {name} ({code}) course`, `2 {name} ({code}) courses`, `1 free elective`, `2 free electives`.
- Names: English Composition (C), Reasoning (RSN), Writing (W), Arts and Humanities (A&H), Social Sciences (SSc), Natural Sciences (NSc), Areas of Inquiry (AoI), Diversity (DIV). An unknown code is shown as it is: `1 XYZ course`.
- The total is `plan["total_credits"]`. A plan with no rows gives only the header and the total.
- Pure function: the input isn't changed.

### 2. Markers
Before the writing call, the orchestrator collects every plan in the findings, in source order: a result's own `plan`, then the non-null plans in its `options`. They get the markers `{{PLAN_1}}`, `{{PLAN_2}}`, and so on. If there are any, this is added to the end of the `<tool_results>` block:

    Plan tables you can insert:
    {{PLAN_1}}: from [1], up to 18 credits per quarter, without summer quarters

using the plan's credit limit, and "with summer quarters" where that applies. The full results stay in the message, because Claude needs them to explain the plan.

`WRITE_PROMPT` (not `AGENT_SYSTEM_PROMPT`) also says:
- When the student asks for a plan, changes one, or you offer an option that has a plan, put its marker, such as {{PLAN_1}}, alone on its own line where the table belongs. It is replaced with the finished table. If they only ask something about a plan, answer without the marker.
- Never write a plan out quarter by quarter yourself, even if earlier replies in the conversation contain a table.

### 3. Replacing markers
- A known marker becomes its `plan_table`, with a blank line before and after it. The table counts as cited text, with the source it came from.
- Each marker is used once. A repeated or unknown marker is removed.
- Streaming: text that could be the start of a marker is held back until that is clear. A marker, or part of one, is never sent. The table arrives in one `delta`.
- Before the first valid source or table, nothing is sent, as today.
- The deltas put together equal the final `answer` apart from leading and trailing whitespace. `answer` contains the tables; `raw` is what Claude wrote, with markers. `citations` include the sources cited in tables.
- Replies that start with ASK, CHAT, REFUSE or OFFTOPIC behave as today; markers in them are removed.

### 4. Credit questions
When, after a round of tools, every successful tool call so far in this turn was `make_plan` and returned the same `ask_student` text:
- `AdvisorAgent.gather` makes no further Claude call, and its `Findings` has a new field `ask_student: str | None = None` with that text.
- The orchestrator makes no writing call and sends no `write` status. It sends `done` with status `clarify`, `answer` exactly that text, `refusal_reason` null, no citations, `raw` null, and the sources and tool calls as usual.
Failed `make_plan` calls before it don't matter. If any other tool was called in this turn, or the texts differ, or one result had a plan, everything works as today and Claude writes the reply.
The student's answer to the question goes to Claude with the history, as today.

### File layout and commands
- Developer: `src/advisor/plan_table.py` (new), `src/advisor/orchestrator.py`, `src/advisor/advisor_agent.py`. Tester: `tests/direct/` (new), and updates to `tests/orchestrator/` only where this spec changes the behaviour.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q` and `npm --prefix frontend test`

## Acceptance Criteria
With fake Claude clients, unless stated.

### Correct behavior
- AC-1: `plan_table` gives the exact rows above for CSE 121 completed, AU2026 to SP2030, `max_credits` 18.
- AC-2: For many real plans, reading the table back gives the same quarters, courses, slot counts and credits as the plan.
- AC-3: A reply with `{{PLAN_1}}` arrives with the table in its place, in both `stream` and `ask`, and the source is in `citations`.
- AC-4: A result that doesn't fit and has two options gives two markers with the right limits and summer wording, and each marker becomes its own table.
- AC-5: "28 credits total" with 28 credits of courses and 10 in social sciences: exactly two Claude calls (route, advisor), then `clarify` with the exact question.
- AC-6: `WRITE_PROMPT` has both rules from section 2 (removing or inverting one fails a test); `AGENT_SYSTEM_PROMPT` and `ROUTE_PROMPT` are unchanged.

### Invalid input and errors
- AC-7: Unknown markers (`{{PLAN_9}}`, `{{PLAN_0}}`, `{{PLAN_x}}`) and repeated ones are removed, with no error.
- AC-8: If the writing call fails or is cut off, the error is the same as today, also after a table was sent.
- AC-9: `ask_student` together with another tool, in the same or an earlier round, with a different question, or with a plan: Claude writes the reply.

### Edge cases
- AC-10: A marker split at every possible position across deltas, at the start and end of the reply, two in a row, and inside a line. Ordinary text with `{` or `{{` arrives unchanged.
- AC-11: A reply that is only a marker is `answered`.
- AC-12: Plans with empty quarters, summers, one course, no courses, and requirement codes we don't know.
- AC-13: Results without a plan add no marker text, and the request to Claude is then the same as today apart from the two rules.
- AC-14: A failed `make_plan` call followed by one with `ask_student` sends the question directly.
- AC-15: The website shows the table and the direct question correctly, with no change to its code.

### Checked with the real Claude (by the orchestrator session, not automated)
- AC-16: The 28 kinds of messages from before, twice each, before and after: same correct credits; every request for a plan shows a table; no table written by Claude itself, also in follow-ups; time to first words, total time and cost.
- AC-17: Follow-ups: "what if I take summers?" shows a new table; "which quarter is CSE 332 in?" answers without one.
- AC-18: Two requests in one message, such as a plan with credits that don't add up and "what does CSE 332 unlock?": not worse than before.
- AC-19: The 70-question evaluation still meets every target.

## Out of scope
- Skipping the "DONE" step for normal plans, readable names in the planner's results, moving more rules into notes, splitting the prompt.
- Claude's own questions, such as a missing graduation quarter.
- A styled plan table or buttons in the chat.
