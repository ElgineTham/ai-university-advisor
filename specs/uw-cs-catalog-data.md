# Spec: UW CS Catalog Data

## Goal
Produce `data/uw_cs_bs.json`: a snapshot of the University of Washington Paul G. Allen School **Computer Science B.S.** major requirements, copied by hand from official public UW web pages into the catalog format defined in `specs/planner-engine.md`, together with a per-course verification report. This is the planner's real input data. Every fact must trace to a page fetched during this work, never to model memory.

## Interface Contract

### Process (two developers, sequential)
1. **Builder (developer #1)**: fetches official pages, writes `data/uw_cs_bs.json`, and writes a draft `data/uw_cs_bs.verification.md` with every course marked `UNCHECKED`.
2. **Verifier (developer #2)**: independently re-fetches the source page for **every** course and every degree requirement (for offered quarters, it re-reads the saved Time Schedule files instead). Compares title, credits, prereqs and offered quarters. **Fixes** each discrepancy directly in the JSON and records it. Rewrites the report so that every course has a final status of `OK`, `FIXED` or `UNVERIFIABLE`. No `UNCHECKED` rows may remain.
- Neither developer may fill in a fact from memory. If a page can't be fetched, that developer stops and reports the failure instead of guessing.

### Sources
- Degree requirements: the Allen School's official CS B.S. requirements page, `https://www.cs.washington.edu/academics/undergraduate/degree-requirements/`, and the current CS requirements PDF it links to on `https://s3-us-west-2.amazonaws.com/www-cse-public/...`. Related Allen School pages (the course lists, capstones) may also be used.
- Course titles, credits, prerequisites: the UW General Catalog course descriptions, `https://www.washington.edu/students/crscat/<dept>.html` (e.g. `cse.html`, `math.html`). These are public.
- Offered quarters: the UW Time Schedule needs a UW login, so it is **not** fetched live. Saved copies (saved 2026-12-19 from the user's logged-in browser) are at `~/Downloads/uw-timeschd/uwts-<QTR>-<dept>.html`. Quarters: `AUT2026`, `WIN2027`, `SPR2026`, `SUM2026`. Depts: `cse`, `math`, `stat`, `phys`, `chem`, `biology`, `ee`. Read these local files only. Don't try to fetch Time Schedule pages. In the JSON and the report, cite them by their public URL form, `https://www.washington.edu/students/timeschd/<QTR>/<dept>.html`. Courses from any other department (e.g. AMATH, BIOEN, CHEM E) have no saved schedule, so they get the default offered value (see Transcription rules).

### URL rule
A URL is **allowed** if either:
- its scheme is `https` and its host is `washington.edu` or ends with `.washington.edu`, **or**
- it starts with exactly `https://s3-us-west-2.amazonaws.com/www-cse-public/` and its path ends with `.pdf` (the Allen School's requirement PDFs).

No other URL is allowed anywhere in the JSON or the report.

### File layout
- Implementation (developer-owned): `data/` — exactly `data/uw_cs_bs.json` and `data/uw_cs_bs.verification.md`.
- Tests (tester-owned): `tests/uw_cs_data/`.
- Test command (run from project root): `python3 -m pytest tests/uw_cs_data`
- Depends on the completed planner package from `specs/planner-engine.md` (`advisor.planner`, importable via the existing `pyproject.toml`). This spec does not modify `src/` or `pyproject.toml`.

### `data/uw_cs_bs.json` format
Must load with `advisor.planner.load_catalog` without error. In addition to the planner format:
- Top-level `"source"`: `{"urls": [str, ...], "fetched": "YYYY-MM-DD"}`. `urls` is non-empty, and every entry is an allowed URL (see URL rule). `fetched` is the date of the fetch (not in the future).
- Each course object has a `"source"` key: an allowed URL pointing to the page its title, credits and prereqs came from.
- Course ids match `^[A-Z]+( [A-Z]+)* \d{3}$` (e.g. `"CSE 311"`, `"A A 210"`).
- `degree.name` contains `"Computer Science"`.

### Transcription rules
- **Scope:** every requirement on the Allen School CS B.S. requirements page, including the required math, science, statistics and **CSE** elective requirements. Exclude:
  - UW-wide general education as `degree.requirements`. Gen-ed is modeled separately, in the `gen_ed` section (see "Gen-ed transcription (v2)");
  - the major's admission process;
  - **non-CSE technical/senior electives** (e.g. the approved AMATH, E E, MATH, STAT and INFO elective lists);
  - the honors math track (MATH 134/135/136 as alternatives to MATH 124/125/126);
  - AP- or test-based ways of meeting a requirement.

  List each excluded item under "Not modeled". Courses from these lists may still appear in the JSON if the closure rule pulls them in as prerequisites.
- **Closure:** every course referenced in a prereq group or a requirement must be in `"courses"`. A course that is only a prerequisite is included with its own catalog prereqs.
- **Non-course alternatives:**
  - If a prereq "or" group includes a placement test, an AP/IB/test score or a high-school course as one of its alternatives:
    - **Keep the group** (minus the non-course alternatives) if at least one of its remaining course alternatives appears in some degree requirement's `courses` list. Example: MATH 126's group "MATH 125, MATH 135 or AP BC" becomes `["MATH 125","MATH 135"]`, because MATH 125 is a degree requirement.
    - **Drop the whole group** (the prerequisite is treated as optional) if none of its course alternatives appears in any degree requirement's `courses` list. Example: CHEM 142's group "CHEM 110, placement exam or AP" is dropped, because CHEM 110 is not a degree requirement.
    - Either way, note the affected course in the report's Notes.
  - "Permission of instructor" and "or equivalent" alternatives are dropped on their own; the course alternatives in that group are kept.
  - Prereqs that name a course no longer in the current General Catalog are dropped and noted.
  - If no groups remain, the course gets `[]`.
- **Prereqs:** "A or B, and C" → `[["A","B"],["C"]]`. Minimum-grade conditions are dropped. A co-requisite or "may be taken concurrently" is treated as a regular prerequisite. Both are noted in the report.
- **Credits:** a fixed integer. For a variable-credit course (e.g. "1-5"), use the lowest value and note it in the report.
- **Offered:**
  - If the course's department has saved Time Schedule pages, `offered` is the term codes (`AU`, `WI`, `SP`, `SU`) of the saved quarters in which the course appears, in that order, with `offered_verified: true`.
  - If it appears in none of them, or its department has no saved pages, use `["AU","WI","SP"]` with `offered_verified: false`.
- **Elective lists:** "N credits from this list" → a `credits` requirement listing every course on the official list. An open-ended rule that can't be listed (e.g. "any 400-level CSE course") → list every matching course in the current General Catalog and note this in the report.
- Anything on the requirements page that can't be expressed in the format goes in the report's "Not modeled" section and is left out of the JSON.

### Gen-ed transcription (v2)
The planner's v2 format (`specs/planner-engine.md`, "Gen-ed extension") adds an optional top-level `gen_ed` section and per-course `gen_ed` tags. This data file **must** include them.

- **Sources:**
  - UW's official general education requirements pages on `washington.edu`, for example the registrar's or the General Catalog's gen-ed pages;
  - the requirements of the college that grants the CS B.S., as stated on official UW / Allen School pages.
  
  Every number must come from a fetched page, never from memory. UW revised its gen-ed rules recently, so use the rules that apply to students entering in the current catalog year, and say which ones in the report.
- **`gen_ed.categories`:**
  - One category for each requirement that can be expressed as "at least N credits of courses carrying designation X". Examples are Areas of Inquiry (A&H, SSc, NSc), English composition, additional writing, diversity and reasoning, whichever apply.
  - `code` = the designation exactly as it appears in General Catalog course entries (e.g. `"A&H"`, `"SSc"`, `"NSc"`, `"RSN"`, `"DIV"`), or a short code if the catalog uses none. `name` = the official name. `credits` = the official minimum.
  - Order the categories as the official page lists them.
- **`slot_credits`:** 5. **`total_credits`:** the official minimum credits to graduate (expected 180; take the number from the source).
- **Course tags:** each course's `gen_ed` = the designations in its General Catalog entry that match a defined category code, in catalog order. A course with none gets `[]`. The verifier checks the tags as part of each course row.
- **Areas of Inquiry "any" credits (v2.1):** UW requires 75 Areas of Inquiry credits: 20 each in A&H, SSc and NSc, plus 15 more from any of the three. The planner can't express "N credits from any of these designations", so it is modeled as an extra category:
  - It is placed immediately after the NSc category: `{"code": "AoI", "name": "Areas of Inquiry (any of A&H, SSc, NSc)", "credits": <official additional AoI credits beyond the 20/20/20; expected 15>}`.
  - Every course whose tags include `A&H`, `SSc` or `NSc` also gets `"AoI"` appended as its **last** tag. No other course gets `AoI`.
  - The report's `## Requirements` section gets a `- Gen-ed AoI (Areas of Inquiry (any of A&H, SSc, NSc)): ...` line that cites the College of Arts & Sciences page.
  - The "Not modeled" bullet about the extra 15 Areas of Inquiry credits is replaced by one noting the approximation: the planner assigns each course to one category greedily (largest remaining need), so it may label one more A&H/SSc/NSc/AoI slot than strictly needed, in place of an ELECTIVE slot. The total credits are unchanged.
  - Credits a student earned elsewhere beyond 20 in one area must be entered as `AoI` in `completed_credits`; the planner does not move them across automatically. Note this under "Not modeled".
- **Not modeled:** list here any gen-ed rule that can't be expressed that way, such as:
  - foreign-language proficiency;
  - limits on counting major or department courses toward Areas of Inquiry;
  - the fact that UW may let one course count toward several designations (the planner counts each course toward only one category, by design);
  - residency or upper-division credit rules;
  - minimum grades.

### `data/uw_cs_bs.verification.md` format
```markdown
# Verification: uw_cs_bs.json

Verified: YYYY-MM-DD

## Courses
| Course | Status | Notes | Source |
|---|---|---|---|
| CSE 311 | OK |  | https://www.washington.edu/students/crscat/cse.html |
| ... |

## Requirements
<one line per degree requirement: what it is, OK/FIXED, the source URL>

## Not modeled
<bullets, or "None">
```
- Exactly one row in the Courses table per course id in the JSON, with no extra rows.
- Status is one of `OK`, `FIXED`, `UNVERIFIABLE` (after verification; `UNCHECKED` exists only in the builder's draft).
- `FIXED` rows: Notes say what changed (old → new). `UNVERIFIABLE` rows: Notes say why.
- Source is an allowed URL (see URL rule).
- No cell may contain a `|` character, and each heading is on its own line.

## Acceptance Criteria

### Correct behavior
- AC-1: `data/uw_cs_bs.json` exists, is valid UTF-8 JSON, and `advisor.planner.load_catalog("data/uw_cs_bs.json")` returns without raising.
- AC-2: `source.urls` is a non-empty list, and every entry is an allowed URL per the URL rule. For example, `https://www.cs.washington.edu/x` and `https://s3-us-west-2.amazonaws.com/www-cse-public/ugrad/a.pdf` are allowed. `http://www.washington.edu/x`, `https://evilwashington.edu/x`, `https://s3-us-west-2.amazonaws.com/other-bucket/a.pdf` and `https://s3-us-west-2.amazonaws.com/www-cse-public/a.html` are not.
- AC-3: `source.fetched` parses as an ISO date `YYYY-MM-DD` and is not later than the date the test runs.
- AC-4: every course has a `source` URL that is allowed per the URL rule.
- AC-5: every course id matches `^[A-Z]+( [A-Z]+)* \d{3}$`.
- AC-6: `degree.name` contains `"Computer Science"`, and the degree has at least one `all_of` requirement.
- AC-7: no orphan courses. Every course id is either listed in some requirement, or is a transitive prerequisite (any group) of a listed course.
- AC-8: a new student can be planned in four years with a heavier load. `make_plan(load_catalog(path), "AU2026", "SP2030", completed=[], max_credits=18)` does not raise, and returns a `Plan` with `total_credits >= json["gen_ed"]["total_credits"]`.
- AC-9: `data/uw_cs_bs.verification.md` exists and contains the headings `## Courses`, `## Requirements`, `## Not modeled`.
- AC-10: the Courses table has exactly one row per course id in the JSON, with no ids missing and none extra.
- AC-11: every row's Status is one of `OK`, `FIXED`, `UNVERIFIABLE`. No `UNCHECKED` remains.
- AC-12: every `FIXED` or `UNVERIFIABLE` row has non-empty Notes. Every row's Source is allowed per the URL rule.

### Invalid / must not happen
- AC-13: checked directly on the raw JSON, without the loader: every course's `credits` is an integer from 1 to 10 (not a bool or float), and no course lists itself in its prereqs.
- AC-14: every URL anywhere in the JSON (all string values) or the report (found by regex `https?://\S+`, with trailing `.,;:)` stripped) is allowed per the URL rule. So no `http://` URLs and no other hosts.

### Edge cases
- AC-15: a course with `offered_verified: false` has `offered == ["AU","WI","SP"]` (the documented default).
- AC-16: the JSON contains no duplicate keys. The test parses with `object_pairs_hook` and fails on a duplicate.

### Gen-ed (v2)
- AC-17: the JSON has a top-level `gen_ed` object, with `slot_credits == 5`, `total_credits` an integer from 150 to 250, and at least 3 categories. `load_catalog` accepts it (see AC-1).
- AC-18: for every gen-ed category code `X`, the report's `## Requirements` section (from that heading up to the next `## ` heading) contains a line that starts with exactly `- Gen-ed X (`. Example: `- Gen-ed C (English Composition): ...`. A line for one code does not count for another, so "C" is not satisfied by a line about "CSE".
- AC-19: at least one course has a non-empty `gen_ed` list, and every course tag is a defined category code. The second part is checked on the raw JSON.
- AC-20: `Catalog.gen_ed_names` from `load_catalog` has exactly the codes of `gen_ed.categories`, in the same order.
- AC-21: Areas of Inquiry category. `gen_ed.categories` contains exactly one entry with `code == "AoI"`, `credits == 15` and `name == "Areas of Inquiry (any of A&H, SSc, NSc)"`, and it comes immediately after the `NSc` entry. On the raw JSON, for every course, `"AoI"` is in its tags if and only if the tags include at least one of `A&H`, `SSc` or `NSc`. When present, `"AoI"` is the last tag and appears once.
- AC-22: for the AC-8 plan (`"AU2026"`–`"SP2030"`, `max_credits=18`, no completed courses), recompute Areas of Inquiry coverage independently. Count credits of planned courses tagged `A&H`, `SSc` or `NSc` (each course once), plus 5 × the number of `A&H`, `SSc`, `NSc` and `AoI` slots. The result is at least 75, and at least one slot is `"AoI"`.

## Manual check (not automated, for the user)
Spot-check about 10 courses and every requirement against the catalog, especially the `FIXED` and `UNVERIFIABLE` rows and the "Not modeled" section.

## Out of scope
Automated or recurring scraping, other degrees or majors, choosing specific gen-ed courses, admission requirements, minimum grades, co-requisite semantics, historical catalogs, any changes to the planner.
