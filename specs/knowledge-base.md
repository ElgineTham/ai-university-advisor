# Spec: knowledge-base (UW CS B.S. documents → Chroma)

## Goal
Collect public UW CS B.S. documents, turn them and our verified course data into labeled text chunks, and load them into a local Chroma database with embeddings. A later spec (RAG backend) uses this database for hybrid search (BM25 + semantic) to answer student questions. This spec builds and stores the database. It does not search for answers or call an LLM.

## Interface Contract

### Environment
- Python ≥ 3.11, run from the project's virtual environment `.venv/` (already created by the orchestrator; `chromadb` is installed in it).
- New runtime dependencies, added to `pyproject.toml` `dependencies`: `chromadb` and the pin `tokenizers<1`. Chroma's default embedder breaks on tokenizers 1.x. No other new runtime dependencies.
- Package: `src/advisor/knowledge/` (import as `advisor.knowledge`). It must not import `fastapi`, `anthropic` or any network client. The only network access is Chroma's one-time download of its default embedding model, which happens only when no `embed` function is passed.

### Errors (`advisor.knowledge.errors`, also re-exported from `advisor.knowledge`)
- `KnowledgeError(Exception)`: the base class.
- `SourceError(KnowledgeError)`: a bad source document or descriptions file.
- `StoreError(KnowledgeError)`: a store problem, such as an embedder mismatch.
- `IngestError(KnowledgeError)`: an ingest-level problem, such as a duplicate chunk id.
- The message is always a non-empty string. Where noted, it must contain the file name or chunk id.

### Chunk (`advisor.knowledge.chunks.Chunk`)
A frozen dataclass with these fields:
| field | type | rule |
|---|---|---|
| `id` | str | Matches `^[a-z0-9]+(-[a-z0-9]+)*$`. Unique within an index. |
| `text` | str | Non-empty after strip. This is the text that gets embedded and searched. |
| `title` | str | Non-empty. A human-readable label for citations. |
| `source` | str | A URL starting with `https://`. |
| `type` | str | One of `"course_card"`, `"requirement"`, `"gen_ed"`, `"prose"`. |
| `degrees` | tuple[str, ...] | Non-empty, sorted, no duplicates. Each element is `"cs"` or `"all"`. |
| `course_id` | str \| None | Course id such as `"CSE 311"` for `course_card`, otherwise `None`. |

`Chunk.to_dict()` returns a dict with exactly these 7 keys. `degrees` is a list and the other values are unchanged.

### Structured chunks: `make_structured_chunks(catalog: dict, descriptions: dict) -> list[Chunk]`
(`advisor.knowledge.chunks`)
- `catalog` is the parsed JSON of `data/uw_cs_bs.json`, using its existing schema: `courses` is a dict id → `{title, credits, prereqs, offered, gen_ed, source, ...}`, plus `degree.requirements` and `gen_ed.categories`.
- `descriptions` is a dict course id → `{"description": str, "source": str}`. It may be missing courses.
- **Output order:** course cards sorted by course id (plain string sort), then requirement chunks in catalog order, then exactly one gen-ed chunk.
- **Course card**, one per course in `catalog["courses"]`:
  - `id`: the course id lowercased with the space replaced by `-`, plus `-card`. Example: `"CSE 311"` → `"cse-311-card"`.
  - `type`: `"course_card"`. `degrees`: `("cs",)`. `course_id`: the id. `title`: `"<ID> <course title>"`, for example `"CSE 311 Foundations of Computing I"`.
  - `source`: the course's `source` from the catalog.
  - `text`: exactly these lines joined by `"\n"`, in this order:
    ```
    <ID> <title>
    Credits: <credits>
    Prerequisites (prereqs): <prereq text>
    Unlocks: <unlocks text>
    Offered: <offered text>
    Gen-ed areas: <gen-ed text>
    Description: <description>
    ```
    - **Prereq text:** `prereqs` is a list of groups (AND of ORs). Each group's ids are joined with `" or "`. A group with more than one id is wrapped in parentheses, but only when there are 2 or more groups. Groups are joined with `" and "`. An empty list gives `None`. Examples:
      - `[["MATH 125","MATH 135"]]` → `MATH 125 or MATH 135`
      - `[["CSE 123","CSE 143"],["MATH 126","MATH 135"]]` → `(CSE 123 or CSE 143) and (MATH 126 or MATH 135)`
      - `[["CSE 332"],["MATH 208","AMATH 352"]]` → `CSE 332 and (MATH 208 or AMATH 352)`
    - **Unlocks text:** the ids of courses in the catalog whose `prereqs` contain this id in any group. Sorted by plain string sort, deduplicated, joined with `", "`. None gives `None`.
    - **Offered text:** the term names for `offered`, in the fixed order AU, WI, SP, SU, mapped to `Autumn`, `Winter`, `Spring`, `Summer` and joined with `", "`. Empty gives `None`.
    - **Gen-ed text:** for each code in the course's `gen_ed` (in its stored order), the category `name` from `catalog["gen_ed"]["categories"]`, joined with `"; "`. Empty gives `None`. Example: `["NSc","AoI"]` → `Natural Sciences; Areas of Inquiry (any of A&H, SSc, NSc)`.
    - **Description line:** the `description` from `descriptions` with surrounding whitespace stripped. If the course is missing from `descriptions`, the whole `Description:` line is left out, so the text has 6 lines.
- **Requirement chunk**, one per entry in `catalog["degree"]["requirements"]`, at index i (counting from 1):
  - `id`: `"cs-requirement-<i>"` with i zero-padded to 2 digits, for example `cs-requirement-01`.
  - `type`: `"requirement"`. `degrees`: `("cs",)`. `course_id`: `None`. `title`: `"CS B.S. requirement: <name>"`. `source`: `catalog["source"]["urls"][0]`.
  - `text`: three lines joined by `"\n"`:
    ```
    CS B.S. requirement: <name>
    Rule: <rule>
    Courses: <the requirement's course ids in stored order, joined by ", ">
    ```
    The rule depends on the requirement type:
    - `all_of` → `Take all of these courses.`
    - `n_of` → `Take <n> of these courses.`
    - `credits` → `Earn at least <min> credits from these courses.`
- **Gen-ed chunk** (exactly one):
  - `id`: `"uw-gen-ed-requirements"`. `type`: `"gen_ed"`. `degrees`: `("all",)`. `course_id`: `None`. `title`: `"UW general education requirements"`. `source`: `catalog["source"]["urls"][0]`.
  - `text`: lines joined by `"\n"`. The first line is `UW general education requirements:`. Then one line per category in stored order, written as `- <name> (<code>): <credits> credits`. The last line is `Total credits to graduate: <gen_ed.total_credits>`.
- Pure function: it never mutates its inputs and gives the same output for the same inputs.

### Source documents: `load_source(path) -> SourceDoc` and `load_sources(dir) -> list[SourceDoc]`
(`advisor.knowledge.chunks`)
- A source document is a UTF-8 `.md` file. It must start with a front-matter block:
  ```
  ---
  title: <non-empty text>
  source: <https:// URL>
  retrieved: <YYYY-MM-DD>
  degrees: <comma-separated list, each "cs" or "all">
  ---
  <markdown body>
  ```
  - All four keys are required and may appear in any order. Any other key causes a `SourceError`.
  - Values are stripped. `degrees` is split on commas, stripped, then deduplicated and sorted.
- `SourceDoc` is a frozen dataclass with fields `doc_id`, `title`, `source`, `retrieved`, `degrees` (a tuple) and `body`.
  - `doc_id` is the file name without `.md`. It must match the chunk id pattern.
  - `body` is the text after the closing `---` line, with leading and trailing whitespace stripped.
- `load_source` raises `SourceError`, with the file name in the message, when:
  - the front matter is missing or unclosed;
  - a key is missing, unknown or empty;
  - `source` doesn't start with `https://`;
  - `retrieved` is not a valid `YYYY-MM-DD` date;
  - a degree is not `cs` or `all`;
  - the body is empty;
  - the `doc_id` is invalid.
- `load_sources(dir)` loads every `*.md` directly in `dir`, ignoring other files and subfolders, sorted by file name. A missing directory raises `SourceError`. An empty directory returns `[]`.

### Prose chunking: `chunk_document(doc: SourceDoc, max_words: int = 300, overlap_words: int = 50) -> list[Chunk]`
- **Allowed values:** `max_words` must be an int ≥ 50, and `overlap_words` an int with 0 ≤ overlap_words < max_words. Anything else, including bools, raises `ValueError`.
- **Algorithm** (deterministic):
  1. **Sections.** Split `body` into sections at every line that starts with `#`. Such a line begins a new section, and its text with the leading `#`s and spaces stripped is that section's heading. Text before the first heading line forms a section with no heading. Sections that contain no paragraph text are dropped.
  2. **Paragraphs.** Within a section, excluding its heading line, paragraphs are separated by one or more blank lines (lines empty after strip). Each paragraph is stripped. Internal newlines are kept.
  3. **Words** are counted with `str.split()`.
  4. **Packing.** Go through the section's paragraphs in order:
     - If the current chunk plus the paragraph fits within `max_words`, append the paragraph to the current chunk.
     - Otherwise, flush the current chunk (if it's non-empty) and start a new one with this paragraph.
     - A paragraph longer than `max_words` on its own: flush the current chunk (if non-empty), then split the paragraph into word windows: window j covers words `[j*step, j*step + max_words)` where `step = max_words - overlap_words`. Windows stop once a window reaches the last word. Each window is its own chunk, and its words are joined with single spaces.
     - Chunks never cross sections.
  5. **Chunk text.** The text is `"<prefix>\n\n<content>"`.
     - The prefix is `"<doc.title> > <heading>"`, or just `doc.title` for a section without a heading.
     - Packed paragraphs in the content are joined with `"\n\n"`.
     - The prefix doesn't count toward `max_words`.
- **Output fields:**
  - `id`: `"<doc_id>-<n>"`, with n counting from 1 across the whole document and zero-padded to 3 digits, for example `allen-admissions-001`.
  - `type`: `"prose"`. `title`: `"<doc.title>"` if the chunk has no heading, otherwise `"<doc.title> > <heading>"`.
  - `source`, `degrees`: taken from the doc. `course_id`: `None`.

### Store: `advisor.knowledge.store.ChunkStore`
This is the only module that imports `chromadb`.
- `ChunkStore(path: str | os.PathLike, embed: Callable[[list[str]], list[list[float]]] | None = None, embedder_name: str | None = None)`
  - Opens, or creates, a persistent Chroma database at `path` with a single collection named `"uw_knowledge"`. Telemetry is turned off (`anonymized_telemetry=False`). The collection uses cosine distance.
  - If `embed` is `None`, Chroma's default embedding function is used, and `embedder_name` defaults to `"chroma-default"`.
  - If `embed` is given, `embedder_name` is required and must be a non-empty str. Otherwise it raises `ValueError`.
  - The embedder name is recorded in the collection's metadata when the collection is first created. Opening an existing collection whose recorded name differs from `embedder_name` raises `StoreError`, with both names in the message. Nothing is modified when that happens.
- `reset() -> None`: deletes all chunks. The collection then records the current `embedder_name`.
- `add(chunks: Sequence[Chunk]) -> None`:
  - Adds the chunks with their text, embeddings and all fields.
  - Raises `IngestError` naming the id if an id already exists in the store, or appears twice in `chunks`. In that case nothing from the call is added.
  - An empty sequence does nothing.
- `count() -> int`: the number of chunks.
- `get(chunk_id: str) -> Chunk | None`: the stored chunk, rebuilt exactly. `degrees` comes back as a tuple and `course_id` as `None` or a str. Returns `None` if the id is absent.
- `all_chunks(degree: str | None = None) -> list[Chunk]`: every chunk, sorted by id. With `degree`, only chunks where `degree in chunk.degrees` or `"all" in chunk.degrees`.
- `semantic_search(query: str, k: int, degree: str | None = None) -> list[tuple[str, float]]`:
  - Returns up to `k` pairs of `(chunk_id, similarity)`, with `similarity = 1 - cosine_distance`.
  - Sorted by similarity descending, then by id ascending.
  - Uses the same degree filter as `all_chunks`.
  - `k` must be an int ≥ 1, else `ValueError`. An empty or whitespace query raises `ValueError`. An empty store returns `[]`.
- `embedder_name` is a read-only property.
- Round-trip guarantee: for every added chunk `c`, `store.get(c.id) == c`. It also survives closing and reopening the store at the same path with the same embedder.

### Ingest: `advisor.knowledge.ingest`
- `build_index(catalog_path, descriptions_path, sources_dir, db_path, manifest_path, embed=None, embedder_name=None) -> IngestReport`. This is a full rebuild:
  1. Load the catalog JSON and the descriptions JSON (format below).
  2. `make_structured_chunks`.
  3. `load_sources`, then `chunk_document` with the defaults for each doc.
  4. Check that ids are unique across all chunks, else `IngestError` naming the id.
  5. Open `ChunkStore(db_path, embed, embedder_name)`, call `reset()`, then `add(all chunks)`.
  6. Write the manifest.
  - If any step before 5 fails, the store and manifest are left untouched.
  - The descriptions file is JSON of the form `{"<course id>": {"description": str, "source": "https://..."}}`. If it's missing, isn't an object, or an entry is malformed (missing or empty description, or a non-https source), raise `SourceError` naming the course id or the file.
- **Manifest:** a UTF-8 JSON Lines file. There's one line per chunk, `json.dumps(chunk.to_dict(), ensure_ascii=False, sort_keys=True)`, in the order structured chunks then prose chunks (docs in file-name order), and a trailing newline. It's a human-readable copy, used for writing the answer key and for spot checks. It isn't read by the store.
- `IngestReport` is a frozen dataclass with fields `total`, `course_cards`, `requirements`, `gen_ed` and `prose` (ints), `sources` (number of source docs) and `embedder_name`.
- **CLI:** `python -m advisor.knowledge.ingest` with optional flags `--catalog` (default `data/uw_cs_bs.json`), `--descriptions` (default `data/knowledge/course_descriptions.json`), `--sources` (default `data/knowledge/sources`), `--db` (default `data/knowledge/chroma`) and `--manifest` (default `data/knowledge/chunks.jsonl`).
  - Relative defaults resolve against the project root: `Path(__file__).resolve().parents[3]`.
  - It uses the default embedder.
  - On success it prints one summary line containing the total and each per-type count, and exits 0.
  - On a `KnowledgeError` it prints the message to stderr and exits 1.
- Determinism: running twice on the same inputs gives a byte-identical manifest and the same set of ids in the store.

### Real data (developer collects)
- `data/knowledge/course_descriptions.json`: a catalog description for **every one** of the 103 course ids in `data/uw_cs_bs.json`. Each is taken from the public UW course catalog (`https://www.washington.edu/students/crscat/...`), with `source` set to that catalog page URL. Use the text as published, with no paraphrasing.
- `data/knowledge/sources/`: public pages saved as `.md` snapshots with front matter, cleaned of navigation, footers and scripts. The headings and paragraphs from the page are kept. Required files (each from the most relevant official page, with `degrees: cs` unless stated):
  - `allen-degree-requirements.md`: the Allen School's CS B.S. degree requirements page.
  - `allen-admissions.md`: how students are admitted to the Allen School CS major. This covers direct-to-major admission from high school and admission for current UW and transfer students.
  - `allen-advising.md`: Allen School undergraduate advising. This covers how to contact advisers and common policies or FAQs found on the official advising pages.
  - `uw-gen-ed.md`: UW general education requirements, from the official UW page. Uses `degrees: all`.
  - Optional additional public Allen School or UW pages relevant to CS B.S. students, such as capstones, the course overview or registration/add codes.
  - Only public pages; nothing behind a login. Use the page text as published. If a required page can't be found, stop and report it rather than inventing content.
- `data/knowledge/sources.verification.md`: a short table listing each source file (and the descriptions file) with its URL, retrieval date, and notes on anything omitted or uncertain.
- `data/knowledge/chunks.jsonl`: the manifest produced by running the CLI on the real data.

### Independent verification (a second developer, run after the first finishes)
A separate developer, who did not collect the data, checks it against the **live official pages**. The goal is accuracy and completeness against official UW and Allen School sources. Popularity is not a criterion: unofficial sites (forums, blogs, third-party course sites) may be used only as hints to find an official page that was missed. Their text is never copied into the knowledge base.
- For every file in `data/knowledge/sources/`:
  - Re-open its `source` URL fresh.
  - Confirm the page is the right official page for the topic.
  - Confirm the snapshot contains the page's substantive text (requirements, rules, dates, numbers, contact routes) with nothing paraphrased, invented or materially missing. Navigation and footers being removed is expected.
- For every entry in `course_descriptions.json`: confirm the description matches the live UW catalog text for that course.
- Look for any **official** page that clearly covers CS B.S. student questions and that's missing (for example capstones, registration/add-code policy, or the transfer-student page). Add it as an optional source, or flag it.
- Fix every mismatch in place, then rerun the ingest CLI so `chunks.jsonl` is current.
- Write `data/knowledge/verification.md`:
  - a table with one row per source file and one row per course description (103 rows, which may be grouped as `OK` where all match);
  - each row has a status of exactly `OK`, `FIXED` (with a one-line description of the change) or `FLAG` (an uncertain or conflicting official source, left for the user to decide);
  - a final line `Summary: <n> OK, <n> FIXED, <n> FLAG`.
- The verifier only edits files under `data/knowledge/`. It doesn't change code.
- `.gitignore`: add `data/knowledge/chroma/`. The database is a build artifact that the CLI regenerates.

### Test command and file layout
- Test command: `.venv/bin/python -m pytest tests/corpus -p no:cacheprovider`. In the sandbox, prefix it with `PYTHONDONTWRITEBYTECODE=1`.
- Tests must not download a model or use the network. They pass their own deterministic `embed` function and use temporary directories for databases. A test that depends on real data reads the real files in `data/` but uses a fake embedder.
- Implementation (developer): `src/advisor/knowledge/` (all modules), `data/knowledge/`, `pyproject.toml`, `.gitignore`.
- Tests (tester): `tests/corpus/` (including any conftest or fixtures).
- Existing tests in `tests/planner`, `tests/uw_cs_data` and `tests/api` must keep passing.

## Acceptance Criteria

The fixture **MINI_CAT** is a catalog dict that the tester can write inline. It has `source.urls = ["https://example.edu/req"]` and these courses:
- `"CSE 121"`: Intro I, 4 credits, prereqs `[]`, offered `["AU","WI","SP","SU"]`, gen_ed `[]`.
- `"CSE 122"`: Intro II, 4 credits, prereqs `[["CSE 121"]]`, offered `["WI","AU"]`, gen_ed `[]`.
- `"CSE 311"`: Foundations of Computing I, 4 credits, prereqs `[["CSE 122","CSE 143"],["MATH 126"]]`, offered `["SP"]`, gen_ed `["RSN"]`.
- `"PHYS 121"`: Mechanics, 5 credits, prereqs `[]`, offered `[]`, gen_ed `["NSc","AoI"]`.

Every course has source `https://example.edu/cse`. The degree requirements are:
- `{name:"Intro", type:"all_of", courses:["CSE 121","CSE 122"]}`
- `{name:"Theory", type:"n_of", n:1, courses:["CSE 311"]}`
- `{name:"Science", type:"credits", min:5, courses:["PHYS 121"]}`

`gen_ed` is `{slot_credits:5, total_credits:180, categories:[{code:"RSN",name:"Reasoning",credits:5},{code:"NSc",name:"Natural Sciences",credits:20},{code:"AoI",name:"Areas of Inquiry (any of A&H, SSc, NSc)",credits:15}]}`.

**MINI_DESC** is `{"CSE 311": {"description": "  Logic and proofs. ", "source": "https://example.edu/cse"}}`.

### Correct behavior
- AC-1: `make_structured_chunks(MINI_CAT, MINI_DESC)` returns 8 chunks with ids in this order: `cse-121-card, cse-122-card, cse-311-card, phys-121-card, cs-requirement-01, cs-requirement-02, cs-requirement-03, uw-gen-ed-requirements`.
- AC-2: The `cse-311-card` text is exactly:
  `"CSE 311 Foundations of Computing I\nCredits: 4\nPrerequisites (prereqs): (CSE 122 or CSE 143) and MATH 126\nUnlocks: None\nOffered: Spring\nGen-ed areas: Reasoning\nDescription: Logic and proofs."`
  Its title is `"CSE 311 Foundations of Computing I"`, type `course_card`, degrees `("cs",)`, course_id `"CSE 311"` and source `https://example.edu/cse`.
- AC-3: The `cse-121-card` text is exactly
  `"CSE 121 Intro I\nCredits: 4\nPrerequisites (prereqs): None\nUnlocks: CSE 122\nOffered: Autumn, Winter, Spring, Summer\nGen-ed areas: None"`.
  It has 6 lines and no Description line. The `cse-122-card` has `Unlocks: CSE 311` and `Offered: Autumn, Winter` (fixed term order, not stored order). The `phys-121-card` has `Offered: None` and `Gen-ed areas: Natural Sciences; Areas of Inquiry (any of A&H, SSc, NSc)`.
- AC-4: A single group with 2 ids gives no parentheses: prereqs `[["MATH 125","MATH 135"]]` → `Prerequisites (prereqs): MATH 125 or MATH 135`. Two groups `[["CSE 332"],["MATH 208","AMATH 352"]]` → `CSE 332 and (MATH 208 or AMATH 352)`. Unlocks are deduplicated, so a course that lists the same prereq in two groups appears once.
- AC-5: The requirement chunks are as follows.
  - `cs-requirement-01` text is `"CS B.S. requirement: Intro\nRule: Take all of these courses.\nCourses: CSE 121, CSE 122"`.
  - `cs-requirement-02` has `Rule: Take 1 of these courses.`
  - `cs-requirement-03` has `Rule: Earn at least 5 credits from these courses.`
  - All three have source `https://example.edu/req`, type `requirement` and title `"CS B.S. requirement: <name>"`.
- AC-6: The `uw-gen-ed-requirements` text is exactly
  `"UW general education requirements:\n- Reasoning (RSN): 5 credits\n- Natural Sciences (NSc): 20 credits\n- Areas of Inquiry (any of A&H, SSc, NSc) (AoI): 15 credits\nTotal credits to graduate: 180"`.
  Its degrees are `("all",)` and its type is `gen_ed`.
- AC-7: `make_structured_chunks` does not mutate its inputs (a deep copy compares equal afterwards), and two calls return equal lists.
- AC-8: Loading a file `admissions-faq.md` with front matter `title: Admissions FAQ`, `source: https://example.edu/adm`, `retrieved: 2026-12-01` and `degrees: cs, all` gives a `SourceDoc` with `doc_id="admissions-faq"`, `degrees=("all","cs")` and the body stripped. The keys may be in any order.
- AC-9: A doc (doc_id `admissions-faq`, title `T`) with a body of `"Intro para.\n\n# How to apply\nStep one.\n\nStep two.\n\n## Deadlines\nFeb 15."` with title `T` and the defaults gives 3 chunks:
  - `admissions-faq-001`, text `"T\n\nIntro para."`, title `"T"`;
  - `admissions-faq-002`, text `"T > How to apply\n\nStep one.\n\nStep two."`, title `"T > How to apply"`;
  - `admissions-faq-003`, text `"T > Deadlines\n\nFeb 15."`.
- AC-10: Packing boundary at `max_words=50` and `overlap_words=0` (overlap is irrelevant to packing, but the default of 50 would be invalid at this size), in one section with title `T`:
  - Two paragraphs of 25 words each give **1** chunk (total exactly 50).
  - Paragraphs of 25 and 26 words give **2** chunks.
- AC-11: One 120-word paragraph (words `w1`…`w120`) with `max_words=50` and `overlap_words=10` gives 3 chunks:
  - words w1–w50;
  - words w41–w90;
  - words w81–w120.
  Each chunk's content is those words joined by single spaces, after the prefix. With `overlap_words=0`, a 100-word paragraph gives exactly 2 chunks (w1–w50, w51–w100).
- AC-12: Chunk ids are numbered across sections, are unique, and are zero-padded (`-001`, `-002`, …). Every prose chunk carries the doc's `source` and `degrees`, `type="prose"` and `course_id=None`.
- AC-13: Store round trip with a fake embedder:
  - Add all MINI chunks plus the AC-9 chunks to `ChunkStore(tmp, embed=fake, embedder_name="fake-v1")`.
  - `count()` equals the number added, and `get(id) == chunk` for every chunk (degrees is a tuple, course_id is `None` or a str).
  - After deleting the object and reopening at the same path with the same name, the same holds.
- AC-14: `all_chunks()` returns all chunks sorted by id. `all_chunks("cs")` includes chunks labeled `("cs",)`, `("all",)` and `("all","cs")`. A chunk labeled only `("all",)` is included for any degree string, such as `"bio"`. A `("cs",)` chunk is excluded from `all_chunks("bio")`.
- AC-15: `semantic_search` uses an embedder that maps text to a vector by keyword. For example, texts containing "logic" map to `[1,0,0]`, "apply" to `[0,1,0]`, and others to `[0,0,1]`.
  - With that embedder, the query "logic" returns the logic chunk first, with similarity ≈ 1.0 (within 1e-6).
  - Results are sorted by similarity descending, with ties broken by id ascending.
  - `k` caps the number of results.
  - The degree filter applies: with `degree="bio"`, only `"all"` chunks come back.
- AC-16: `build_index` on temp files works as follows. The inputs are the MINI_CAT file, the MINI_DESC file and a sources dir holding one file `admissions-faq.md` with the AC-8 front matter and the AC-9 body.
  - It returns an `IngestReport` with `course_cards=4, requirements=3, gen_ed=1, prose=3, sources=1, total=11`.
  - The manifest has 11 lines. Each line is valid JSON with exactly the 7 Chunk keys, and the order is structured then prose.
  - The store `count()` is 11.
  - Running it again gives a byte-identical manifest and count 11 (a full rebuild with no duplicates).
- AC-17: After `build_index` with `embedder_name="fake-v1"`, reopening the same db with `embedder_name="fake-v2"` raises `StoreError`, and the message contains both names. A store reopened afterwards with `"fake-v1"` still has 11 chunks.

### Invalid input / error behavior
- AC-18: `load_source` raises `SourceError`, with the file name in the message, for each of these cases:
  - no front matter;
  - an unclosed front matter;
  - missing `title`, `source`, `retrieved` or `degrees` (each case separately);
  - an unknown key `author`;
  - an empty `title`;
  - `source: http://example.edu`;
  - `retrieved: 2026-13-01`;
  - `retrieved: yesterday`;
  - `degrees: cs, bio`;
  - an empty body;
  - a file named `Bad Name.md`.
- AC-19: `load_sources` raises `SourceError` on a missing directory. It returns `[]` for an empty directory. It ignores `notes.txt` and subfolders, and returns docs sorted by file name.
- AC-20: `chunk_document` raises `ValueError` for:
  - `max_words` of 49, 0, -1, `50.0` or `True`;
  - `overlap_words` of -1, or equal to `max_words`;
  - `overlap_words` of `True`.
  `max_words=50` with `overlap_words=49` is accepted.
- AC-21: `ChunkStore` raises `ValueError` when `embed` is given and `embedder_name` is `None` or `""`. `semantic_search` raises `ValueError` for `k` of 0, -1 or `2.0`, and for queries `""` or `"   "`.
- AC-22: `add` raises `IngestError` naming the duplicate id in two cases. In both, `count()` is unchanged afterwards:
  - a list containing the same id twice;
  - an id already in the store.
- AC-23: Start from a successful `build_index` (11 chunks and a manifest). Each of the following later calls raises an error and leaves the store and manifest untouched: the manifest is byte-identical and the store count is still 11.
  - a descriptions file that is not valid JSON raises `SourceError`;
  - a descriptions entry with an empty description raises `SourceError` naming that course id;
  - a descriptions entry with an `http://` source raises `SourceError` naming that course id;
  - a missing descriptions file raises `SourceError`;
  - a sources dir containing a malformed doc (no front matter) raises `SourceError` naming that file.
- AC-24: The CLI with `--sources` pointing to a missing directory prints an error to stderr and exits with code 1 (run as a subprocess with the venv Python, with temp paths for `--db` and `--manifest`).

### Edge cases
- AC-25: A course whose `prereqs` lists an id not in the catalog, such as `MATH 126` in MINI, still shows it in Prerequisites. That id gets no card, and `Unlocks` of other cards only contains ids in the catalog.
- AC-26: A body made only of headings (no paragraph text) gives `[]`. A body with no headings gives chunks all titled `doc.title`. Unicode text, such as `"Café — naïve résumé"`, round-trips unchanged through chunking, the store and the manifest (the manifest uses `ensure_ascii=False`).
- AC-27: A section whose paragraphs total exactly `max_words` gives one chunk. A single paragraph of exactly `max_words` words gives one chunk and is not windowed. A paragraph of `max_words + 1` words with `overlap_words=0` gives 2 chunks, and the second contains exactly 1 word.
- AC-28: Real data (fake embedder; files read from `data/`). Calling `build_index` with the real catalog, the real descriptions, the real sources and temp db/manifest paths:
  - succeeds;
  - `course_cards == 103`;
  - `requirements == 8`;
  - `gen_ed == 1`;
  - `prose ≥ 10`;
  - `sources ≥ 4`.
- AC-29: Real data files:
  - `course_descriptions.json` has an entry for every course id in `data/uw_cs_bs.json`, with no extra ids, and each description is ≥ 40 characters.
  - The sources folder contains the 4 required file names, and each loads with `load_source`. `uw-gen-ed.md` has degrees `("all",)`; the other three have `("cs",)`.
  - Every source's `source` URL is on `washington.edu` or a subdomain of it.
- AC-30: The committed `data/knowledge/chunks.jsonl` equals the manifest produced by `build_index` on the real data, compared line by line. (This proves the committed copy is current.)
- AC-31: Real-data spot checks on the generated chunks:
  - `cse-311-card` text contains `Prerequisites (prereqs): (CSE 123 or CSE 143) and (MATH 126 or MATH 135)` and `Offered: Autumn, Winter, Spring, Summer`;
  - `cse-123-card` text contains `Unlocks:` followed by a list that includes `CSE 311`;
  - every course card has a `Description:` line.
- AC-32: `data/knowledge/verification.md` exists. Every file in `data/knowledge/sources/` is named in it. Every data row of its table has exactly one cell whose text begins with the whole word `OK`, `FIXED` or `FLAG` (a word boundary follows, so `OK.`, `OK —` and `FIXED:` all count, but `OKAY` does not). It ends with a line matching `^Summary: \d+ OK, \d+ FIXED, \d+ FLAG$`.

## Out of scope
- Searching, BM25, RRF, answer generation, LLM calls, `/ask` and evaluation (all in the RAG backend spec).
- Incremental or partial updates. Ingest is always a full rebuild.
- Degrees other than CS (the labels support them later).
- Scheduled re-scraping or detecting page changes.
- Pages behind a login, PDFs and images.
