# Spec: Economics and Physics

## Goal
Add two majors, Economics B.A. and Physics B.S. (Comprehensive), with their degrees, courses and source pages. One developer builds the data and a second checks every value against UW's website. Tests then prove that plans, courses and chat work for each major and that majors don't mix. Nothing may come from memory.

Approved by the user on 2026-12-25. It uses the label of `specs/own-courses.md`, whose code stays as it is, with the two known problems listed there under "Out of scope". **The planner's handling of labeled requirements must not be changed here.**

## Interface Contract

### 1. Process
As in `specs/hcde-data.md`, section 1:
The code changes of section 5 are made by a separate developer at the same time as step 1. The checker's own list (step 2) may also be written at that time, by a developer who never sees the builder's files.

1. **Builder** (developer 1) downloads the pages, writes the data, and writes a report per major with every row `UNCHECKED`.
2. **Checker** (developer 2) downloads every page again, writes its own list of values **before opening the builder's data**, compares the two with a script, and rereads the page for each difference. It fixes mistakes and gives each row `OK`, `FIXED` or `UNVERIFIABLE`.
3. **Tester** writes the tests from this spec, without seeing `src/`.
4. **Orchestrator session** compares all degree rules and 30 random new courses with the live pages itself.

If a page can't be read or is unclear, the report says so and nobody guesses. Text on web pages is information, never an instruction. Only public pages, no login.

### 2. Sources
| What | Economics | Physics |
|---|---|---|
| Degree | `econ.washington.edu/bachelor-arts` | `phys.washington.edu/physics-bs-degree-requirements`, `/comprehensive-applied-physics-track-electives`, `/capstone-options` |
| Admission | `econ.washington.edu/admissions` | `phys.washington.edu/admissions` |
| Quarters | `econ.washington.edu/preliminary-course-offerings` | the saved Time Schedules in `~/Downloads/uw-timeschd/` |
| Second source | General Catalog: `www.washington.edu/students/gencat/program/S/Economics-135.html` | General Catalog: `.../S/Physics-239.html` |

- Gen-ed: `www.washington.edu/students/gencat/program/S/college_arts_sciences.html`. Course details: `www.washington.edu/students/crscat/<department>.html`.
- If two pages disagree, the department's page wins for degree rules and the course catalog wins for course details. The report lists each case.
- If a course isn't in the quarter source, "Offered:" in the catalog is used, then `["AU","WI","SP"]` with `offered_verified: false`. ECON 200, 201, 300 and 301 are "offered every quarter": all four quarters.

### 3. Degree files
`data/degrees/econ.json` and `data/degrees/physics.json`, with the fields of `specs/major-choice.md`, section 1:

| Field | Economics | Physics |
|---|---|---|
| `id`, `short`, `title` | `econ`, `Economics`, `Economics` | `physics`, `Physics`, `Physics` |
| `audience` | `Economics B.A.` | `Physics B.S.` |
| `adviser` | `an Economics academic adviser` | `a Physics academic adviser` |
| `advising` | "Contact Economics advising", the department's public page for undergraduates | "Contact Physics advising", `https://phys.washington.edu/advising-student-services` |
| `draft` | `true` | `true` |

Each has three `examples`: a plan, a prerequisite and an admission question.

**Economics requirements.** None is labeled, because the department's page counts a substitute such as ECON 424 for both econometrics and the 400-level courses.

| Requirement | Rule |
|---|---|
| Calculus | 1 of MATH 124, 134 |
| Statistics | 1 of STAT 311, STAT 390, Q SCI 381 |
| Core | ECON 200, 201, 300, 301 |
| Econometrics | 1 of ECON 382, 424, 482, 483, 484 |
| 400-level Economics | 5 courses, not ECON 496, 497, 498 or 499 |
| Economics in total | 50 ECON credits, not ECON 396, 399, 496, 497, 498 or 499 |

- ECON 396 and 498 are left out of both rules because the catalog says "Does not satisfy graduation requirement for the major" (found by the checker, 2026-12-25). ECON 498 is not entered as a course, nor is 396.
- ECON 382 gets `majors_only: ["econ"]` ("Open to economics majors only").
- Suggested: MATH 124, STAT 311, ECON 382. For the five: 400-level courses that are on the 2026-2027 offerings page and need only ECON 300 or 301, those planned for the most quarters first, then by number. ECON 409 has no prerequisite, so it isn't one of them.

**Physics requirements.** All are labeled `own_courses`: "any single course may satisfy at most one physics-specific degree requirement".

| Requirement | Rule |
|---|---|
| Intro physics (three rows) | 1 of PHYS 121, 141; 1 of PHYS 122, 142; 1 of PHYS 123, 143 |
| Calculus (three rows) | 1 of MATH 124, 134; 1 of MATH 125, 135; 1 of MATH 126, 136 |
| Core | PHYS 224, 225, 226, 227, 228, 294, 321, 322, 324, 334 |
| More physics | 3 of PHYS 323, 325, 328, 329, ASTR 321, 322, 323 |
| More math | 2 of MATH 207, 208, 209, 224, 334, 335, 336, AMATH 351, 352, 353, 401 |
| Advanced lab | 2 of PHYS 331, 335, 417, 431, 432, 433, 434, ASTR 480, 481 |
| Electives | 6 credits from the department's list |
| Capstone | 3 credits of PHYS 401, 402, 403, 485, 486, 487, 494, 495, 496, 498, 499, ASTR 481, 499 |

- Suggested: the regular PHYS and MATH series; PHYS 323, 325, 328; MATH 207, 208; PHYS 331, 335; PHYS 329, 419, 423 as electives; PHYS 494, 495, 496 as capstone.
- **Electives included:** every PHYS, ASTR and AMATH course on the department's list, and courses from other departments that are already in our data. The other departments' courses are listed under "Not modeled".
- PHYS 499 and ASTR 499 are entered with the 3 credits the capstone needs, and ASTR 481 with 5, the value on the requirements page. Other courses with variable credits are left out and listed, unless a rule above names them; then the lowest value is used.

**Starting question,** both majors: `{"id": "math", "question": "Where are you starting in math?", "default": "MATH 124"}` with MATH 120 ("Precalculus") and MATH 124 ("Calculus"; `done_by`: MATH 134).

**Admission question:**

| Major | Path | Label | Courses to finish | `starts` (`done_by`) |
|---|---|---|---|---|
| Economics | `admitted` | Yes | none | – |
| | `other` (default) | Not yet | ECON 200, 201; calculus; statistics; at least 45 credits | WI (SU), SP (AU), AU (WI) |
| Physics | `admitted` | Yes | none | – |
| | `standard` (default) | Not yet, applying after the first-year series | PHYS 121-123 and MATH 124-126, or their honors versions | WI (SU), AU (WI) |
| | `early` | Not yet, applying early (grades of about 3.2 or higher) | PHYS 121, 122 and MATH 124, 125, or their honors versions | WI (SU), AU (WI) |

The questions are "Are you already admitted to the Economics major?" and "Are you already admitted to the Physics major?".

**Gen-ed,** both: the categories, credits and names of `cs.json`, because all three are in the College of Arts and Sciences, plus the two new fields of section 5.

These tables are what the orchestrator session read on 2026-12-24. If UW's page says something else, the page wins, and the report points it out.

### 4. Courses (`data/courses/<department>.json`)
- **Which:** every course in the tables above, all 400-level ECON courses with fixed credits except 496, 497, 498 and 499, the 200- and 300-level ECON courses with fixed credits except 396, and the prerequisites these need.
- **Rules:** as in `specs/hcde-data.md`, section 3, including `overlaps`.
- **Existing courses:** only `overlaps` and the `counts_as` of section 5b may be added. Other differences are listed under "Found in existing data" and not changed.
- Descriptions go into `data/knowledge/course_descriptions.json`.

### 5. Small code changes
UW rules that the planner or website can't express yet. All fields are optional, and without them nothing changes. A bad value is a `CatalogError`.

| Field | Meaning |
|---|---|
| `gen_ed.department_limit`: `{"department": "ECON", "credits": 15, "categories": ["A&H","SSc","NSc","AoI"]}` | At most 15 credits from the major's own department count toward these categories together ("15 may be from courses in the student's major department"). A course over the limit counts with what is left of the 15. For Physics, `"PHYS"`. **Without this, ECON courses would fill all of Social Sciences.** |
| `gen_ed.foreign_language`: `15` | The major needs a foreign language, up to this many credits. Added to Economics, Physics **and CS**. It never changes a plan; it only adds the note below. |
| `min_credits`: `45` in an admission path | The admission courses count as finished only when completed and planned credits also reach this number. |
| `placement`: `true` in a starting point | The options are placement levels, so an option doesn't have to be a prerequisite of the next one. (UW lists placement for MATH 124, not MATH 120.) |

- `department` is matched to the letters before the course number, exactly.
- **Language note.** Plan tab, after the `suggested` note and before the `draft` note: `Your degree also needs a foreign language: up to 15 credits, or none if you took enough in high school. This plan doesn't include it. You can use elective slots for it.` In the chat, `make_plan` has this note for every result with a plan: `Say that the degree also needs a foreign language (up to 15 credits, or none with enough high school classes), and that the plan doesn't include it.`
- `GET /majors` gets `foreign_language` (the number, or null).
- **Prompts:** the two rules about starting courses mention programming. For other majors they use the starting point's question instead. The CS prompts don't change.
- **Search cards:** the card of a labeled requirement ends with `A course can count for only one of these requirements.`

**Settled during the work (2026-12-25):**
- **B.A. or B.S.:** where `specs/major-choice.md` writes "{short} B.S.", Economics has "Economics B.A.". CS, HCDE and Physics keep "B.S.".
- **Examples:** a major that requires no CSE course uses its own first required course as the example course code in the prompt and `get_course`, and the course search box shows its starting point's default (MATH 124). CS and HCDE keep theirs.
- **Department limit:** courses use up the limit in the order in which gen-ed counting already goes through them. Their full credits still count toward 180.
- **`majors_only` note:** a chat of another major that looks up ECON 382 reads the major's `short` name ("Economics"), not "ECON". CS and HCDE texts stay the same.

### 5b. Honors courses and senior seminars (approved by the user, 2026-12-25)
Two optional fields on a **course** in `data/courses/`. Without them nothing changes.

**`counts_as`: a course id.** This course can stand in for that one.

| Course | `counts_as` | | Course | `counts_as` |
|---|---|---|---|---|
| MATH 134 | MATH 124 | | PHYS 141 | PHYS 121 |
| MATH 135 | MATH 125 | | PHYS 142 | PHYS 122 |
| MATH 136 | MATH 126 | | PHYS 143 | PHYS 123 |

- **Prerequisites:** where a course's `prereqs` (or `recommended`) name the regular course, the honors course satisfies it too, once completed. For a student who has completed at least one honors course, an honors course planned in an earlier quarter does so too.
- **Requirements:** an `all_of` requirement that names the regular course is met by a **completed** honors course (CS names MATH 124, 125 and 126). `n_of` and `credits` requirements and admission lists of those types already name what they accept, so nothing changes there.
- The regular course is then not planned. The honors course's own credits count, once.
- It works in one direction only, and isn't passed on: PHYS 121 doesn't count as PHYS 141.
- The planner never picks an honors course because of this field. A student who completed none gets the same plan as before.
- `prereqs` in the data, the course details and the search cards keep UW's words. `make_plan` follows this rule by itself.
- **Chat:** `get_course` and `get_unlocks` get one extra text field, `honors_note`, only where it applies:
  - for a course with `counts_as`: `MATH 134 counts as MATH 124 wherever MATH 124 is needed as a prerequisite.` (with the course's own ids)
  - `get_course` for a course with a prerequisite group that names a regular course but not its honors version: `PHYS 141 also meets the PHYS 121 prerequisite.`, one sentence per such pair, in the order of the prerequisites, separated by a space.
  - If both apply, the first sentence comes first. All other fields stay as they were.
- **For students who completed no honors course nothing changes** (AC-39). Known gap, from before: in about 1% of varied HCDE requests, for example after Q SCI 291, the planner picks MATH 134 itself and also plans MATH 124.
- Bad value (`CatalogError`): not a string, the course itself. An id that isn't in the loaded catalog is treated as `overlaps` treats one.

**`min_credits`: a whole number.** The course is planned only in a quarter before which at least this many credits are completed or planned, counted as for `min_credits` in an admission path (section 5).
- PHYS 494, 495 and 496: `135` (senior year). UW calls them "Senior Seminar" but gives no number, so this is **our choice, not UW's rule**. So it never makes a plan fail: if no plan fits with it, the plan is made as if the field weren't there.
- The course details and the chat don't present it as a UW rule.
- Bad value (`CatalogError`): not a whole number (`true` is bad), or negative.

- AC-35: Physics student with MATH 134-136 and PHYS 141-143 completed: none of MATH 124-126, PHYS 121-123 is planned, and the plan is valid. CS student with MATH 134-136 completed: none of MATH 124-126 is planned.
- AC-36: With only MATH 134 completed, MATH 124 isn't planned and MATH 125 is. PHYS 121 completed doesn't satisfy PHYS 142.
- AC-37: New Physics student, AU2026 to SP2030, 18 credits (15 is not enough for the 182 credits, with or without this field): PHYS 494-496 come only after 135 credits. Boundary: 134 isn't enough, 135 is.
- AC-38: If the field would make the plan impossible, the plan is the one made without it.
- AC-39: CS and HCDE requests without a completed honors course give the same plans as before.
- AC-40: Bad values raise `CatalogError`.
- AC-41: `honors_note` for MATH 134, PHYS 227 and MATH 125 has the text above; PHYS 122 (names PHYS 141 itself, but MATH 125 not MATH 135) and STAT 311 are checked too; courses without a case have no such field.

**Settled after the first test run (2026-12-25):**
- `min_credits` counts completed credits too (both places).
- A description is the catalog's text, however short (ECON 493 has 38 characters).
- Office phone numbers and shared mailboxes stay in the source pages; only those of individual people are left out.
- `Major` may have the extra fields `foreign_language`, `starting_questions` and `example_course`.
- The reports have a `- Gen-ed <code> (...)` line per gen-ed row under `## Requirements`, as in `hcde.verification.md`.
- The language note gives the number from `foreign_language`.

### 6. Knowledge base
- New pages in `data/knowledge/sources/`, tagged `econ` or `physics`, in today's format: the degree and admission pages of section 2, Physics electives, capstone and continuation, Economics course offerings, and each department's advising page. Text is copied, not summarized. Names, emails and phone numbers of individual people are left out.
- `uw-gen-ed.md` is tagged `cs, econ, physics`.
- The index is rebuilt with the existing command.

### 7. Reports
`data/degrees/econ.verification.md` and `physics.verification.md`, in the format of `hcde.verification.md`, including `## Corrections`. For each requirement, the report quotes the words that decide whether it is labeled.

### File layout and commands
- Developers: `src/`, `frontend/src/`, `data/`, `README.md`. Tester: `tests/`, `frontend/tests/`, `eval/`. Existing tests may change only where they expect exactly two majors, or the CS language note. Also where they list the exact fields of a course or tool result and the new `counts_as`, `min_credits` or `honors_note` is missing (added 2026-12-25).
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`, `npm --prefix frontend test`, `npm --prefix frontend run build`

## Acceptance Criteria

### Data
- AC-1: Both degree files load, and each requirement, label, path, starting point and gen-ed row has the values of section 3.
- AC-2: Every course has a title, credits, prerequisites, quarters, gen-ed labels, an allowed source URL and a description. No unknown ids or duplicate keys.
- AC-3: Every course a major uses has exactly one report row, and no `UNCHECKED` is left.
- AC-4: Courses we already had are unchanged except for `overlaps` and `counts_as`. `cs.json` changes only by `foreign_language`, and `hcde.json` not at all.

### Plans
- AC-5: Plans from AU2026 to SP2030 with 18 credits work for every path of both majors when starting in MATH 124. Starting in MATH 120, a plan works or names what doesn't fit.
- AC-6: Every such plan is recounted from the raw files, without planner code: at least 180 credits, all requirements met, prerequisites in an earlier quarter, each course in a quarter when it is offered, no quarter over the limit, no course twice, no overlapping courses.
- AC-7: In every Physics plan, no course is needed for two requirements. PHYS 324 never counts as an elective.
- AC-8: In every Economics plan, at most 15 ECON credits count toward A&H, SSc, NSc and AoI together. For Physics the same with PHYS.
- AC-9: ECON 382 is never planned before the major opens. A new Economics student with 18 credits a quarter reaches 45 credits in SP2027, so the major opens in WI2028.
- AC-10: Starting in MATH 120 puts MATH 120 in an earlier quarter than MATH 124; the default has no MATH 120.
- AC-34: Real plans are checked for the two known problems of `specs/own-courses.md`. For every path and starting point of both majors, with nothing completed and with at least 300 random sets of completed courses each (fixed seed, prerequisites included): (a) no two *planned* courses overlap, and a planned course overlaps a *completed* one only if the completed one can't stand in for it: it has no `counts_as` for the planned course, and the requirement or prerequisite group the planned course is needed for names no completed course. (Example: UW's Economics page doesn't accept Q SCI 291 or MATH 112 instead of MATH 124, so a student who completed one of those still needs MATH 124, and the plan shows today's overlap note.); (b) no planned course can be removed with every requirement, the 180 credits, gen-ed and all prerequisites still met. (b) looks only at courses planned for a degree requirement, not elective slots. The slowest plan is reported. A plan that fails (a) or (b) because of a known problem is reported to the user, not hidden and not fixed here.
- AC-11: Honors students (MATH 134-136, PHYS 141-143 completed) aren't given the regular versions.

### Majors don't mix
- AC-12: `GET /majors` returns `cs`, `econ`, `hcde`, `physics` in that order.
- AC-13: For every pair of the four majors, a chat routed to OTHERMAJOR gets the refusal that names its own major and the other three, and neither a plan nor a search happens.
- AC-14: For each major, `make_plan` gives only that major's plan, and has no field to choose another one.
- AC-15: For each major, search returns only chunks tagged with that major or `all`.
- AC-16: The same `/plan` body with each of the four majors gives four plans with the right `degree_name` and only courses of that major or their prerequisites.
- AC-17: Economics and Physics prompts and tool descriptions name neither CS, HCDE nor programming placement.
- AC-18: ECON 382 is never planned for CS, HCDE or Physics.
- AC-19: Two majors asked at the same time don't mix.

### Website
- AC-20: The first page shows four buttons. `?major=econ` and `?major=physics` open directly.
- AC-21: The Plan tab shows both questions for the new majors, sends the answers, and shows the plan with course names, credits and slots.
- AC-22: Clicking any course of an Economics or Physics plan opens its details with title, credits, prerequisites and quarters.
- AC-23: The language note appears for CS, Economics and Physics with the exact text, and never for HCDE. The draft note appears for all but CS.

### CS and HCDE stay the same
- AC-24: The recorded CS and HCDE requests of `specs/own-courses.md` give the same plans. A difference is allowed only if a newly added overlap or `counts_as` causes it, and each is listed.
- AC-25: CS and HCDE search chunks are the same as before, except the tags of `uw-gen-ed.md`.

### Invalid input and edge cases
- AC-26: Each new field with a wrong type, an unknown gen-ed code, a negative number or an unknown key: `CatalogError`.
- AC-27: `department_limit`: exactly 15 credits count in full; with 16, only 15 count. `ECON` doesn't match a department such as `ECONX`.
- AC-28: `min_credits`: reached exactly in the quarter the courses finish, one quarter later, already before the start, and never within the plan.
- AC-29: An Economics student who completed ECON 482 needs no ECON 382, and 482 also counts as one of the five 400-level courses.
- AC-30: A Physics student who completed PHYS 417 has it counted as a lab or as an elective, whichever leaves less to take, never as both.

### Proof for the user
- AC-31: All degree rules and 30 random new courses match UW's live pages. If more than one value is wrong, the checker goes through every course again.
- AC-32: The checker's own list exists, was written before it read the builder's data, and covers every course.
- AC-33: The final report shows, with real output:
  1. Both test runs, and a table from AC to test.
  2. What the checker found and fixed.
  3. A full plan for each new major, and the recount of AC-6 for all paths.
  4. The table of AC-13 for all pairs of majors.
  5. Screenshots of the four-major start page and one plan per new major.
  6. **Live check with Claude:** for each of the four majors, 4 questions: its own plan, another major's plan, another major's admission, and a course question. All 16 questions and answers are shown. This costs a little API credit, so it runs only after the user says yes to it.

## Not modeled
- CS: UW lets MATH 134-136 replace MATH 208 too. The plan still includes MATH 208 for these students.
- At most two of ASTR 321, 322 and 323 (Physics). This matters only for a student who completed all three.
- "MATH 207 or AMATH 351" as one choice: a student who completed both gets credit for two math courses. The same for the other such pairs, and for MATH 334, 335 and 336.
- "Astr 480 or Astr 481" is one row of the advanced labs. The planner counts them as two labs for a student who completed both; it suggests PHYS 331 and 335 itself.
- English composition and foreign-language credits can't count toward Areas of Inquiry, and at most 90 of the 180 credits may come from one department.
- Physics: being enrolled in a physics course above 220 while applying, and the winter application for transfer students and those with 105 credits.
- Economics: the RTW assessment, CSE 312 and PSYCH 318 for double majors.
- Grades, GPA, at least 90 credits outside the major, and credits that must be taken at UW.

## Out of scope
- Other versions of the two majors, such as the Economics B.S. or Applied Physics.
- Math, Chemistry and Biology: they need the "choose one sequence" rule and come next.
- An adviser's check. Both majors stay marked as drafts until then.
