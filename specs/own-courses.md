# Spec: Requirements that need their own courses

## Goal
Some majors say a course may count for only one requirement; others let requirements share courses. Today the planner always lets them share. This adds a label in the degree file for requirements that need their own courses, and teaches the planner to respect it. CS and HCDE have no labels, so nothing changes for them, and we prove that.

## Interface Contract
Python, no new dependencies. Only `src/advisor/planner.py` changes. No function signature and no output field changes.

### 1. Data
- A requirement in `degree.requirements` (`all_of`, `n_of` or `credits`) may have `"own_courses": true`. Missing or `false`: the requirement shares courses, as today.
- Not a boolean: `CatalogError` that names the requirement.
- In a requirement of an admission path, the field is a `CatalogError`, whatever its value. Admission courses always count toward the degree too.

### 2. Rule
Call a requirement with the label *labeled*.
- **Labeled and labeled:** a course counts for at most one of them.
- **Labeled and unlabeled, or both unlabeled:** a course can count for both, as today.
- Gen-ed, the degree total and admission paths work as today. A course that counts for a labeled requirement can still count toward gen-ed.

### 3. Planner
- **A plan is right when** its completed and planned courses can be shared out so that every labeled requirement gets what it needs and no course is given to two of them. The planner finds such a sharing-out if one exists; it doesn't simply give a course to the first requirement that lists it.
- **`all_of` first:** a labeled `all_of` requirement always keeps the courses it names. Two labeled `all_of` requirements that name the same course are a `CatalogError`.
- **Completed courses** go where they leave the fewest courses in the plan:
  - A *way* gives each completed course to one labeled requirement that lists it, or to none. For each way, the planner fills what is left in today's order, as described under "Adding courses". Then it drops unnecessary courses (below). It keeps the plan with the fewest courses, prerequisites included. If several have the fewest, it keeps the first in a fixed order.
  - **A requirement that can't be met** in any way gets as close as it can, even if that adds a course. So ways are compared first by how much the labeled requirements lack, earlier requirements first, and then by the number of courses.
  - So the planner never swaps a suggested course for another one just to make a plan shorter. For example, three suggested 1-credit seminars stay, even if one 3-credit course would do.
  - This is exact when at most 10 completed courses are on more than one labeled list or overlap another course on a labeled list, except that leaving a course on only one list unused is tried at most 100 times. There is no other limit on the tries, even if a plan takes several seconds (user's decision, 2026-12-25). With more than 10, the planner may stop after a fixed number of steps (never a time limit) and keep the best plan so far. That plan is still right.
- **No unnecessary course** (only with at least two labeled requirements; with one, AC-17 applies): the planner drops each course that was added for a labeled requirement and that nothing needs: all labeled requirements are still met without it, no unlabeled requirement, admission path or starting point needs it, and it isn't a prerequisite of a course that stays. It checks the courses added last first.
- **Every course in the plan is available**, whether it was picked for a requirement, an admission path, a starting point or as a prerequisite.
- **Adding courses:** if a labeled requirement can't be met together with the labeled ones before it, the planner adds a course from its list in today's order (suggested first, overlapping last), and checks again. If its own list has nothing left, it may add a course from the list of an earlier labeled requirement, also in today's order, if that frees one up.
- **Overlapping courses** (`overlaps`): two courses that overlap don't both count toward labeled requirements, not even toward two different ones. The exception is today's: one that was picked because nothing else was left does count.
- **Nothing left to add** on any of these lists that helps: the requirement is treated as met, as today.
- **The overlap exception** counts only for the requirement the course was picked for, and not for a course planned for an unlabeled requirement.
- **Same input, same plan.** Speed: see AC-21.

### Side effects
None.

### File layout and commands
- Developer: `src/advisor/planner.py`. Tester: `tests/own_courses/`. Nothing in `data/`, `frontend/`, `eval/` or the existing tests changes.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`

## Acceptance Criteria
The examples use a made-up major. P1, P2, P3 ... are courses of 3 credits without prerequisites, unless it says otherwise.

### Correct behavior
- AC-1: A is "1 of P1, P2" and B is "1 of P1, P3". A new student gets 1 course without labels, and 2 different courses with both labeled.
- AC-2: The same, with only A or only B labeled: 1 course.
- AC-3: Both labeled, P1 and P2 completed: nothing is added, because P2 can count for A and P1 for B. This also holds with the requirements in the other order.
- AC-4: Both labeled, only P1 completed: exactly 1 course is added.
- AC-5: The Physics case. A is "3 of P1 to P5", B is "6 credits of P1 to P8", both labeled: 5 courses, 15 credits. With 4-credit courses, B still gets at least 6 credits of its own.
- AC-6: A labeled `all_of` with P1, and a labeled "1 of P1, P2": the plan has P1 and P2.
- AC-7: A third, unlabeled requirement "12 credits of P1 to P8" next to AC-5 adds nothing, because the 15 credits already meet it.
- AC-8: A course planned only as a prerequisite counts for a labeled requirement that lists it, if no other labeled one needs it.
- AC-9: A course that counts for a labeled requirement still counts toward gen-ed exactly as without the label.
- AC-10: For at least 300 random small majors, a separate brute-force check in the tests, which doesn't use planner code, confirms that every plan is right by the definition in section 3. For the same majors, no plan adds more courses for completed-course cases than the brute force shows is needed when all courses have equal credits, no prerequisites and no overlaps, and all labeled requirements are `n_of`.

- AC-23: Fewest courses, different credits. A is "1 of P1, P2", B is "8 credits of P1, P3, P4, P5", both labeled, P1 has 5 credits and is completed, the others have 3. The plan adds P2 and P3, not P3, P4 and P5.
- AC-24: Fewest courses, overlaps. C100 overlaps C102, C103, C104 and C105. A is "3 of C101, C103, C100, C102", B is "1 of C105, C106", C is "1 of C104, C103, C102", all labeled; C100, C104 and C105 are completed. The plan adds C101, C102 and C103, and not C106, in every order of A, B and C.
- AC-25: Suggested courses stay. A is "3 credits of S1, S2, S3 (1 credit each, suggested) and R (3 credits)": the plan has S1, S2 and S3, also next to other labeled requirements.
- AC-26: For at least 1,000 random small majors with mixed credits, overlaps and completed courses, the tests try every way themselves, without planner code. No plan is worse than the best way by the comparison in section 3 (what is lacking first, then the number of courses), and no course in a plan is unnecessary by section 3. If a requirement can't be met, "unnecessary" means that it lacks no more without the course.

### CS and HCDE stay the same
- AC-11: Before the change, at least 2,000 CS and 2,000 HCDE plan requests are recorded from commit `1c5b0ff`: different start and graduation quarters, credit limits, summer, completed courses, completed credits, starting points and all admission paths, including requests that don't fit or are invalid. After the change, every answer is byte for byte the same.
- AC-12: All existing tests pass unchanged: 4,753 Python tests, as of 2026-12-24.
- AC-13: Adding `"own_courses": false` to every requirement of CS and HCDE changes no answer.

### Invalid input
- AC-14: `"own_courses"` as `"yes"`, `1` or `null`: `CatalogError` with the requirement's name.
- AC-15: The field in an admission path's requirement: `CatalogError`.
- AC-16: Two labeled `all_of` requirements with the same course: `CatalogError`. With one of them unlabeled: fine.

### Edge cases
- AC-17: Only one labeled requirement: the same plan as without the label, also with overlapping courses.
- AC-18: Two labeled requirements with the same list of 3 courses, 2 needed each: all 3 are planned, planning ends, and nothing crashes.
- AC-19: P1 and P2 overlap, both completed, A is "1 of P1, P4", B is "1 of P2, P5", both labeled: one of them counts, and 1 course is added.
- AC-20: Everything completed: no courses are added.
- AC-21: Same input 20 times: the same plan. For majors shaped like Physics (12 labeled requirements: six "1 of 2", one `all_of` with 10 courses, "3 of 7", "2 of 11", "2 of 9", "6 credits of about 35", "3 credits of 12"; lists that partly overlap; courses of 1 to 5 credits):
  - With none or all of them completed: under 2 seconds each.
  - With some or half completed: the plan is right, planning ends, and most take under 2 seconds. A few may take longer, because the planner looks for the shortest plan without a limit on tries. The final report gives the slowest time.

### Proof for the user
- AC-22: The final report shows, with real output:
  1. The full test run.
  2. The number of recorded CS and HCDE requests compared, and the number of differences (must be 0).
  3. The AC-5 plan with and without labels, side by side.
  4. That the tests catch a broken rule: with the label ignored, with a course always given to the first requirement, and without the "fewest courses" step, tests fail. The names are listed.

## Out of scope
- Speed for much more complicated majors. Random majors with 8 large labeled requirements, 60 courses and mixed credits can take 10 seconds or more (up to 43 measured). The answers are still right. To be fixed if a real major needs it (user's decision, 2026-12-25). The real Physics data is timed in `specs/econ-physics.md`.
- **Two known problems, left as they are** (user's decision, 2026-12-25). Found by the final review in 52,782 random majors:
  - 5 plans count two overlapping courses although one without overlap was free. Example: all 3 credits except C104 = 2; A "3 credits of C101, C104 (suggested C104, C101)", B "1 of C102, C106", both labeled; C101 overlaps C102, C104 overlaps C106. The planner gives C101, C102; right is C101, C106.
  - 9 plans have one course that isn't needed. Example: A "8 credits of C102, C109, C103, C108, C101 (suggested C101, C109, C102, C103, C108)", B "2 of C106, C102, C108", both labeled; C102 and C103 have 4 credits, the others 3; C108, C103 completed. The planner gives C101, C102, C106; C102, C106 is enough.
  - Neither appeared for CS or HCDE. `specs/econ-physics.md`, AC-34, checks real Physics and Economics plans for both.
- "Choose one sequence" rules (Chemistry, Biology, Math).
- "At most N of these courses", and showing which requirement a course counts for.
- Real data that uses the label: that's `specs/econ-physics.md`.
