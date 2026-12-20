# Spec: planner-api

## Goal
A small FastAPI web backend that lets the future React website use the verified planning engine (`src/advisor/planner.py`) over HTTP. It has four endpoints: health, a list of courses, one course's details, and building a quarter-by-quarter plan. It adds no planning logic of its own, needs no database, and has no login.

## Interface Contract

### Language, module, dependencies
- Python ≥ 3.11. The new module is `src/advisor/api.py`, imported as `advisor.api` (pyproject already sets `pythonpath = ["src"]` for pytest).
- `pyproject.toml` gains runtime dependencies `fastapi` and `uvicorn`, and the `dev` extra gains `httpx`, which FastAPI's `TestClient` needs.
- Install for this machine: `python3 -m pip install --user --break-system-packages fastapi uvicorn httpx`.
- Run locally: `uvicorn advisor.api:app --app-dir src --reload`.
- `src/advisor/planner.py` and `src/advisor/__init__.py` must NOT be modified. The API uses only the planner's public names: `load_catalog`, `make_plan`, `Catalog.unlocks`, `Catalog.degree_name`, `Plan.to_dict`, `CatalogError`, `InputError`, `InfeasiblePlanError`.

### Python surface
- `create_app(catalog_path: str | os.PathLike) -> fastapi.FastAPI`
  - Loads the catalog once, when the app is created. The planning catalog comes from `load_catalog(catalog_path)`. Course details for the `/courses` endpoints are read from the same file's raw JSON, because the planner exposes no public course-detail accessor.
  - Errors: a missing file raises `FileNotFoundError`. Invalid catalog content raises `advisor.planner.CatalogError`. Both are raised from `create_app` itself, not later on a request.
  - Side effects: reads the file once. After that, no files, network calls, or saved state. Requests never change the loaded catalog.
- `app`: a module-level app, equal to `create_app(<path>)`. `<path>` is the environment variable `ADVISOR_CATALOG` if it is set and non-empty. Otherwise it is `<project root>/data/uw_cs_bs.json`, where the project root is found from `api.py`'s own location (`Path(__file__).resolve().parents[2]`), not from the current working directory.

### Course id normalization (same rule as the planner)
`normalize(id)` strips leading and trailing whitespace, uppercases, and collapses each run of internal whitespace to one space. `"  cse   332 "` becomes `"CSE 332"`. It does not insert spaces, so `"CSE332"` stays `"CSE332"` (and is unknown).

### Error body (every error response produced by this API)
Body `{"error": <code>, "message": <non-empty string>}` with exactly these two keys. Codes:
- `"invalid_input"` → HTTP 422. Covers malformed or non-JSON bodies, missing required fields, wrong JSON types, unknown fields, and any `InputError` raised by the planner. The message for an `InputError` is `str(error)`.
- `"unknown_course"` → HTTP 404. Message is `"unknown course: '<normalized id>'"`.

Unknown routes (404) and wrong methods (405) keep FastAPI's default behavior; their bodies are not specified.

### Endpoints
1. `GET /health` → 200 `{"status": "ok", "degree_name": <catalog degree name>, "course_count": <number of courses in the catalog>}`.

2. `GET /courses` → 200 `{"courses": [{"id": str, "title": str, "credits": int}, ...]}`. It lists every catalog course once, sorted by `id` in ascending plain string order. There are no query parameters.

3. `GET /courses/{course_id}` (the id is URL-encoded in the path, e.g. `/courses/CSE%20332`). The id is normalized first.
   - Found → 200 with exactly these keys:
     - `"id"`: the normalized id.
     - `"title"`, `"credits"`: as in the catalog.
     - `"prereqs"`: a list of lists of str, the catalog's AND-of-OR groups in catalog order (`[]` if none).
     - `"offered"`: the catalog's quarters, reordered to the fixed order `AU, WI, SP, SU` (only those present).
     - `"gen_ed"`: the course's gen-ed tags in catalog order, `[]` if the key is absent.
     - `"unlocks"`: exactly `catalog.unlocks(id)`.
   - Not found → 404 `unknown_course`.

4. `POST /plan` with a JSON object body:
   | field | JSON type | required | default |
   |---|---|---|---|
   | `start` | string | yes | |
   | `graduate_by` | string | yes | |
   | `completed` | array of strings | no | `[]` |
   | `max_credits` | integer | no | `15` |
   | `include_summer` | boolean | no | `false` |
   | `completed_credits` | object (string → integer) or `null` | no | `null` |
   - Types are strict. `"15"`, `15.5` and `true` are rejected for `max_credits`. `1` and `"true"` are rejected for `include_summer`. A non-string in `start`, `graduate_by` or `completed` is rejected. `true` and `5.0` are rejected as `completed_credits` values. `15.0` for an integer field is also rejected. Any field not in the table is rejected. All of these return 422 `invalid_input`.
   - Value checks (term format, ranges, unknown `completed_credits` keys, etc.) are left to the planner. The API calls `make_plan(catalog, start, graduate_by, completed=..., max_credits=..., include_summer=..., completed_credits=...)` with the values unchanged. A raised `InputError` becomes 422 `invalid_input`.
   - Success → 200 `{"feasible": true, "plan": <plan.to_dict()>}`.
   - `InfeasiblePlanError` e → **200** `{"feasible": false, "message": str(e), "unscheduled": list(e.unscheduled), "unscheduled_slots": list(e.unscheduled_slots)}`. "Doesn't fit" is a normal answer shown to the student, not a server error.

### CORS
Allowed origins are exactly `http://localhost:5173` and `http://127.0.0.1:5173`, the React/Vite dev server. Allowed methods are GET and POST, and the `Content-Type` header is allowed. A preflight `OPTIONS` from an allowed origin returns `access-control-allow-origin` equal to that origin. Any other origin gets no `access-control-allow-origin` header.

### Invariants
- **Deterministic:** identical requests give identical responses.
- **Pass-through:** for any request the planner accepts, the `plan` value equals `make_plan(...).to_dict()` called directly with the same arguments on the same catalog file. The infeasible fields equal the attributes of the error raised by that same direct call.
- **Stateless:** a request never affects a later one (e.g. the `completed` list of one request doesn't leak into the next).
- **No 500s:** no input in this spec causes an HTTP 500.

### Test command and file layout
- Test command: `python3 -m pytest tests/api`. The full suite is `python3 -m pytest tests/`. In the sandbox, prefix `PYTHONDONTWRITEBYTECODE=1` and add `-p no:cacheprovider`.
- Implementation (developer): `src/advisor/api.py`, `pyproject.toml`.
- Tests (tester): `tests/api/`, including its own `conftest.py` and fixture catalog files written to `tmp_path`. Tests use `fastapi.testclient.TestClient(create_app(path))`.
- The fixture catalogs `MINI` and `MINI_GE` are defined in `specs/planner-engine.md` ("Reference fixture `MINI`" and "Fixture `MINI_GE`"). Notation `PRE4`, `C3`, `E` is as defined there.
- Read-only for both roles: `src/advisor/planner.py`, `data/`, `specs/`.

## Acceptance Criteria
`client(X)` means `TestClient(create_app(<file containing fixture X>))`.

### Correct behavior (clearly right)
- AC-1: `client(MINI).get("/health")` → 200 `{"status":"ok","degree_name":"Mini CS","course_count":8}`.
- AC-2: `client(MINI).get("/courses")` → 200. The ids are, in this order, `["CSE 142","CSE 143","CSE 311","CSE 332","CSE 344","CSE 421","MATH 124","MATH 125"]`. Each entry has exactly the keys `id`, `title`, `credits`, e.g. `{"id":"CSE 143","title":"Intro II","credits":5}`.
- AC-3: `client(MINI).get("/courses/CSE%20143")` → 200 `{"id":"CSE 143","title":"Intro II","credits":5,"prereqs":[["CSE 142"]],"offered":["AU","WI","SP","SU"],"gen_ed":[],"unlocks":["CSE 311","CSE 344"]}`.
- AC-4: `client(MINI).get("/courses/CSE%20421")` → `prereqs == [["CSE 332"]]`, `offered == ["AU"]`, `unlocks == []`. `client(MINI).get("/courses/CSE%20311")` → `prereqs == [["CSE 143"],["MATH 125"]]`.
- AC-5: the `offered` order is fixed. For a MINI variant where CSE 142 has `"offered": ["SU","SP","AU"]`, `/courses/CSE%20142` returns `offered == ["AU","SP","SU"]`.
- AC-6: `client(MINI_GE).get("/courses/CSE%20142")` → `gen_ed == ["NSc","A&H"]`.
- AC-7: `client(MINI).post("/plan", json={"start":"AU2026","graduate_by":"AU2028"})` → 200, `feasible == true`, and `plan == make_plan(load_catalog(path),"AU2026","AU2028").to_dict()`. The plan has `degree_name == "Mini CS"`, `total_credits == 30`, and first quarter `{"term":"AU2026","courses":["CSE 142","MATH 124"],"slots":[],"credits":9}`.
- AC-8: `client(MINI).post("/plan", json={"start":"WI2027","graduate_by":"AU2028","completed":PRE4})` → `plan` equals exactly `{"degree_name":"Mini CS","quarters":[{"term":"WI2027","courses":["CSE 311"],"slots":[],"credits":4},{"term":"SP2027","courses":["CSE 332"],"slots":[],"credits":4},{"term":"AU2027","courses":["CSE 421"],"slots":[],"credits":3}],"ignored_completed":[],"total_credits":11}`.
- AC-9: every optional field is passed through. `client(MINI)` with `{"start":"AU2026","graduate_by":"AU2028","completed":["CSE 142"],"max_credits":5}` gives quarters `AU2026 [MATH 124] 5`, `WI2027 [CSE 143] 5`, `SP2027 [MATH 125] 5`, `AU2027 [CSE 311] 4`, `WI2028 [CSE 332] 4`, `SP2028 [] 0`, `AU2028 [CSE 421] 3`. With `"include_summer": true` and `"start":"SU2027","graduate_by":"SU2027"`, the response is 200 (summer accepted) and not 422.
- AC-10: `client(MINI_GE).post("/plan", json={"start":"AU2026","graduate_by":"AU2028"})` → `feasible == true`, `total_credits == 60`, first quarter `{"term":"AU2026","courses":["CSE 142","MATH 124"],"slots":["A&H"],"credits":14}`, third quarter `slots == ["DIV","ELECTIVE"]`.
- AC-11: `completed_credits` is passed through. `client(MINI_GE)` with `{"start":"AU2026","graduate_by":"AU2028","completed_credits":{"TOTAL":100}}` gives a `plan` equal to the direct `make_plan(..., completed_credits={"TOTAL":100}).to_dict()`. `"completed_credits": null` gives the same `plan` as omitting the field.
- AC-12: normalization and ignored courses. `client(MINI)` with `{"start":"AU2026","graduate_by":"AU2028","completed":["  cse   142 ","ENGL 131"]}` gives `ignored_completed == ["ENGL 131"]` and first quarter courses `["CSE 143","MATH 124"]`. `get("/courses/%20cse%20%20143%20")` → 200 with `id == "CSE 143"`.
- AC-13: infeasible is a normal answer. `client(MINI).post("/plan", json={"start":"AU2026","graduate_by":"SP2028"})` → **200** `{"feasible":false,"message":<non-empty str>,"unscheduled":["CSE 421"],"unscheduled_slots":[]}`, and the response has exactly those 4 keys.
- AC-14: infeasible with slots. `client(MINI_GE)` with `{"start":"AU2026","graduate_by":"AU2026","completed":C3}` → 200, `feasible == false`, `unscheduled == []`, `unscheduled_slots == ["A&H","DIV","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE","ELECTIVE"]`.
- AC-15: real data. `create_app("data/uw_cs_bs.json")` (path resolved from the project root):
  - `/health` gives `course_count == 103`.
  - `/courses/CSE%20332` → 200 with `id == "CSE 332"`.
  - `POST /plan {"start":"AU2026","graduate_by":"SP2030","max_credits":18}` → `feasible == true` and `plan.total_credits >= 180`.
- AC-16: the module-level `advisor.api.app` loads the real catalog, so `/health` gives `course_count == 103`. This holds even when the current working directory is not the project root, as long as `ADVISOR_CATALOG` is unset.
- AC-17: with `ADVISOR_CATALOG` set to a MINI file, a fresh import (or `importlib.reload`) of `advisor.api` gives an `app` whose `/health` gives `course_count == 8`.
- AC-18: CORS. `OPTIONS /plan` with headers `Origin: http://localhost:5173`, `Access-Control-Request-Method: POST`, `Access-Control-Request-Headers: content-type` gives `access-control-allow-origin == "http://localhost:5173"`. The same works for `http://127.0.0.1:5173`. A plain `GET /health` with `Origin: http://localhost:5173` also carries that header.

### Invalid input / error behavior (clearly wrong must be rejected)
- AC-19: `client(MINI).get("/courses/CSE%20999")` → 404 `{"error":"unknown_course","message":"unknown course: 'CSE 999'"}`. Lowercase input `/courses/cse%20999` gives the message with `'CSE 999'`. `/courses/CSE332` (no space) → 404 `unknown_course`.
- AC-20: `POST /plan` returns 422 with body exactly `{"error":"invalid_input","message":<non-empty str>}` for each of these:
  - the body is missing `start`;
  - the body is missing `graduate_by`;
  - the body is `{}`;
  - the body is a JSON array `[]`;
  - the body is the non-JSON text `not json` (sent with content-type `application/json`);
  - there is no body;
  - `"start": 2026`;
  - `"completed": "CSE 142"`;
  - `"completed": ["CSE 142", 5]`;
  - `"max_credits"` is `"15"`, `15.5`, `15.0` or `true`;
  - `"include_summer"` is `1` or `"true"`;
  - `"completed_credits"` is `[]`, `{"TOTAL": "5"}`, `{"TOTAL": 5.0}` or `{"TOTAL": true}`;
  - an unknown field is present, e.g. `"foo": 1`.
- AC-21: planner `InputError`s become 422 `invalid_input`, and the message equals the planner's error text. Each of these is a separate case:
  - `"start": "FA2026"`;
  - `"start":"SP2027","graduate_by":"WI2027"`;
  - `"max_credits": 0`;
  - `"max_credits": 21`;
  - `"start":"SU2027"` without `include_summer`;
  - `"completed_credits": {"XYZ": 5}` on MINI_GE;
  - `"completed_credits": {"TOTAL": 5}` on MINI (a catalog without gen-ed);
  - a window over 24 quarters (`"AU2026"`–`"AU2034"`).
- AC-22: `create_app` on a missing path raises `FileNotFoundError`. On a file containing `{not json` it raises `CatalogError`. On MINI with a prereq id not in `courses` it raises `CatalogError`.
- AC-23: none of the requests in AC-19 to AC-21 returns 500.

### Edge cases
- AC-24: max_credits bounds. `max_credits` 1 and 20 are accepted (no 422). `max_credits: 1` on MINI returns 200 with `feasible == false`. 0 and 21 are rejected (AC-21).
- AC-25: `start == graduate_by` is allowed. `client(MINI)` with `{"start":"AU2026","graduate_by":"AU2026","completed":["CSE 311","CSE 332","CSE 344"]}` → 200, `feasible == true`, `plan.quarters == []`, `plan.total_credits == 0`.
- AC-26: window boundary. `"AU2026"`–`"SP2034"` (exactly 24 quarters) is not 422. `"AU2026"`–`"AU2034"` (25) is 422.
- AC-27: `"completed": []` and `"completed_credits": {}` are accepted and give the same plan as omitting them. Duplicate entries in `completed` are accepted.
- AC-28: Unicode and odd strings never cause a 500. `"completed": ["CSÉ 142", ""]` → 200, and both strings appear in `ignored_completed` (normalized). `GET /courses/%F0%9F%98%80` → 404 `unknown_course`.
- AC-29: statelessness. A plan request with `completed: PRE4`, followed by one without `completed`, gives the second response equal to a fresh client's response to the same request. Two identical requests give identical bodies.
- AC-30: the API doesn't mutate the catalog. After any number of `/plan` and `/courses/...` calls, `/courses` and `/health` return the same bodies as at startup.

## Out of scope
- Chat or LLM endpoints, login and authentication, a database, saving plans, Tier 2 advisor escalation.
- Multiple degrees or catalogs per app, and catalog reload without a restart.
- Search or filter on `/courses`, and pagination.
- "Graduate as soon as possible" with no `graduate_by`, and automatic suggestions when a plan doesn't fit.
- Deployment, HTTPS, rate limiting, and production CORS origins.
- Any change to the planner or the catalog data, including the 15-credit Areas of Inquiry gap.
