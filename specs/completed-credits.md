# Spec: No double counting of completed courses

## Goal
Stop Claude from telling the planner about the same credits twice: once as completed courses and again as gen-ed credits. That makes a plan too short to reach 180 credits.

## Interface Contract
- Python, `advisor.tools.Toolbox.schemas()`: the `description` of the `make_plan` tool gains this text, right after "credits already earned per gen-ed category.": "Don't include credits from courses already listed in completed: the planner counts those automatically."
- Nothing else in the schemas, tool results, planner, prompt or website changes. No errors or side effects are added.
- Test command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`
- File layout: developer `src/advisor/tools/`; tester `tests/tools/` (or the existing tools test folder).

## Acceptance Criteria
### Correct behavior
- AC-1: The `make_plan` description says not to include credits from courses listed in completed, and that the planner counts them automatically. Removing or inverting the sentence fails a test; the check is robust to small rewording.
- AC-2: The statement is true. On the real UW catalog, AU2026 to SP2030, `max_credits` 18: `completed=["PHYS 121","MATH 124"]` with no `completed_credits` gives a plan with `total_credits` 170, and its free-standing `NSc` slots number the same as with `completed=[]` or fewer.
### Invalid input
- AC-3: Existing validation of `completed_credits` is unchanged.
### Edge cases
- AC-4: Credits from elsewhere still count: the same call plus `completed_credits={"SSc": 20}` gives 150.

## Out of scope
- Detecting or correcting double counting inside the planner or API.
- Telling Claude how to pass credits that aren't tied to a gen-ed category.
