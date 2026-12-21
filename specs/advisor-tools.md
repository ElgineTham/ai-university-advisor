# Spec: advisor-tools (3a)

## Goal
Give the future AI advisor four tools it can call: look up a course, list what a course unlocks, build a plan, and search the UW knowledge base. Each tool takes JSON input and returns JSON output, and the tools are tested deterministically, with no Claude calls. Spec 3b will add the agent loop that lets Claude choose among them.

## Interface Contract

### Module and import
- Language: Python 3.12. New package `src/advisor/tools/`, imported as `from advisor.tools import Toolbox, ToolResult, TOOL_NAMES`.
- It may reuse `advisor.planner` (`parse_catalog`, `make_plan`, `CatalogError`, `InputError`, `InfeasiblePlanError`) and `advisor.knowledge` (`ChunkStore`, `HybridRetriever`, `KnowledgeError`). It must not import `advisor.api`, and must not modify `advisor.api`, `advisor.planner` or `advisor.knowledge`.
- No new dependencies.

### `TOOL_NAMES`
`TOOL_NAMES: tuple[str, ...] = ("get_course", "get_unlocks", "make_plan", "search_knowledge")`, in that order.

### `ToolResult`
A frozen dataclass:
- `ok: bool`
- `content: dict`. It is always JSON-serializable with `json.dumps(content, allow_nan=False)`.
- When `ok` is False, `content` is exactly `{"error": <code>, "message": <non-empty str>}`.

### `Toolbox(catalog_path=None, descriptions_path=None, retriever=None)`
- `catalog_path`: str or PathLike. The default is `<project root>/data/uw_cs_bs.json`.
- `descriptions_path`: str or PathLike. The default is `<project root>/data/knowledge/course_descriptions.json`, a JSON object `{course_id: {"description": str, "source": str}}`.
- `retriever`: any object with `.retrieve(query: str) -> list[Retrieved]`, where `Retrieved` comes from `advisor.knowledge.retriever`. With None, a default retriever is built lazily on the first `search_knowledge` call (see below).
- `<project root>` means the repository root, located from the package's own file path and not from the current working directory.
- Construction reads both files eagerly.
  - A missing or unreadable file, invalid JSON, or a catalog that `parse_catalog` rejects raises `CatalogError` from `advisor.planner`.
  - A descriptions file that isn't an object of `{"description": str, "source": str}` also raises `CatalogError`.
  - A course in the catalog with no description entry is allowed. Its `description` and `source` come back as `null`.
- Construction never touches the knowledge base or the network.

### `Toolbox.schemas() -> list[dict]`
- Returns one dict per tool, in `TOOL_NAMES` order. Each dict has exactly the keys `name`, `description` and `input_schema`, which is the Anthropic tool format.
- `description` is a non-empty English string written for Claude. It says what the tool returns and when to use it.
  - get_course mentions prerequisites, credits and when the course is offered.
  - get_unlocks says it lists only the courses directly unlocked, not the whole chain.
  - make_plan says it needs a start quarter and graduation quarter in the `AU2026` format.
  - search_knowledge mentions admissions, degree requirements and policies.
- `input_schema` is a JSON Schema object with `"type": "object"`, `"properties"`, `"required"` and `"additionalProperties": false`. Its properties and required lists are exactly those in the table below.
- It returns a fresh deep copy on each call. Mutating the result doesn't affect later calls.

| Tool | Properties (JSON Schema type) | Required |
|---|---|---|
| get_course | `course_id`: string | `course_id` |
| get_unlocks | `course_id`: string | `course_id` |
| make_plan | `start`: string; `graduate_by`: string; `completed`: array of string; `max_credits`: integer; `include_summer`: boolean; `completed_credits`: object with integer values, or null | `start`, `graduate_by` |
| search_knowledge | `query`: string | `query` |

### `Toolbox.run(name, input) -> ToolResult`
- `run` never raises for any `name` or `input`. Every problem becomes `ok=False` with one of these codes:

| Code | When |
|---|---|
| `unknown_tool` | `name` isn't a str in `TOOL_NAMES` |
| `invalid_input` | `input` isn't a dict, has a key not in that tool's properties, misses a required key, or has a value of the wrong type or out of range (bool is never accepted as an integer) |
| `unknown_course` | a valid `course_id` that matches no catalog course (get_course, get_unlocks only) |
| `knowledge_base_unavailable` | search_knowledge can't build or use the knowledge base (any `KnowledgeError`) |
| `internal_error` | any other exception. The message is exactly `"Unexpected error in tool."`, with no detail. |

- Checks happen in this order: `name` first (`unknown_tool`), then `input`. So an unknown name with a non-dict input gives `unknown_tool`.
- `run` never mutates `input`.
- For the same Toolbox and input, `get_course`, `get_unlocks` and `make_plan` return equal results on every call.

### Course-id matching (get_course, get_unlocks, and make_plan's `completed`)
- `course_id` must be a str whose stripped length is 1 to 20; otherwise `invalid_input`.
- Step 1: strip, uppercase, and collapse runs of whitespace to one space. If that equals a catalog id, it matches.
- Step 2: otherwise remove all whitespace and hyphens and compare with each catalog id with its spaces removed. Examples: `"cse332"` and `"CSE-332"` match `CSE 332`; `"ee271"` and `"e e 271"` match `E E 271`; `"cheme476"` matches `CHEM E 476`.
- If two catalog ids ever share a compact form, step 2 is skipped for that form; only an exact step-1 match works then.
- No match means `unknown_course`, with a message that includes the input.

### `get_course`
On success, `content` has exactly these keys:
- `id`: the canonical catalog id, e.g. `"CSE 332"`.
- `title`: str.
- `credits`: int.
- `prereqs`: list of lists of course ids, as in the catalog. Every inner list is required, and any one course in an inner list satisfies it. `[]` means no prerequisites.
- `offered`: a subset of `["AU","WI","SP","SU"]` in that order.
- `offered_verified`: bool, taken from the catalog field `offered_verified` (the catalog parser requires it).
- `gen_ed`: list of str, from the catalog (`[]` if missing).
- `unlocks`: list of course ids, equal to `get_unlocks`'s ids for that course.
- `description`: str or null.
- `source`: str or null (the description's source URL).

The keys `id`, `title`, `credits`, `prereqs`, `offered`, `gen_ed` and `unlocks` have exactly the values `GET /courses/{id}` returns for the same course.

### `get_unlocks`
- On success, `content` is `{"id": <canonical id>, "unlocks": [{"id": str, "title": str}, ...]}`.
- `unlocks` contains exactly the courses that list `id` in any of their prerequisite groups. These are direct unlocks only, not later courses in the chain.
- It is sorted by id ascending. A course that unlocks nothing gets `[]`.

### `make_plan`
- Input validation matches `POST /plan`:
  - `start` and `graduate_by` are strings;
  - `completed` defaults to `[]` and is an array of strings;
  - `max_credits` defaults to 15 and is an integer in 1..20;
  - `include_summer` defaults to false and is a boolean;
  - `completed_credits` defaults to null and is an object of integers or null.
- Any input the planner rejects with `InputError` gives `invalid_input`, with the planner's message.
- Before planning, each `completed` entry is resolved with course-id matching. Matched entries become canonical ids. Unmatched entries, including any longer than 20 characters, are passed through unchanged, so the planner reports them in `ignored_completed`.
- On success, `content` is exactly the body `POST /plan` returns with status 200 for the equivalent request (with `completed` already resolved). That is either `{"feasible": true, "plan": {...}}` or `{"feasible": false, "message", "unscheduled", "unscheduled_slots"}`. An infeasible plan is `ok=True`.

### `search_knowledge`
- `query` must be a str whose stripped length is 1 to 1000; otherwise `invalid_input`. The stripped query is passed to `retriever.retrieve`.
- On success, `content` is `{"results": [{"id", "title", "source", "text"}, ...]}`.
  - The results are the retriever's output in its order. Each field is taken from `Retrieved.chunk`.
  - `[]` is allowed if the retriever returns nothing.
- **Default retriever** (`retriever=None`):
  - Built on the first search_knowledge call. The db path is `ADVISOR_KB_DB` if set, else `<project root>/data/knowledge/chroma`.
  - If the path isn't an existing directory, the result is `knowledge_base_unavailable` and the directory is not created.
  - Otherwise it builds `ChunkStore(path)`. `count() == 0` gives `knowledge_base_unavailable`. Otherwise it builds `HybridRetriever(store)` with its defaults.
  - A successful build is cached for the Toolbox's lifetime. A failed build isn't cached, and the next call tries again.
  - No API key is needed.
- A `KnowledgeError` raised by building or by `retrieve` gives `knowledge_base_unavailable`. Any other exception gives `internal_error`.

### Side effects
- None, except reading the two data files at construction and reading the knowledge base on search.
- No network, and no writes.

### Answer key extension (tester-owned)
- `eval/tool_questions.jsonl` keeps its existing keys and each item gains `"expected_call": {"name": <tool name>, "input": {...}}`.
- Items needing two tools are excluded or reworded.
- The file must have at least 15 items: at least 5 get_course, at least 4 get_unlocks and at least 3 make_plan. At least 5 items use a lowercase or no-space course code.
- Each item's `must_mention` strings are facts the tester checked by hand against `data/uw_cs_bs.json` and `data/knowledge/course_descriptions.json`.
- No search_knowledge items go here; the RAG answer key covers that.

### Test command and file layout
- Test command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/tools -p no:cacheprovider -q`
- Implementation (developer): `src/advisor/tools/`.
- Tests (tester): `tests/tools/` and `eval/tool_questions.jsonl`.
- Tests must not call the Anthropic API or download embedding models. Knowledge-base tests use a fake retriever, or a `ChunkStore` with an injected fake embedder.

## Acceptance Criteria

### Correct behavior
- AC-1: `TOOL_NAMES == ("get_course","get_unlocks","make_plan","search_knowledge")`. `Toolbox().schemas()` returns 4 dicts in that order, each with exactly the keys name/description/input_schema, and with properties and required matching the table exactly. Every schema has `additionalProperties` false.
- AC-2: Every schema description is non-empty and contains its required mentions (get_course: "prerequisite", "credit", "offered"; get_unlocks: "direct"; make_plan: "AU2026"; search_knowledge: "admission", "requirement", "polic"; case-insensitive).
- AC-3: `run("get_course", {"course_id": "CSE 332"})` returns `ok=True` with exactly the get_course keys. `id`, `title`, `credits`, `prereqs`, `offered`, `gen_ed` and `unlocks` equal the API's `GET /courses/CSE%20332` body. `description` equals the descriptions file's entry for `CSE 332`.
- AC-4: For **every** catalog course, the get_course fields shared with the API equal the API's `/courses/{id}` response, and `unlocks` equals get_unlocks' ids.
- AC-5: Course-id variants `"cse 332"`, `"  CSE   332 "`, `"cse332"`, `"CSE-332"` all give `id == "CSE 332"`. `"ee271"`, `"e e 271"` and `"E E 271"` give `"E E 271"`. `"cheme476"` and `"chem e 476"` give `"CHEM E 476"`.
- AC-6: `run("get_unlocks", {"course_id": X})` lists exactly the catalog courses whose prereq groups contain X, sorted by id, each with its catalog title. This holds for every catalog course (computed independently from the catalog file). A course that is no course's prerequisite gives `[]`.
- AC-7: `run("make_plan", {"start": "AU2026", "graduate_by": "SP2030", "max_credits": 18})` returns `ok=True` with content equal to the API's `POST /plan` 200 body for the same body.
- AC-8: make_plan with `completed: ["cse121", "CSE 122", "cse-123"]` gives the same content as `/plan` with `completed: ["CSE 121","CSE 122","CSE 123"]`. `completed: ["NOTACOURSE 1"]` appears in `plan.ignored_completed`.
- AC-9: An infeasible request (e.g. `start "AU2026"`, `graduate_by "SP2027"`) returns `ok=True` with `feasible: false` and the same content as `/plan`.
- AC-10: search_knowledge with a fake retriever returning 2 `Retrieved` items returns `ok=True` and `{"results": [...]}` with those chunks' id, title, source and text, in order. The fake received the stripped query.
- AC-11: Default retriever: with `ADVISOR_KB_DB` pointing to a non-empty store (built with a fake embedder, and the `ChunkStore` used by the toolbox patched to use it), search_knowledge succeeds. A second call doesn't rebuild.
- AC-12: Equal calls to get_course, get_unlocks and make_plan return equal results, and `run` leaves the input dict unchanged (compared with a deep copy).
- AC-13: Every `ToolResult.content` in this spec's tests passes `json.dumps(content, allow_nan=False)`.
- AC-14: Answer key: every `eval/tool_questions.jsonl` item has a valid `expected_call`. Running it through `Toolbox().run` on the real data gives `ok=True`, and every `must_mention` string appears in `json.dumps(content)`. The counts rule in "Answer key extension" holds.

### Invalid input and errors
- AC-15: `run("get_grades", {})`, `run(None, {})` and `run("", {})` give `unknown_tool`.
- AC-16: Non-dict input (`None`, `[]`, `"CSE 332"`) gives `invalid_input` for each tool.
- AC-17: A missing required key, an extra key (`{"course_id": "CSE 332", "x": 1}`), or a wrong type (`course_id: 332`, `max_credits: "18"`, `max_credits: true`, `include_summer: "yes"`, `completed: "CSE 121"`, `query: 5`) gives `invalid_input`.
- AC-18: `course_id` values `""`, `"   "` and a 21-character string give `invalid_input`. A 20-character unknown string gives `unknown_course`.
- AC-19: `"CSE 999"` and `"CSE 33"` give `unknown_course` for get_course and get_unlocks. The message contains the input.
- AC-20: make_plan with `max_credits` 0 or 21, a malformed `start` (`"Fall 2026"`), or start after graduate_by gives `invalid_input`.
- AC-21: search_knowledge with `query` `""`, `"   "` or 1001 characters after stripping gives `invalid_input`.
- AC-22: Default retriever with `ADVISOR_KB_DB` pointing to a missing path gives `knowledge_base_unavailable`, and the path is not created. With an empty store, it gives `knowledge_base_unavailable`. After the store is filled, the next call succeeds (failure not cached).
- AC-23: A retriever whose `retrieve` raises `StoreError` gives `knowledge_base_unavailable`. One that raises `RuntimeError("secret detail")` gives `internal_error` with exactly the message `"Unexpected error in tool."`, and "secret" isn't present anywhere in the content.
- AC-24: `Toolbox(catalog_path=<missing>)`, a catalog file with invalid JSON, and a descriptions file that isn't the required shape each raise `CatalogError`.
- AC-25: `Toolbox()` with default paths constructs successfully, with `ADVISOR_KB_DB` set to a missing path and no API key. Construction doesn't touch the knowledge base.

### Edge cases
- AC-26: A `course_id` of exactly 20 characters is accepted for matching (gives `unknown_course` if unknown, not `invalid_input`). A query of exactly 1000 characters after stripping is accepted, and 1 character is accepted.
- AC-27: make_plan `max_credits` 1 and 20 are accepted (the result may be infeasible).
- AC-28: A catalog course with no description entry (using a temp descriptions file missing it) gives `description: null` and `source: null`.
- AC-29: Mutating the list returned by `schemas()` doesn't change the next `schemas()` result.
- AC-30: search_knowledge with a retriever returning `[]` gives `ok=True` and `{"results": []}`.

## Out of scope
- The agent loop, Claude choosing tools, and evaluating Claude's tool choice and answers (spec 3b).
- Changing `/ask` or adding any API endpoint.
- The whole unlock chain, course-name search ("which course teaches compilers?" stays with search_knowledge), and multi-degree support.
- Fuzzy suggestions for unknown courses.
