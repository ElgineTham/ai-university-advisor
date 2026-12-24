# Spec: Planner rules for more majors

## Goal
Teach the planner four rules that majors other than CS need: overlapping courses, admission to the major, gen-ed rules for each major, and suggested courses. All four are code and data, not prompt rules. HCDE itself and the major button come later. CS plans stay the same, except where a student's courses overlap.

## Interface Contract
Python, no new dependencies. All new data fields are optional; a catalog without them behaves exactly as today. A bad value in any of them is a `CatalogError` that names the course, requirement or field.

### 1. Overlapping courses
**Data:** a course may have `"overlaps": [course ids]`: courses that UW doesn't give credit for together with this one. Ids must be known, unique and not the course itself. It works both ways, even if only one of the two lists the other. It isn't passed on: if A overlaps B and B overlaps C, A and C don't overlap.

**Planner:**
- When there is a choice (`n_of`, `credits`, or a prerequisite group), it doesn't pick a course that overlaps with a completed or already picked one, unless nothing else is left. A prerequisite group takes its first course that doesn't overlap, else its first course.
- A course that is required by name (`all_of`, starting points) is still planned.
- Credits count once. Go through the completed courses (most credits first, then by id), then the planned ones in the order they were picked, and skip each one that overlaps with one already counted. This applies to the degree total and to gen-ed. For an `n_of` or `credits` requirement, the same is done within that requirement's own list. A course picked because nothing else was left does count toward that requirement, and a requirement with no courses left to pick is treated as met.
- `Plan.overlaps` is a tuple of `(course, other)`: `course` was skipped in the degree total because of `other`, the first counted course it overlaps with.

### 2. Admission to the major
**Data:**
- `degree.id`: a non-empty string, such as `"hcde"`.
- A course may have `"majors_only": [degree ids]`. Only students admitted to one of those majors may take it. A degree without that id never plans it, and naming it in that degree's requirements is a `CatalogError`. When there is a choice, a course that can't be taken without such a course (directly or through its other prerequisites) is picked only if nothing else is left.
- `degree.admission`: `{"question": str, "default": path id, "paths": [...]}`, with at least two paths. A path is `{"id", "label"}` for a student who is already admitted, or also has:
  - `"requirements"`: a list in the format of `degree.requirements`: the courses to finish before applying. May be empty. Naming a `majors_only` course here is a `CatalogError`, because the student isn't admitted yet.
  - `"gen_ed"`: a list of gen-ed codes whose slots must also be finished. Optional.
  - `"starts"`: a non-empty list of `{"starts": term, "done_by": term}`: the term in which admitted students begin, and the last term that counts for the application, which is its latest occurrence before that start.

**Planner:** `make_plan(..., admission: str | None = None)` takes a path id. None means the default path. An unknown id, or an id for a degree without `admission`, is an `InputError`.
- *Already admitted path*, or a completed `majors_only` course of this degree: no waiting.
- *Other paths:*
  - The path's requirements are picked after the starting points and before the degree's own, and count toward both.
  - For the path's courses and their prerequisites, a prerequisite group never takes a `majors_only` course if it has another one.
  - Until they are finished, each quarter takes these courses and their prerequisites first, then the slots of the path's `gen_ed`, then everything else.
  - Once they are finished, in quarter F, the major opens in the earliest quarter that begins after F and after the plan's start, is in `starts`, and has a `done_by` quarter not before F. If they were already finished at the start, only "after the plan's start" applies.
  - `majors_only` courses are planned from that quarter on. If they don't fit any more, the plan is infeasible as today.
- `Plan.admission` is None for a degree without `admission`, else `{"path": id, "assumed": bool, "opens": quarter or None}`. `assumed` is true if no path was given and the default was used. `opens` is None if there is no waiting, or if the courses aren't finished in the plan.

Example (HCDE, start AU2026):

| Path | Finish the admission courses by | Admission courses finished in | HCDE 302 from |
|---|---|---|---|
| Engineering Undeclared | Spring | SP2027 | AU2027 |
| Other UW student | Winter (deadline April 5) | WI2027 | AU2027 |
| Other UW student | Winter | SP2027 | AU2028 |

### 3. Gen-ed rules for each major
**Data,** in `gen_ed`:
- `"can_count_twice": [codes]`. If it's missing, gen-ed works as today. If it's present, even when empty:
  - a course counts toward **every** category in the list that it is labelled with;
  - a course that isn't in any of the degree's requirements also counts toward one other category, chosen as today;
  - a course that is in one of the degree's requirements counts toward no other category.
- A category may have `"accepts": [codes]`: the labels that count toward it, instead of its own code.
- A category's `credits` may be 0: the label exists, but nothing is needed.

### 4. Suggested courses
**Data:** an `n_of` or `credits` requirement, also in an admission path, may have `"suggested": [course ids]`, each in its own `courses`.

**Planner:** picks the suggested courses first, in their order, then the others as today. Completed courses always count first, and overlapping courses stay last. `Plan.suggested` is a tuple of the planned courses that were picked from a `suggested` list, in the order picked.

### 5. Results
- `Plan.to_dict()` gets `"overlaps"` (list of `{"course", "with"}`), `"admission"` and `"suggested"`, each only if it isn't empty or None.
- `POST /plan` accepts an optional `admission` (string or null).
- **`make_plan` tool:** for a degree with `admission`, the tool has a required field `admission`: one of the path ids, or null if the student hasn't said. The description gives the question and each path's label. For null, the tool returns only `ask_student`: the question followed by the labels. For other degrees, the tool's schema doesn't change.
- **Tool `notes`** (instructions to Claude), one for each that applies:
  - overlap, for `{"course": X, "with": Y}`, exactly:
    - X isn't in the plan's quarters (both were completed): `Say that X and Y overlap, that UW doesn't give full credit for both, and that the plan counts only one.`
    - X is in the plan's quarters: `Say that X and Y overlap, that UW doesn't give full credit for both, and to check with an adviser whether they need X.`
  - admission: the plan assumes the student is admitted for `opens`, which is the earliest possible and not guaranteed;
  - suggested: these courses are suggestions, and others count too.
- **`get_course` tool:** each of these only if it applies:
  - `"overlaps"`: sorted and in both directions.
  - `"credit_note"`, if there are overlaps: `UW doesn't give full credit for both this course and A.` With several, the last two are joined by "or": `... this course and A, B or C.`
  - `"majors_only"`: the ids from the data, and `"majors_note"`: `Only students admitted to HCDE can take this course.` The ids are in capitals, and several are joined by "or".
- The prompts, `GET /courses` and `GET /courses/{id}` don't change.

- **Plan tab:** under a plan that fits, one note (`<p className="note">`, like the one for ignored courses) for each entry of `plan.overlaps`, in order. Nothing is shown when the field is missing or empty, and the CSV doesn't change. The text is, for `{"course": X, "with": Y}`:
  - X isn't in the plan's quarters (both were completed): `X and Y overlap. UW doesn't give full credit for both, so we counted only one.`
  - X is in the plan's quarters: `X overlaps with Y. UW doesn't give full credit for both, so check with an adviser whether you need both.`

- The credit rules of `credit-logic-in-code.md` and `total-credits.md` also count overlapping courses once. When a plan doesn't fit, the notes cover the plans in `options`, and each note is given once.

### 6. CS data
`overlaps` is added on both courses of these 20 pairs, from UW's course catalog ("Course overlaps with", or the same course offered jointly under two names). Nothing else in `data/` changes.
- Overlaps: MATH 126/136; PHYS 121/141; PHYS 122/142; CHEM 142/143; CHEM 142/145; CHEM 143/145; CSE 121/142; CSE 122/143; CSE 123/143; CSE 344/414; CSE 369/E E 271.
- Joint: MATH 394/STAT 394; CSE 469/E E 469; CSE 474/E E 474; and each pair of BIOEN 423, CHEM E 476, CSE 486 and E E 423.

### File layout and commands
- Developer: `src/advisor/`, `data/courses/`, `frontend/src/`. Tester: `tests/`, `frontend/tests/`. No changes to `eval/`.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`, `npm --prefix frontend test`, `npm --prefix frontend run build`

## Acceptance Criteria
### Correct behavior
- AC-1: With a choice between overlapping courses, a plan has only one of them, whichever of the two lists the other.
- AC-2: Two completed courses that overlap count once in the total, in gen-ed and in a requirement, and `overlaps` names them.
- AC-3: The three rows of the example table give those quarters, on a small made-up major.
- AC-4: A major with a start in every quarter opens in the next quarter that its `done_by` allows, not in the next autumn.
- AC-5: An admitted student gets `majors_only` courses from the first quarter in which they are offered and their prerequisites are done.
- AC-6: Admission courses, their prerequisites and their gen-ed slots come before other courses until they are finished.
- AC-7: With `can_count_twice: ["W", "DIV"]`, a required course labelled W counts toward W; one labelled A&H doesn't count toward A&H; one labelled SSc and DIV counts only toward DIV; an A&H course outside the requirements counts toward A&H.
- AC-8: A category with `accepts: ["A&H", "SSc"]` takes courses with those labels and no others.
- AC-9: Suggested courses are picked first and in order; a completed course that isn't suggested reduces how many are picked.
- AC-10: The tool asks for the admission path when it is null, and gives each note of section 5 exactly when it applies.
- AC-11: `POST /plan` without `admission` uses the default and says `assumed: true`.

- AC-25: The Plan tab shows both kinds of overlap note with the exact text, several in order, and none without overlaps.

### Invalid input
- AC-12: Each bad value of the new fields raises `CatalogError`: wrong type, unknown or repeated id, a course that overlaps itself, a `suggested` course outside its requirement, a `default` that isn't a path, an unknown term or gen-ed code, a required course limited to other majors.
- AC-13: An unknown `admission` is an `InputError` in the planner, 422 in the API and `invalid_input` in the tool.

### Edge cases
- AC-14: One course overlaps two that don't overlap each other (CSE 143 with CSE 122 and 123): both of the two can be in a plan.
- AC-15: A course required by name that overlaps with a completed one is planned, is in `overlaps`, and the degree total still reaches what is needed without its credits.
- AC-16: Everything left to pick overlaps: planning ends, and the requirement counts as met.
- AC-17: Admission finished before the start, exactly in the `done_by` quarter, and one quarter later; a start in each term; with and without summer.
- AC-18: Admission courses that can't be finished before graduation: infeasible, with the `majors_only` courses in `unscheduled`.
- AC-19: Same input, same plan.

### CS stays the same
- AC-26: Path course PRE 1 needs [MAJ 2 (`majors_only`) or GEN 2]: the plan takes GEN 2, PRE 1, then the major. A choice between X 1, which needs another major's course, and Y 1, which needs P 1, takes P 1 and Y 1, also with `credits` and `suggested`.
- AC-20: A plan request where no two completed or planned courses overlap gives exactly the same result as before, in the planner, the API and the tool.
- AC-21: The CS data without `overlaps` equals the data before this change, and `overlaps` has exactly the 20 pairs.
- AC-22: Existing tests pass. Only tests that expect an exact copy of the CS data or of `get_course` may be adjusted for `overlaps`. The case in `tests/planner/test_planner.py` that rejects a gen-ed category with 0 credits is removed, because section 3 now allows 0.

### Checked by the orchestrator session
- AC-23: The 6,523 recorded answers of the current version are compared with the new one. Every difference comes from an overlap and is listed by kind.
- AC-24: The rough HCDE draft, with these rules, gives a plan for each of the three paths without overlapping courses, with HCDE 302 no earlier than allowed.

## Out of scope
- UW's exact limits for partly overlapping courses, such as at most 6 credits for CHEM 142 and CHEM 145 together. The planner counts only one of them, which can be a credit too low.
- An admission path's `gen_ed` waits for slots only, not for a planned course that has that label. The degree file should name such a course in the path's `requirements`.
- A completed course that overlaps with a prerequisite of a planned one: the prerequisite is still planned, with the overlap note (MATH 124 for a student with only MATH 134).
- HCDE's data, the major button, and the admission question and the suggested-course note on the Plan tab.
- Students asking for certain courses ("I want CSE 446"), grades, GPA and the chance of being admitted.
- Transfer students, and Engineering's conditional placement.
- Credit that depends on the order of courses, such as CSE 160 after CSE 123.
- A course on the lists of two major requirements that may count for only one. Degree files handle this with totals.
