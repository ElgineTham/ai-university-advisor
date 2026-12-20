# Spec: Planner Engine

## Goal
A pure-Python library that loads a degree catalog (courses, prerequisites, quarter offerings, degree requirements) and produces a deterministic quarter-by-quarter course plan for a student, given what they have already completed, when they start, and when they want to graduate. It is the single source of truth for planning; a future FastAPI backend and chat will call it.

**v2 (gen-ed):** when the catalog defines general-education categories, the plan also covers what a student needs to graduate beyond the major. It places generic 5-credit placeholder **slots** (e.g. "A&H", "ELECTIVE") into quarters for any gen-ed credits not already covered by tagged courses, and adds free-elective slots up to the degree's total credits. Slots never name a specific course. A catalog without gen-ed data behaves exactly as in v1.

## Interface Contract

### Language, packaging, dependencies
- Python ≥ 3.11. Standard library only at runtime. `pytest` is the only dev dependency.
- Package `advisor` at `src/advisor/`. Public API lives in module `advisor.planner`:
  ```python
  from advisor.planner import (
      load_catalog, parse_catalog, make_plan,
      Catalog, Plan, PlannedQuarter,
      AdvisorError, CatalogError, InputError, InfeasiblePlanError,
  )
  ```
- `pyproject.toml` (developer-owned) must configure pytest with `pythonpath = ["src"]` under `[tool.pytest.ini_options]` so `import advisor` works when pytest is run from the project root without installing the package.

### File layout
- Implementation (developer-owned): `src/advisor/` and `pyproject.toml`.
- Tests (tester-owned): `tests/` (this spec's tests go in `tests/planner/`; `tests/conftest.py` and fixtures are tester-owned).
- Test command (run from project root): `python3 -m pytest tests/planner`

### Normalization of course ids
`normalize(id)` = strip leading/trailing whitespace, uppercase, collapse every run of internal whitespace to a single space. Example: `"  cse   142 "` → `"CSE 142"`.
- Catalog course ids must already be normalized (else `CatalogError`).
- Ids passed by callers (`completed`, `Catalog.unlocks`) are normalized before lookup.

### Catalog JSON format (input data)
Top level: a JSON object with required keys `"courses"` and `"degree"`. Any other top-level keys (e.g. `"source"`) are ignored. Unknown keys inside course and requirement objects are ignored (so data files may add `"source"`, `"notes"`, etc.).

`"courses"`: non-empty object mapping course id → course object:
| key | type | rule |
|---|---|---|
| `title` | str | non-empty |
| `credits` | int | 1 ≤ credits ≤ 10. Must be a JSON integer (`4.0`, `true` are invalid) |
| `prereqs` | list of groups | each group is a non-empty list of distinct course ids. `[]` = no prerequisites. Meaning: the student needs **at least one** course from **every** group (AND of ORs). Every referenced id must be a key in `"courses"`. A course may not appear in its own prereqs. |
| `offered` | list of str | non-empty, distinct, each one of `"AU"`, `"WI"`, `"SP"`, `"SU"` |
| `offered_verified` | bool | required; informational only, does not affect planning |

The prerequisite graph (edge from each course to every id in any of its groups) must be acyclic.

`"degree"`: object with:
- `name`: non-empty str
- `requirements`: non-empty list, each one of:
  - `{"type": "all_of", "courses": [ids]}` — take every listed course.
  - `{"type": "n_of", "n": int, "courses": [ids]}` — take at least `n` of the listed courses; `1 ≤ n ≤ len(courses)`.
  - `{"type": "credits", "min": int, "courses": [ids]}` — take listed courses totalling at least `min` credits; `min ≥ 1` and `min ≤` sum of credits of all listed courses.
  - In all types: `courses` is a non-empty list of distinct ids, each a key in `"courses"`. `n` and `min` must be JSON integers (not bool/float).
  - Any other `type` value is invalid.
- The same course may appear in more than one requirement; one course may count toward several requirements (double counting allowed).

**Gen-ed extension (optional).** A catalog may have a top-level `"gen_ed"` object:
```json
"gen_ed": {
  "slot_credits": 5,
  "total_credits": 180,
  "categories": [
    {"code": "A&H", "name": "Arts and Humanities", "credits": 20},
    {"code": "SSc", "name": "Social Sciences", "credits": 20}
  ]
}
```
- `slot_credits`: int, 1 ≤ value ≤ 10. `total_credits`: int, 1 ≤ value ≤ 400. Both must be JSON integers.
- `categories`: non-empty list, in the order used for tie-breaking and slot ordering. Each entry has:
  - `code`: non-empty str, unique within the list, and not `"ELECTIVE"` or `"TOTAL"`;
  - `name`: non-empty str;
  - `credits`: int, 1 ≤ credits ≤ 100.
- A course object may have `"gen_ed"`: a list of distinct category codes, each defined in `gen_ed.categories`. An absent key means `[]`.
- If the catalog has no top-level `"gen_ed"`, every course's `"gen_ed"` must be absent or `[]`.

Any violation of this section → `CatalogError`.

### Functions and types

**`load_catalog(path: str | os.PathLike) -> Catalog`**
- Reads a UTF-8 JSON file and returns `parse_catalog(data)`.
- Missing file → `FileNotFoundError` (built-in, propagated). Invalid JSON → `CatalogError`. Schema violations → `CatalogError`.
- Side effects: reads the file only.

**`parse_catalog(data: dict) -> Catalog`**
- Validates an already-decoded object per the format above. Non-dict → `CatalogError`. Does not mutate `data`.

**`Catalog`** (immutable)
- `degree_name: str`
- `gen_ed_names: Mapping[str, str]`: gen-ed category code → name, in category order. `{}` if the catalog has no gen-ed section.
- `unlocks(course_id: str) -> list[str]`: normalized id → sorted (ascending, plain string order) list of course ids whose prereqs mention `course_id` in any group. Id not in catalog → `InputError`.

**`make_plan(catalog, start, graduate_by, completed=(), max_credits=15, include_summer=False, completed_credits=None) -> Plan`**

Parameters:
- `catalog: Catalog`
- `start: str`, `graduate_by: str` — quarter codes matching `^(AU|WI|SP|SU)\d{4}$` with year 2000–2099 inclusive. Both inclusive. Chronological order within a calendar year: `WI` < `SP` < `SU` < `AU` (so `AU2026` is immediately followed by `WI2027`).
- `completed: Iterable[str]` — course ids already passed. A bare `str` is rejected. Ids are normalized; duplicates are fine; ids not in the catalog are ignored and reported in `Plan.ignored_completed`. Completed courses are taken as given (their own prereqs are not checked). The caller's iterable is not mutated.
- `max_credits: int` — 1 ≤ max_credits ≤ 20 (`bool` and `float` rejected).
- `include_summer: bool` — if `False`, summer quarters are never scheduled.
- `completed_credits: Mapping[str, int] | None` — credits the student already has that are **not** represented by catalog courses in `completed` (other UW courses, AP, transfer).
  - Keys are gen-ed category codes or `"TOTAL"`. A category value is credits already earned toward that category. `"TOTAL"` is all such credits, including those category credits.
  - If `"TOTAL"` is absent, it defaults to the sum of the category values.
  - `None` and `{}` mean nothing extra. The caller's mapping is not mutated.
  - Catalog courses in `completed` are counted automatically and must not be included here.

The **window** is the list of quarters from `start` to `graduate_by` inclusive, excluding `SU` quarters when `include_summer` is `False`.

`InputError` when: `start`/`graduate_by` malformed or year out of range; `start` later than `graduate_by`; `include_summer` is `False` and `start` or `graduate_by` is an `SU` quarter; window contains more than 24 quarters; `completed` is a `str` or contains a non-`str` element; `max_credits` out of range or wrong type; `include_summer` not a `bool`.
`completed_credits` also raises `InputError` when:
- it is not `None` and not a `Mapping`;
- a key is neither a category code of the catalog nor `"TOTAL"`;
- a value is not an `int` (`bool` and `float` are rejected) or is outside 0–400;
- `"TOTAL"` is less than the sum of the category values;
- it is non-empty while the catalog has no gen-ed section.

**Algorithm (normative — tests rely on exact results).** Let `C` = set of normalized completed ids found in the catalog; `S` = ordered set of courses to schedule, initially empty; `have(x)` ⇔ `x ∈ C ∪ S`.

*Step A — selection.*
`add(x)`: if `have(x)`, return. Otherwise, for each prereq group of `x` in listed order: if no course in the group satisfies `have`, call `add(first course in the group)`. Then put `x` into `S`.
`cost(x)` = number of courses that `add(x)` would put into `S` given the current state (no mutation).
Process requirements in listed order:
- `all_of`: `add(c)` for each listed course in listed order.
- `n_of`: while the number of listed courses satisfying `have` is `< n`: among listed courses not satisfying `have`, pick the one with the smallest `(cost, position in list)` and `add` it.
- `credits`: while the credit sum of listed courses satisfying `have` is `< min`: pick as for `n_of` and `add` it.

*Step G — gen-ed slots* (skipped entirely if the catalog has no gen-ed section; then there are no slots).
1. `need[k] = credits(k) − completed_credits.get(k, 0)` for each category `k`.
2. **One category per course.** For each course `c` in `C ∪ S`, in ascending course-id order:
   - Let `T` = the codes in `c.gen_ed` with `need > 0`.
   - If `T` is non-empty, pick the code in `T` with the largest `need`. On a tie, take the one that comes first in `categories`.
   - Set that code's `need` to `max(0, need − c.credits)`.
   - Otherwise the course counts toward no category.
3. **Category slots.** For each category in `categories` order, append `ceil(max(0, need) / slot_credits)` slots labelled with its code to the slot queue.
4. **Free-elective slots.**
   - Let `so_far` = (credits of courses in `C`) + (credits of courses in `S`) + `TOTAL` + `slot_credits × (number of category slots)`, where `TOTAL` is `completed_credits["TOTAL"]` after defaulting.
   - Append `ceil(max(0, total_credits − so_far) / slot_credits)` slots labelled `"ELECTIVE"`.
   - Every slot is worth `slot_credits` credits.

*Step B — scheduling.*
`height(c)` for `c ∈ S` = 1 + max `height(d)` over `d ∈ S` whose prereqs mention `c` in any group; 1 if there is no such `d`.
For each quarter `q` in the window, in order: a course `c ∈ S` not yet scheduled is **eligible** if `q`'s term code is in `c.offered` and every prereq group of `c` contains at least one course that is in `C` or was scheduled in a strictly earlier quarter. Sort eligible courses by `(-height, course id)`; walk that list and schedule each course whose credits fit (`quarter credits so far + course credits ≤ max_credits`), skipping those that don't fit.
After the courses for quarter `q` are placed, fill slots: while the slot queue is non-empty and `quarter credits so far + slot_credits ≤ max_credits`, move the next slot (queue order) into `q`. Courses always take priority over slots within a quarter.
If any course in `S` or any slot is unscheduled after the last quarter → raise `InfeasiblePlanError`.

**`Plan`** (frozen dataclass; equal inputs ⇒ equal `Plan`s)
- `degree_name: str`
- `quarters: tuple[PlannedQuarter, ...]` — one entry per window quarter, from the first window quarter through the **last quarter containing at least one course or slot**. Empty quarters in between are kept, and trailing empty quarters are dropped. If `S` is empty and there are no slots, `quarters == ()`.
- `ignored_completed: tuple[str, ...]` — normalized, de-duplicated, sorted.
- `total_credits: int` — sum of credits of all scheduled courses and slots.
- `to_dict() -> dict` — JSON-serializable: `{"degree_name": str, "quarters": [{"term": str, "courses": [str], "slots": [str], "credits": int}], "ignored_completed": [str], "total_credits": int}`.

**`PlannedQuarter`** (frozen dataclass), fields in this order:
- `term: str` (e.g. `"AU2026"`);
- `courses: tuple[str, ...]` sorted ascending;
- `credits: int` (courses + slots);
- `slots: tuple[str, ...] = ()`: slot labels (category codes or `"ELECTIVE"`) in the order they were placed.

**Errors:**
- `AdvisorError(Exception)` is the base; `CatalogError`, `InputError` and `InfeasiblePlanError` subclass it. Message text is unspecified.
- `InfeasiblePlanError` has two attributes:
  - `unscheduled: tuple[str, ...]`: sorted course ids left unscheduled;
  - `unscheduled_slots: tuple[str, ...]`: labels of the slots left unscheduled, in queue order (`()` if none).

**Side effects:** none apart from `load_catalog` reading its file. Deterministic.

### Reference fixture `MINI` (used by the ACs)
```json
{
  "courses": {
    "CSE 142":  {"title": "Intro I",  "credits": 4, "prereqs": [], "offered": ["AU","WI","SP","SU"], "offered_verified": true},
    "CSE 143":  {"title": "Intro II", "credits": 5, "prereqs": [["CSE 142"]], "offered": ["AU","WI","SP","SU"], "offered_verified": true},
    "MATH 124": {"title": "Calc I",   "credits": 5, "prereqs": [], "offered": ["AU","WI","SP"], "offered_verified": true},
    "MATH 125": {"title": "Calc II",  "credits": 5, "prereqs": [["MATH 124"]], "offered": ["AU","WI","SP"], "offered_verified": true},
    "CSE 311":  {"title": "Found I",  "credits": 4, "prereqs": [["CSE 143"], ["MATH 125"]], "offered": ["AU","WI","SP"], "offered_verified": true},
    "CSE 332":  {"title": "Data Abs", "credits": 4, "prereqs": [["CSE 311"]], "offered": ["AU","WI","SP"], "offered_verified": true},
    "CSE 344":  {"title": "Data Mgmt","credits": 4, "prereqs": [["CSE 143"]], "offered": ["AU","WI","SP"], "offered_verified": true},
    "CSE 421":  {"title": "Algos",    "credits": 3, "prereqs": [["CSE 332"]], "offered": ["AU"], "offered_verified": false}
  },
  "degree": {
    "name": "Mini CS",
    "requirements": [
      {"type": "all_of", "courses": ["CSE 311", "CSE 332"]},
      {"type": "n_of", "n": 1, "courses": ["CSE 421", "CSE 344"]}
    ]
  }
}
```
Notation below: `Q(term, [courses], credits)` = `PlannedQuarter`. `PRE4` = `["CSE 142", "CSE 143", "MATH 124", "MATH 125"]`.

## Acceptance Criteria

### Correct behavior
- AC-1: `make_plan(MINI, "AU2026", "AU2028")` returns `degree_name == "Mini CS"`, `total_credits == 30`, `ignored_completed == ()`, quarters: `Q(AU2026,[CSE 142, MATH 124],9)`, `Q(WI2027,[CSE 143, MATH 125],10)`, `Q(SP2027,[CSE 311],4)`, `Q(AU2027,[CSE 332],4)`, `Q(WI2028,[],0)`, `Q(SP2028,[],0)`, `Q(AU2028,[CSE 421],3)`. (n_of tie on cost → first listed, CSE 421; interior empty quarters are kept; a prereq taken in the same quarter does not count.)
- AC-2: `make_plan(MINI, "AU2026", "AU2028", max_credits=9)` → quarters `Q(AU2026,[CSE 142, MATH 124],9)`, `Q(WI2027,[CSE 143],5)`, `Q(SP2027,[MATH 125],5)`, `Q(AU2027,[CSE 311],4)`, `Q(WI2028,[CSE 332],4)`, `Q(SP2028,[],0)`, `Q(AU2028,[CSE 421],3)`; `total_credits == 30`.
- AC-3: `make_plan(MINI, "AU2026", "AU2028", completed=["CSE 142"], max_credits=5)` → `Q(AU2026,[MATH 124],5)`, `Q(WI2027,[CSE 143],5)`, `Q(SP2027,[MATH 125],5)`, `Q(AU2027,[CSE 311],4)`, `Q(WI2028,[CSE 332],4)`, `Q(SP2028,[],0)`, `Q(AU2028,[CSE 421],3)`; `total_credits == 26`. (Height beats id: MATH 124 height 5 before CSE 143 height 4.)
- AC-4: `make_plan(MINI, "WI2027", "AU2028", completed=PRE4)` → exactly 3 quarters `Q(WI2027,[CSE 311],4)`, `Q(SP2027,[CSE 332],4)`, `Q(AU2027,[CSE 421],3)` (trailing empty quarters dropped); `total_credits == 11`.
- AC-5: `make_plan(MINI, "WI2027", "SP2027", completed=PRE4 + ["CSE 344"])` → `Q(WI2027,[CSE 311],4)`, `Q(SP2027,[CSE 332],4)`; CSE 421 is not planned (n_of already satisfied).
- AC-6: `make_plan(MINI, "AU2026", "AU2026", completed=["CSE 311", "CSE 332", "CSE 344"])` → `quarters == ()`, `total_credits == 0`.
- AC-7 (n_of picks lowest cost): MINI with requirements replaced by `[{"type":"n_of","n":1,"courses":["CSE 421","CSE 344"]}]`; `make_plan(cat, "AU2026", "WI2027", completed=["CSE 142"])` → `Q(AU2026,[CSE 143],5)`, `Q(WI2027,[CSE 344],4)`.
- AC-8 (credits requirement): MINI with requirements `[{"type":"credits","min":7,"courses":["CSE 421","CSE 344","CSE 332"]}]`; `make_plan(cat, "AU2026", "AU2026", completed=PRE4 + ["CSE 311"])` → single quarter `Q(AU2026,[CSE 332, CSE 344],8)`.
- AC-9 (double counting): MINI with requirements `[{"type":"all_of","courses":["CSE 332"]}, {"type":"credits","min":4,"courses":["CSE 332","CSE 344"]}]`; `make_plan(cat, "AU2026", "AU2026", completed=PRE4 + ["CSE 311"])` → `Q(AU2026,[CSE 332],4)` only.
- AC-10 (OR group picks first listed): MINI plus course `"CSE 123": {"title":"Intro III","credits":4,"prereqs":[],"offered":["AU","WI","SP"],"offered_verified":true}`, CSE 311 prereqs changed to `[["CSE 123","CSE 143"],["MATH 125"]]`, requirements `[{"type":"all_of","courses":["CSE 311"]}]`. With `completed=["MATH 124","MATH 125"]`, `make_plan(cat,"AU2026","SP2027", completed=...)` → `Q(AU2026,[CSE 123],4)`, `Q(WI2027,[CSE 311],4)`. With `completed=["MATH 124","MATH 125","CSE 143"]` → `Q(AU2026,[CSE 311],4)` only.
- AC-11 (normalization + ignored): `make_plan(MINI, "AU2026", "AU2028", completed=["  cse   142 ", " engl  131", "ENGL 131"])` → `ignored_completed == ("ENGL 131",)`, first quarter `Q(AU2026,[CSE 143, MATH 124],10)`.
- AC-12 (summer): catalog with one course `"CSE 142"` (credits 4, prereqs `[]`, offered `["SU"]`) and requirements `[{"type":"all_of","courses":["CSE 142"]}]`: `make_plan(cat,"SP2027","AU2027", include_summer=True)` → `Q(SP2027,[],0)`, `Q(SU2027,[CSE 142],4)`.
- AC-13: `MINI_cat.unlocks("CSE 143") == ["CSE 311", "CSE 344"]`; `unlocks(" cse 421 ") == []`; `degree_name == "Mini CS"`.
- AC-14: `make_plan(MINI, "WI2027", "AU2028", completed=PRE4).to_dict() == {"degree_name":"Mini CS","quarters":[{"term":"WI2027","courses":["CSE 311"],"slots":[],"credits":4},{"term":"SP2027","courses":["CSE 332"],"slots":[],"credits":4},{"term":"AU2027","courses":["CSE 421"],"slots":[],"credits":3}],"ignored_completed":[],"total_credits":11}` and `json.dumps` of it succeeds.
- AC-15: `load_catalog(path)` on a file containing MINI (plus an extra top-level `"source"` key and an extra `"notes"` key on a course) returns a catalog for which AC-1 holds.
- AC-16: calling `make_plan` twice with identical arguments returns equal `Plan`s; a `completed` list passed in is unchanged afterwards; `parse_catalog` does not mutate its input dict.

### Invalid input / error behavior
- AC-17: `make_plan(MINI, "AU2026", "SP2028")` raises `InfeasiblePlanError` with `unscheduled == ("CSE 421",)` (only offered AU).
- AC-18: AC-12's catalog with `include_summer=False`, `make_plan(cat,"SP2027","AU2027")` → `InfeasiblePlanError`, `unscheduled == ("CSE 142",)`.
- AC-19: MINI with `max_credits=4` and window `AU2026`–`AU2030` → `InfeasiblePlanError` (5-credit courses never fit); `unscheduled` contains `"CSE 143"`, `"MATH 124"`.
- AC-20: `InputError` for each of: `start` ∈ {`"FA2026"`, `"AU26"`, `"au2026"`, `"AU1999"`, `"WI2100"`, `""`}; `start="SP2027", graduate_by="WI2027"`; `include_summer=False` with `start="SU2027"` or `graduate_by="SU2027"`; `completed="CSE 142"`; `completed=["CSE 142", 142]`; `max_credits` ∈ {0, 21, 15.0, True}; `include_summer="yes"`.
- AC-21: `cat.unlocks("CSE 999")` raises `InputError`.
- AC-22: `parse_catalog` raises `CatalogError` for MINI modified by each of: missing `"courses"`; missing `"degree"`; `"courses": {}`; non-dict top level (e.g. a list); a prereq id not in courses; CSE 142 prereqs `[["CSE 142"]]` (self); cycle (CSE 142 prereqs `[["CSE 143"]]`); empty group `[[]]`; `offered: ["FA"]`; `offered: []`; `offered: ["AU","AU"]`; `credits` ∈ {0, 11, 4.0, true}; missing `title`; empty `title`; missing `offered_verified`; course id `"cse 142"` (not normalized); requirement type `"any_of"`; empty `requirements`; requirement `courses: []`; duplicate id within a requirement's `courses`; requirement course not in catalog; `n_of` with `n` ∈ {0, 3} for a 2-course list; `credits` requirement with `min` greater than the listed courses' credit sum; `min: 0`.
- AC-23: `load_catalog` on a missing path raises `FileNotFoundError`; on a file containing `{not json` raises `CatalogError`.
- AC-24: every error above is an instance of `AdvisorError` (except `FileNotFoundError`).

### Edge cases / boundaries
- AC-25: `start == graduate_by` is allowed (AC-6, AC-8).
- AC-26: window size: `make_plan(MINI, "AU2026", "SP2034")` (exactly 24 non-summer quarters) does not raise `InputError`; `"AU2026"`–`"AU2034"` (25) raises `InputError`. With `include_summer=True`, `"AU2026"`–`"SU2032"` (24 quarters incl. summers) is accepted and `"AU2026"`–`"AU2032"` (25) raises `InputError`.
- AC-27: year bounds: `"WI2000"` and `"AU2099"` are accepted as `start`/`graduate_by`; `"AU1999"`, `"WI2100"` rejected.
- AC-28: `max_credits=1` and `max_credits=20` are accepted (no `InputError`); with `max_credits=20`, `make_plan(MINI,"AU2026","AU2028",max_credits=20)` gives first quarter `Q(AU2026,[CSE 142, MATH 124],9)`.
- AC-29: `credits` 1 and 10 are valid in a catalog; `n == len(courses)` valid; `min ==` sum of listed credits valid.
- AC-30: `completed` may be any iterable (tuple, set, generator) and may be empty.

### v2: gen-ed slots

**Fixture `MINI_GE`** = MINI plus the following changes:
- `"gen_ed": ["NSc","A&H"]` on CSE 142, `"gen_ed": ["NSc"]` on MATH 124 and on MATH 125;
- top-level:
  ```json
  "gen_ed": {"slot_credits": 5, "total_credits": 60, "categories": [
    {"code":"NSc","name":"Natural Sciences","credits":10},
    {"code":"A&H","name":"Arts and Humanities","credits":10},
    {"code":"DIV","name":"Diversity","credits":5}]}
  ```

Notation: `G(term, [courses], [slots], credits)` = `PlannedQuarter(term, courses, credits, slots)`. `E` = `"ELECTIVE"`. `C3` = `["CSE 311","CSE 332","CSE 344"]`.

Correct behavior:
- AC-31 (backward compatibility): every AC-1 … AC-30 still holds for catalogs without `gen_ed`. In every such plan, every quarter has `slots == ()`. Every `InfeasiblePlanError` from them has `unscheduled_slots == ()`. `MINI_cat.gen_ed_names == {}`.
- AC-32: `make_plan(MINI_GE, "AU2026", "AU2028")` →
  - quarters: `G(AU2026,[CSE 142, MATH 124],[A&H],14)`, `G(WI2027,[CSE 143, MATH 125],[A&H],15)`, `G(SP2027,[CSE 311],[DIV,E],14)`, `G(AU2027,[CSE 332],[E,E],14)`, `G(WI2028,[],[],0)`, `G(SP2028,[],[],0)`, `G(AU2028,[CSE 421],[],3)`;
  - `total_credits == 60`.
  - Why: the CSE 142 tie goes to NSc, the first in category order. MATH 124 and MATH 125 then cover the rest of NSc, so no NSc slots. A&H gets 2 slots and DIV 1. Electives: (60 − 30 − 15) / 5 = 3. Slots fill each quarter after its courses.
- AC-33 (largest-need rule; a course counting toward no category): `make_plan(MINI_GE, "AU2026", "AU2028", completed_credits={"NSc": 5})` →
  - quarters: `G(AU2026,[CSE 142, MATH 124],[A&H],14)`, `G(WI2027,[CSE 143, MATH 125],[A&H],15)`, `G(SP2027,[CSE 311],[DIV,E],14)`, `G(AU2027,[CSE 332],[E],9)`, `G(WI2028,[],[],0)`, `G(SP2028,[],[],0)`, `G(AU2028,[CSE 421],[],3)`;
  - `total_credits == 55`.
  - Why: CSE 142 goes to A&H (need 10 > 5), leaving A&H 6 → 2 slots. MATH 125 counts toward nothing. `TOTAL` defaults to 5.
- AC-34 (completed catalog courses count): `make_plan(MINI_GE, "WI2027", "AU2028", completed=PRE4)` →
  - exactly `G(WI2027,[CSE 311],[A&H,A&H],14)`, `G(SP2027,[CSE 332],[DIV,E],14)`, `G(AU2027,[CSE 421],[E,E],13)`;
  - `total_credits == 41`.
- AC-35 (TOTAL already met): `make_plan(MINI_GE, "AU2026", "AU2028", completed_credits={"TOTAL": 100})` →
  - `G(AU2026,[CSE 142, MATH 124],[A&H],14)`, `G(WI2027,[CSE 143, MATH 125],[A&H],15)`, `G(SP2027,[CSE 311],[DIV],9)`, `G(AU2027,[CSE 332],[],4)`, `G(WI2028,[],[],0)`, `G(SP2028,[],[],0)`, `G(AU2028,[CSE 421],[],3)`;
  - `total_credits == 45` (no ELECTIVE slots).
- AC-36 (nothing left): `make_plan(MINI_GE, "AU2026", "AU2026", completed=C3, completed_credits={"NSc":10,"A&H":10,"DIV":5,"TOTAL":60})` → `quarters == ()`, `total_credits == 0`.
- AC-37: `MINI_GE_cat.gen_ed_names == {"NSc":"Natural Sciences","A&H":"Arts and Humanities","DIV":"Diversity"}`, with keys in that order.
- AC-38: `to_dict()` of the AC-34 plan has `"slots": ["A&H","A&H"]` in its first quarter, and `json.dumps` of it succeeds.
- AC-39: `completed_credits` may be any `Mapping`, and is not mutated. `None` and `{}` give the same plan as omitting it.

Errors:
- AC-40 (slots don't fit): `make_plan(MINI_GE, "AU2026", "AU2026", completed=C3)` raises `InfeasiblePlanError`:
  - `unscheduled == ()`;
  - `unscheduled_slots == ("A&H","DIV","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE")`, because NSc, NSc and A&H fill the one quarter.
  
  With `max_credits=4`: `unscheduled_slots == ("NSc","NSc","A&H","A&H","DIV","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE")`.
- AC-41: `InputError` for `completed_credits` equal to each of:
  - `["A&H"]` (not a mapping);
  - `{"ART": 5}` (unknown key);
  - `{"A&H": -1}`, `{"A&H": 401}`, `{"A&H": 2.5}`, `{"A&H": True}`, `{"TOTAL": "5"}`;
  - `{"A&H": 5, "TOTAL": 4}` (TOTAL less than the sum of the categories);
  - `{"ELECTIVE": 5}`.
  
  Also `completed_credits={"TOTAL": 5}` with MINI (catalog without gen-ed).
- AC-42: `parse_catalog` raises `CatalogError` for MINI_GE modified by each of:
  - `slot_credits` ∈ {0, 11, 5.0, true};
  - `total_credits` ∈ {0, 401};
  - `categories: []`;
  - a duplicate category code;
  - a category code `"ELECTIVE"`, a category code `"TOTAL"`, or an empty code;
  - an empty `name`;
  - category `credits` ∈ {0, 101};
  - `gen_ed` not an object;
  - a course `gen_ed` tag not defined in the categories;
  - a duplicate tag on one course;
  - a course with `gen_ed` that is not a list.
  
  Also MINI (no top-level `gen_ed`) with `"gen_ed": ["NSc"]` on a course.

Edge cases:
- AC-43: boundaries accepted:
  - `completed_credits` values 0 and 400;
  - `{"A&H": 5, "TOTAL": 5}` (TOTAL equal to the sum);
  - `slot_credits` 1 and 10;
  - `total_credits` 1 and 400;
  - category `credits` 1 and 100;
  - a course with `"gen_ed": []`, or with the key absent, in MINI_GE.
- AC-44: a category whose remaining need is not a multiple of `slot_credits` rounds up. For example, a need of 6 gives 2 slots (see AC-33).

## Out of scope
Co-requisites, minimum grades, instructor permission, major admission, variable-credit courses, choosing specific gen-ed courses (slots are generic), one course counting toward more than one gen-ed category, college- or major-specific rules about which courses may count toward gen-ed, optimal (shortest) plans, transfer-credit mapping, any network access, HTTP API, UI.
