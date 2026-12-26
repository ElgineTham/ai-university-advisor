# Spec: Mathematics, Chemistry and Biology

## Goal
Add three majors, Mathematics B.A. (Standard), Chemistry B.S. (not ACS-certified) and Biology B.S. (for students applying in Autumn 2026 or later). They need one new rule: "choose one whole sequence". Two developers read UW's website separately, and tests prove plans, courses and chat for every major. Nothing may come from memory.

Design approved by the user on 2026-12-25: the sequence rule, a chemistry question for Biology (default: the full set), and as many tests as the edge cases need.

## Interface Contract

### 1. The `sequence` requirement (`degree.requirements` and admission paths)
```json
{"name": "Chemistry", "type": "sequence", "id": "chemistry", "own_courses": true,
 "question": "Which chemistry sequence do you want?",
 "choices": [{"id": "full", "label": "..."}, {"id": "short", "label": "..."}],
 "options": [
   {"id": "full-regular", "choice": "full", "label": "...", "slots": [["CHEM 142"], ["CHEM 237", "CHEM 257"]]},
   {"id": "short", "choice": "short", "label": "...", "slots": [["CHEM 120"]]}]}
```
- An option is met when every slot has one completed or planned course. The requirement is met when **one whole option** is met. Courses of different options never combine.
- `own_courses` is optional and means what it means today, for every slot. `question` and `choices` come together or not at all; with them, every option needs a `choice`. The first choice and the first option are the defaults.

**Picking the option happens before planning.** The option is then replaced by today's requirements: one `all_of` with the one-course slots, and one `n_of` (n = 1, the slot's first course suggested) for each slot with several. The rest of the planner doesn't change.
1. **A slot is filled** if one of its courses is completed, or a completed course counts as one (`counts_as`). Credits left = the credits of the first course of each slot that isn't filled.
2. **Allowed options:** if the student chose a `choice`, only its options. If not, only the options of the first choice, unless the student completed a course (itself) that is in some option of the sequence but in no option of the first choice; then all options. Without `choices`: all options. (Changed 2026-12-25. Biology: CHEM 143 completed and nothing chosen keeps the full set with CHEM 153; CHEM 220 or 223 completed opens the shorter sets.)
3. **Default option:** the first allowed one.
4. **Candidates:** the default option, and each allowed option in which the student completed a course (itself, not through `counts_as`) that is in no slot of the default option.
5. The candidate with the fewest credits left wins. On a tie: more credits of its own courses completed, then the order in the data.

So a new student gets the default even if another option is shorter, and a student who started another option continues it. If the picked option doesn't fit, step 6 applies.

6. **Second try (added 2026-12-25, approved by the user).** If no plan fits with the picked options, the other *candidates* of step 4 are tried, in the order of step 5. So only the default option and options the student has started are ever tried, and a given choice still limits them to that choice. With several sequences, combinations are tried by the sum of their positions in those orders (all first picks = 0), ties by the order of the sequences in the data (the last one changes first). **At most 5 combinations are tried after the first picks** (the next 5 in that order; time limit for rare students who started everything). The first combination that fits is the plan. If none fits, the answer is the infeasible one of the first picks, unchanged. If the first picks fit, nothing changes. Admission sequences follow the option that is tried; an admission sequence the degree doesn't have keeps its first pick. `sequences` in the API and tool answers names the option the plan really uses, or the first pick if there is no plan. Example (CS): MATH 134 and 135 completed, WI2027 to SP2030, 18 credits: honors doesn't fit (MATH 136 is spring only), so the plan uses MATH 126 and 208.

**In an admission path** a `sequence` has an `id` and `options` with `id` and `slots` only. If the degree has a sequence with that `id`, the option with the same option id is used, whatever the degree picked. It must exist for every option of the degree's sequence.

**`CatalogError`:** unknown keys; missing or empty `id`, `label`, `options`, `slots` or slot; duplicate ids (sequences in the degree, options, choices); unknown course; a course twice within one option; fewer than two options; `question` without `choices` or the reverse; fewer than two choices; an option with an unknown choice; a choice without options; an admission option missing for a degree option; a one-course slot of a labeled sequence that another labeled `all_of` or labeled sequence also names in a one-course slot.

### 2. Choosing a sequence
- `make_plan(..., sequences=None)`: a new last parameter, `None` or a mapping of sequence id to choice id. Only for sequences with a `question`. Unknown id, unknown choice or wrong type: `InputError`. A value given always wins over what the completed courses suggest.
- `POST /plan` and the chat tool `make_plan` accept the optional `sequences`, an object of strings or null. Errors as for `starting_points`. The chat tool has the field only for majors with such a question.
- For majors with such a question, both bodies (feasible or not) and the tool result get `"sequences": [{"id", "choice", "option", "label", "assumed"}]`; `label` is the option's label, `assumed` is true if the student gave no value. Other majors' bodies stay as they are.
- `GET /majors`: `sequences: [{"id", "question", "choices": [{"id","label"}]}]`, `[]` if none.
- **Plan tab:** one select per question, after the starting questions, starting with the entry `Choose for me` (selected at first), then every choice in order. With `Choose for me` the field is **not sent**, and below the select it says `The plan continues a sequence you've already started, or uses the first one in this list.` Every real choice is sent, **also the first one**, and then the help text isn't shown. (Changed 2026-12-25, approved by the user: a student who completed CHEM 120 and 220 must be able to ask for the full series.) "Raise credits" and "Graduate later" keep it. With a plan, a line says `Chemistry sequence: <label>.` (with the requirement's name).
- **Search cards:** the card of a sequence lists each option's label and courses (`A or B` for a slot with several) and says `Complete one whole sequence. Courses from different sequences can't be combined.`

**Settled during the work (2026-12-25):**
- **Prerequisites with a choice:** in a major with sequences, if a prerequisite group includes a course of a picked option, that course is chosen. (Biology `short`: BIOL 200 gets CHEM 220, not CHEM 143.)
- So a sequence may plan **fewer** courses than the same requirements written by hand, never more.
- A started option isn't always continued: step 5 decides (fewest credits left).
- An admission sequence whose id the degree doesn't have is picked by the same rule. `sequences` in the answers lists only sequences with a question.
- The website's line uses the sequence's id with a capital letter ("Chemistry sequence: ...").
- `starting_points` in the answers stays as it is, also when the starting question isn't needed. The chat tool then adds a note not to mention it.
- An admission sequence may have a `name`, and also needs at least two options. `sequences: {}` and null are accepted for every major.
- `/health` keeps naming one degree; which one isn't specified.
- **Chat tool note.** When a plan is shown and `assumed` is true, the result's instructions to Claude (the field that already holds such notes) include: `Say that the plan assumes "<label of the used option>" for the <sequence id> sequence, and that the student can choose instead: <labels of the other choices>.` A plan counts as shown also when it is only among the tool's options for a higher limit or a later graduation. Not when the student gave a choice, when no plan is shown at all, or for majors without a question.

### 3. Starting questions
A major may have several (math and chemistry). **In a major that has a `sequence` requirement**, a starting point changes nothing if none of its options' courses is needed for the picked options, other requirements or their prerequisites. So Biology with the short chemistry set doesn't get CHEM 110 or CHEM 142. Majors without a sequence keep the rule of `specs/starting-course.md`: the starting course is planned even if nothing needs it. (Narrowed 2026-12-25, after 6 older tests failed.)

### 4. Degree files
`data/degrees/biology.json`, `chemistry.json`, `math.json`. Ids `biology`, `chemistry`, `math`. `short` and `title`: `Biology`, `Chemistry`, `Mathematics`. `audience`: `Biology B.S.`, `Chemistry B.S.`, `Mathematics B.A.`. `adviser`: `a Biology academic adviser` and so on. `draft: true`, three examples each, `department_limit` 15 credits (`BIOL`, `CHEM`, `MATH`), `foreign_language: 15`, gen-ed as in `econ.json`, `advising`: the department's public advising page.

**Starting questions:** math as for Economics (all three majors). Chemistry and Biology also: `{"id": "chemistry", "question": "Where are you starting in chemistry?", "default": "CHEM 142", "placement": true}` with CHEM 110 ("Preparation for general chemistry") and CHEM 142 ("General chemistry"; `done_by`: CHEM 143, CHEM 145).

**Mathematics** (sources: the General Catalog and the department's page for "Students admitted to the major WIN 2026 or after", `math.washington.edu/ba-mathematics-standard-major-requirements-0`, which agree). No labels: the page has no one-use rule, but the 400-level courses are part of the seven electives.
| Requirement | Rule |
|---|---|
| Calculus (sequence `calculus`) | `regular`: MATH 124, 125, 126, 207, 208. `honors`: MATH 134, 135, 136 |
| Core | MATH 200, 224, 300 |
| 400-level electives | 3 courses, not MATH 420, 497, 498, 499 |
| Electives | 7 courses at the 300 or 400 level (the three above are part of them), not MATH 300, 397, 398, 399, 497, 498, 499 |

Suggested: 400-level MATH 407, 411, 412; electives these and MATH 318, 327, 394, 395 (MATH 340 names only MATH 208, so honors students would get MATH 208). MATH 380 and 480 (variable credits) are left out.

**Chemistry.** All labeled: "Each course can only be used to fulfill one requirement."
| Requirement | Rule |
|---|---|
| Math (sequence `math`) | `regular`: MATH 124, 125, 126 and one of MATH 208, MATH 207, AMATH 351, AMATH 352. `honors`: MATH 134, 135, 136 |
| Physics (sequence `physics`) | `calculus`: PHYS 121, 122, 123. `algebra`: PHYS 114, 115, 116 and one of PHYS 117, 118, 119. `honors`: PHYS 141, 142, 143 |
| General chemistry (sequence `general`) | `regular`: CHEM 142, 152, 162. `accelerated`: CHEM 143, 153. `honors`: CHEM 145, 155, 165 |
| Inorganic chemistry | 1 of CHEM 312, 416 (suggested 312) |
| Organic chemistry (sequence `organic`) | `regular`: CHEM 237, 238, 239, 241. `honors`: the honors courses that exist in the course catalog today |
| Physical chemistry | CHEM 455, 456, 457 |
| Chemistry labs | 2 of CHEM 317, 321, 461 (suggested 321, 317) |
| More labs | 5 credits of the department's list (suggested CHEM 242, 426) |
| Science electives | 11 credits: 400-level CHEM and BIOC with fixed credits except CHEM 498, and MATH 207, AMATH 351, STAT 311 |

**Biology.** Source: `biology.washington.edu` requirements for Fall 2026 onwards and `/elective-lists`.
| Requirement | Rule |
|---|---|
| Intro series | BIOL 180, 200, 220 |
| Chemistry (sequence `chemistry`, with the question) | see below |
| Statistics | 1 of Q SCI 381, BIOST 310, STAT 220, STAT 311, BIOL 359 (suggested Q SCI 381) |
| Calculus | 1 of MATH 124, 134, Q SCI 291 (suggested MATH 124) |
| Physics (sequence `physics`) | `algebra`: PHYS 114, 115. `calculus`: PHYS 121, 122. `honors`: PHYS 141, 142 |
| Genetics | 1 of GENOME 361, GENOME 371, BIOL 340, FISH 340 (suggested GENOME 361 if its prerequisites fit, else the first that does) |
| Foundations | 1 of BIOL 350, 354, 355, 356 (labeled) |
| Ecology and evolution / Molecular, cellular and developmental / Organismal physiology | 6 credits each (labeled) |
| Electives | 18 credits from the three lists and "Other approved courses" (labeled) |
| Labs | 2 courses marked "(Lab)" at the 300 or 400 level (not labeled: a lab also counts above) |

Chemistry choices: `full` ("Full organic series: 6 courses, keeps most options open"), `middle` ("Shorter organic series: CHEM 223 and 224"), `short` ("Short series: CHEM 120, 220 and 221").
| Choice | Options |
|---|---|
| `full` | `full-regular`: CHEM 142, 152, 162; `full-accelerated`: CHEM 143, 153; `full-honors`: CHEM 145, 155, 165; each with one of CHEM 237, 257; one of 238, 258; one of 239, 259 |
| `middle` | `middle-regular`: CHEM 142, 152; `middle-accelerated`: 143, 153; `middle-honors`: 145, 155; each with CHEM 223, 224 |
| `short` | `short`: CHEM 120, 220, 221 |

Electives included: all BIOL courses with fixed credits, and courses of other departments that are in our data anyway. The rest is listed under "Not modeled". Suggested electives follow the rule of `specs/econ-physics.md` (few extra prerequisites, most quarters, then number), chosen so that two of them are labs and none overlap.

**Admission** (question "Are you already admitted to the <title> major?"; `admitted`: "Yes")
| Major | Path | Courses to finish | `starts` (`done_by`) |
|---|---|---|---|
| Mathematics | `standard` (default) "Not yet" | sequence `calculus`: `regular` MATH 124, 125, 126, 208 and one of MATH 300, 200; `honors` MATH 134, 135, 136 | WI (AU), SP (WI), AU (SU) |
| | `early` "Not yet, declaring early (grades of 3.8 or higher)" | MATH 208 and one of MATH 300, 200 | same |
| Chemistry | `other` (default) "Not yet" | sequences `general`; `physics` (first two courses of each); `math` (first two courses of each) | WI (AU), SP (WI), AU (SU) |
| Biology | `other` (default) "Not yet" | BIOL 180, 200, 220 | WI (SU), SP (AU), AU (WI) |

These tables are what the orchestrator session read on 2026-12-25. If UW's page says something else, the page wins, and the report points it out.

**Settled during the work (2026-12-25), after the independent list:**
- MATH 382 counts for nothing in Mathematics: the catalog says "Credit does not apply toward a mathematics major". It isn't in the electives.
- Chemistry's honors organic option is CHEM 257, 258, 259, 261. CHEM 335-337, 346 and 347 aren't in the course catalog. CHEM 262 counts as an additional lab (General Catalog).
- Biology's list and the catalog disagree on the credits of BIOL 442, 464, 476 and 483: the catalog wins. BIOL 305, 415, 419, 455 and 472 aren't in the catalog and are left out.
- Biology's organic slots may mix regular and honors courses (CHEM 238's prerequisite is "CHEM 237 or CHEM 257").
- Where the catalog and the saved Time Schedules disagree on quarters, the Time Schedules win, as before.
- **Easier routes that need a higher grade are left out** (new courses only). Example: BIOL 480 needs "BIOL 356 or a minimum grade of 3.0 in BIOL 180", so only BIOL 356 is entered. This concerns BIOL 421, 423, 433, 439, 480 and any course written the same way. The report lists them.
- In `biology.json`, Chemistry may come before the intro series.
- Biology: BIOL 359 isn't suggested as an elective, because it also meets Statistics. "Two of them are labs" is about all of Biology's suggestions together, not the Electives row alone.
- "None overlap" doesn't apply to alternatives within one requirement that needs a single course (Genetics suggests GENOME 361 first and BIOL 340 / FISH 340 as fallbacks).
- A starting course is "needed" (section 3) if a requirement not yet met by completed courses asks for or suggests it, or if one is planned anyway as a prerequisite.
- Chemistry: only MATH 207 of the three outside courses is suggested as a science elective.
- Suggested electives: a course with verified quarters goes before one without.
- "Not modeled": the department's advice "No more than two MATH courses per quarter"; and that only one of the algebra sequences MATH 411/412 or 402/403 counts.
- "Not modeled": at most one of MATH 207, AMATH 351 and STAT 311 as a Chemistry science elective (the General Catalog says "one from").

**CS:** its mathematics requirement becomes a sequence `mathematics` with the same name: `regular` MATH 124, 125, 126, 208; `honors` MATH 134, 135, 136 (General Catalog: "one of the following options"). This closes the MATH 208 gap for honors students. Physics and Economics don't change.

### 5. Data, process, knowledge base, reports
As in `specs/econ-physics.md`, sections 1, 2, 4, 6 and 7, with these differences:
- Degree sources: General Catalog `.../program/S/Mathematics-206.html`, `Chemistry-117.html`, `Biology-112.html`; `chem.washington.edu` "BS in Chemistry" and "Undergraduate Prerequisites and Admissions"; `biology.washington.edu` as above. Quarters: the saved Time Schedules (MATH, CHEM, BIOL, PHYS, STAT), then "Offered:".
- A course whose credits vary and that a rule names is entered with the Time Schedule's value, else the lowest.
- Physics and general chemistry courses that name only a regular course as a prerequisite, where a sequence allows another version, are listed in the report. `counts_as` is **not** added by the developers, with one exception (2026-12-25): **CHEM 143 and CHEM 145 get `"counts_as": "CHEM 142"`**, because the course catalog accepts either one instead of CHEM 142 before CHEM 152. CHEM 153, 155 and 165 don't get it: CHEM 162 names only CHEM 152. CHEM 120 doesn't either: it overlaps CHEM 142 but doesn't replace it.
- `majors_only` only where the course catalog says the course is for majors only.
- `uw-gen-ed.md` is tagged for all six College majors. The index is rebuilt at the end.

### 6. File layout and commands
Developers: `src/`, `frontend/src/`, `data/`, `README.md`. Tester: `tests/`, `frontend/tests/`, `eval/`. Existing tests may change only where they expect exactly four majors, exact field lists, or CS plans of students with completed MATH 134-136. Also the text of the CS mathematics card, tests that used a course as "unknown" that is now in our data, and lists of what a course unlocks.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q` (`-m smoke` for the quick set), `npm --prefix frontend test`, `npm --prefix frontend run build`

## Acceptance Criteria

### Sequence rule (small made-up catalogs)
- AC-1: Nothing completed: the default option, also when another is shorter.
- AC-2: A course only in another option completed: that option is continued. A course that is in both: the default stays.
- AC-3: Options are never mixed: the plan plus completed courses hold one whole option. One course short in each of two options is not enough.
- AC-4: Fewest credits left wins; both tie-breakers; all courses of a non-default option completed: nothing more is planned.
- AC-5: `counts_as` fills a slot, but doesn't make an option a candidate.
- AC-6: Slots with several courses: a completed one fills it, else the first is suggested; one course never fills two slots.
- AC-7: Labeled sequences: a course isn't used twice. Unlabeled: shared as today.
- AC-8: Admission sequences follow the degree's option; the opening quarter is right for each option.
- AC-9: Neither the picked option nor another candidate fits: infeasible, naming what is missing for the first pick.
- AC-10: Prerequisites, quarters, overlaps and summer behave inside an option as for other courses. An option with one slot, two sequences in one degree, and a course in sequences and in `n_of` lists work.
- AC-11: Every `CatalogError` of section 1, and every `InputError` of section 2.
- AC-12: A brute-force check on at least 2,000 random small catalogs: the picked option equals the rule, and every plan is valid.

- AC-25: Step 6: a started option that doesn't fit gives a plan with the default option, and the reverse; an option the student hasn't started is never tried; a given choice is never left; two sequences in one degree, where only the second, only the first, or both must change; the first picks fit: same plan as without step 6; admission follows the used option; `sequences` in the API and tool names the used option. The CS example of step 6 is a test.
- AC-26: No credit twice: Biology and Chemistry with CHEM 145, 152, 162 (and with 143, 152, 162) completed plan no CHEM 142, for every choice. CHEM 120 completed and `full` chosen still plans CHEM 142, with the overlap note. CS and HCDE students with CHEM 143 or 145 completed: every difference from before is listed, and is explained by the new label.
- AC-27: Website: `Choose for me` sends nothing; each choice, also the first, is sent; "Raise credits" and "Graduate later" keep it; switching majors clears it. Through the API, Biology with CHEM 120 and 220 completed: nothing sent gives CHEM 221 and no CHEM 142; `full` gives CHEM 142 and organic chemistry.
- AC-28: The chat tool note of section 2, exact text, and the cases where it must be absent.

### Choosing
- AC-13: Each choice gives that set. A given choice wins over completed courses; without one, completed courses decide. Within a choice, a started option is continued (CHEM 143 with `full` gives CHEM 153, then organic).
- AC-14: API, tool and `GET /majors` fields, for majors with and without a question. The website sends and shows what section 2 says; switching majors clears it.
- AC-15: Two starting questions work together. Biology `short` has no CHEM 110 or 142; CHEM 110 comes before CHEM 142.

### Data and plans
- AC-16: Degree files, courses, reports and descriptions as AC-1 to AC-4 of `specs/econ-physics.md`, for the three majors.
- AC-17: AU2026 to SP2030 at 18 credits: every path, starting point and choice of the three majors gives a plan, or names what doesn't fit; the report lists which.
- AC-18: Every plan is recounted from the raw files without planner code (AC-6 to AC-8 of that spec, and one whole option per sequence), also for at least 300 random sets of completed courses per major, with partly completed sequences and honors courses. No planned course is unnecessary, no two planned courses overlap. The slowest plan is reported.
- AC-19: Each option of each real sequence, completed fully, half, and one course only: continued as the rule says.
- AC-20: Mathematics: the three 400-level courses are among the seven electives. MATH 420 counts for the seven, not the three. Chemistry: no course counts twice. Biology: two labs, and 6 + 6 + 6 + 18 credits without double use.

### Everything else stays right
- AC-21: `GET /majors`: `biology`, `chemistry`, `cs`, `econ`, `hcde`, `math`, `physics`. All 42 ordered pairs of majors: refused, naming the own major and the other six; no plan, no search. Search, plans and course notes never mix.
- AC-22: HCDE, Economics and Physics plans are identical to before, unless a newly added overlap or a newly known completed course explains it (each is listed); CS too, except for students who completed MATH 134, 135 or 136. For those, a complete honors sequence has no MATH 124, 125, 126 or 208, unless another course's prerequisite names only MATH 208 (listed if so).
- AC-23: The website shows seven majors; plans, details, notes and CSV work for the new ones.

### Proof
- AC-24: Report to the user: what succeeded, **what failed**, both with evidence: test output, AC table, the data check's numbers, plans and screenshots for each new major, the refusal table, random recounts, deliberate breaks, and every known gap. Live questions with Claude only after a new yes, because they cost API credit.

## Not modeled
- "No more than two" MATH 380/480; MATH 334-336 special advice; grades, GPA, and credits that must be taken at UW.
- Biology `short` chosen by a student who completed CHEM 143 or 145 still plans CHEM 120, with the overlap note. NME 220 names CHEM 142 and 145 only, but CHEM 143 is accepted too.
- **One elective too many (known, rare).** When several credit lists of Biology overshoot, a plan may hold one course that could be dropped. Same cause as in `specs/own-courses.md`, "Out of scope". Known example in the sweep of AC-18: 1 of 308 Biology plans. The plan is still valid.
- Research credits as science electives (Chemistry, GPA 3.3), Friday Harbor Labs courses, special topics (BIOL 497), courses with variable credits, and electives of departments not in our data.
- Mixing sequences with a department's permission. Example: PHYS 141 and PHYS 115 completed: every physics sequence then needs a course that overlaps a completed one, so the plan has one, with the overlap note.
- Biology's 15 credits of 300/400-level BIOL are always met by the lists above.

## Out of scope
Other versions of these majors (Math B.S., Teacher Preparation, Chemistry B.A. and ACS, Biology B.A., Biochemistry). An adviser's check: all three are drafts until then.
