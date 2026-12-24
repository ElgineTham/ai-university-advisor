# Spec: Splitting courses from degrees

## Goal
One file holds both the CS requirements and the details of every course. Split it, so that several majors can share courses. This step covers CS only, and nothing a student sees may change.

## Interface Contract
Python, no new dependencies.

### 1. Data files
`data/uw_cs_bs.json` is replaced by:
- `data/degrees/cs.json`: the old file's `source`, `degree` and `gen_ed`, unchanged, without `courses`.
- `data/courses/<department>.json`, one per department: a JSON object from course id to the same course object as before. The department is the id without its number; the file name is the department in lowercase with spaces as underscores (`CHEM E 476` is in `chem_e.json`). Ids are sorted. No other keys.
- `data/uw_cs_bs.verification.md` moves to `data/degrees/cs.verification.md`, with file names in the text updated.
Files are UTF-8, indented by 1 space per level, like the old one, and end with a newline.

### 2. `advisor.catalog_files.read_catalog(path: str | os.PathLike) -> dict`
New module. Returns the whole catalog as one dict (`source`, `degree`, `courses`, `gen_ed`), as `parse_catalog` takes it.
- A file with a top-level `courses` key is returned as it is. This keeps single-file catalogs working (tests, `ADVISOR_CATALOG`).
- A file with `degree` but no `courses` is a degree file: `courses` is added from all `*.json` files in the `courses` folder next to the degree file's own folder (`<path>/../../courses/`), sorted by id.
- Any other content is returned as it is, so that the callers reject it as today.
- Errors are `advisor.planner.CatalogError`, with a message that names the file: invalid JSON or UTF-8, a missing or empty `courses` folder, a course file that isn't an object, a course in the wrong department's file, or a course in two files. A missing `path` stays `FileNotFoundError`.
- Reads files only. The result doesn't depend on the working directory or on the order of the files on disk.

### 3. Callers
`planner.load_catalog`, `api.create_app`, `Toolbox` and `knowledge.ingest` read catalogs through `read_catalog`. Their signatures and their own error types for bad files stay the same. The default path everywhere is `data/degrees/cs.json`. `make_plan`, `parse_catalog`, the prompts, the website and `eval/` don't change.

### File layout and commands
- Developer: `src/advisor/`, `data/courses/`, `data/degrees/`, `data/uw_cs_bs*`. Tester: `tests/`.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`

## Acceptance Criteria
### Correct behavior
- AC-1: `read_catalog("data/degrees/cs.json")` equals the old file's content exactly, including the order of the courses. The SHA-256 of `json.dumps(old, ensure_ascii=False)` (UTF-8), taken from the committed old file, is `28d32a78241022dcde1849a82a0c32559f0b1f304ee7e5c63689c8546b173f11`.
- AC-2: 103 courses in 11 department files, each course in exactly one file and in the right one.
- AC-3: All four callers work with the default path, from any working directory.
- AC-4: A single-file catalog gives the same result as before in all four callers.
- AC-5: The old file is gone, and nothing in `src/` refers to it.

### Invalid input
- AC-6: Each error in section 2 raises `CatalogError` naming the file, and `Toolbox`, `create_app`, `load_catalog` and `ingest` fail with the error types they use today.

### Edge cases
- AC-7: Departments with a space (`CHEM E`, `E E`), other files in the folder (such as `.md`), a degree file elsewhere with its own `courses` folder, and files read in any order.
- AC-8: A course that no requirement mentions still loads and can be looked up.

### Checked by the orchestrator session
- AC-9: Old and new version side by side: the same plans for thousands of random requests, the same answers from every tool and API endpoint for all 103 courses, and the same requests sent to Claude.

## Out of scope
- HCDE, the major button, overlaps, admission rules and suggested courses.
