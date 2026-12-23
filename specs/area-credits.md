# Spec: Gen-ed credits that may already be in the listed courses

## Goal
A student who lists courses and also says "10 credits in natural sciences" may mean credits from those courses or extra ones. Claude should tell these apart, so that credits aren't counted twice and it only asks when the message is really unclear.

## Interface Contract
Python, `advisor.agent.AGENT_SYSTEM_PROMPT` (a string; also part of `ADVISOR_PROMPT` and `WRITE_PROMPT`, which don't change otherwise). Only this prompt changes. The tools, planner, API, website and `eval/` don't change. No side effects, no new dependencies.

### Rules to add, next to the other credit rules
1. completed_credits holds only credits that are not from the courses in completed.
2. Extra: when the student says the area credits are extra (another, additional, more, on top of, besides), or none of the listed courses could be in that area, or they are answering your question about unused credits, pass them in completed_credits.
3. Already included: when the student says they are from the listed courses, or are part "of the credits" and a listed course could be in that area, don't pass them.
4. Unclear: when it could be either, and the total leaves room for both, or there is no total, don't call make_plan. Reply with ASK and one short question: are those credits from the listed courses, or extra?
5. No room: when it could be either, but the total has no room for them on top of the listed courses, they are already included. Don't pass them, and don't ask. If make_plan rejects the total because of the area credits, and the student didn't say they were extra, call it again once without those area credits and with the same total, and don't mention the rejected call in the reply.
6. When area credits were treated as already included, say so in one short sentence, so that the student can correct it.

### Existing rule that changes
"If make_plan says that the total is lower than the listed courses, don't guess: ... Don't call it again with other numbers." stays, with rule 5 as its only exception. It still applies when the student said the credits are extra, and when the total is lower than the listed courses alone.

Every other sentence of the prompt stays as it is.

### File layout and commands
- Developer: `src/advisor/agent/__init__.py`. Tester: `tests/credits/`.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`

## Acceptance Criteria
### Correct behavior
- AC-1: The prompt has each of rules 1 to 6. Removing or inverting any one fails a test. Robust to small rewording.
- AC-2: Every rule in section 4 of `specs/total-credits.md` is still there, with the exception above.

### Invalid input
- AC-3: Total 28 with CSE 121, CSE 122, MATH 124, MATH 125, PHYS 121, CHEM 142 and `{"NSc": 10}` is still `invalid_input` with 28 and 38 in the message; the same call without the area works. (Existing behaviour that rule 5 relies on.)

### Edge cases
- AC-4: With those courses, total 38 and `{"NSc": 10}` works; 37 is `invalid_input`.
- AC-5: `ADVISOR_PROMPT` and `WRITE_PROMPT` both contain the new rules.

### Checked with the real Claude (by the orchestrator session, not automated)
- AC-6: 10 wordings, 3 times each: "of the credits", "another 10", unclear with and without room in the total, unclear without a total, both answers to the question, and an area none of the courses are in. The planner gets the right total and areas, and Claude asks only in the unclear cases.
- AC-7: The total-credits messages that name an area or a total still work.

## Out of scope
- Area credits that are partly from the listed courses and partly extra.
- Changing how the planner counts.
