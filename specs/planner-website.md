# Spec: planner-website

## Goal
A simple, intuitive single-page React website where a UW Computer Science student enters their start quarter, graduation quarter, courses already taken and credits earned elsewhere, and gets a clear quarter-by-quarter plan from the existing API (`specs/planner-api.md`). They can click a course to see its prerequisites and what it unlocks, and download the plan as a CSV. A disabled "Chat (coming soon)" tab marks where the future AI chat will go.

## Interface Contract

### Stack, layout, commands
- Vite + React 18 + TypeScript, in a new folder `frontend/`.
- `frontend/package.json` must declare at least these devDependencies, so the tester can rely on them: `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event`, `@testing-library/jest-dom`. It must have the scripts `"dev": "vite"`, `"build": "tsc -b && vite build"` (or an equivalent build that type-checks), and `"test": "vitest run"`.
- `frontend/vite.config.ts` sets the Vitest config:
  - `environment: "jsdom"`
  - `include: ["tests/**/*.test.{ts,tsx}"]`
  - `setupFiles: ["tests/setup.ts"]`
  - `globals: false`

  The dev server runs on port 5173.
- **Test command:** `npm --prefix frontend test`. The developer runs `npm --prefix frontend install` first.
- **Run locally:** start the API (`python3 -m uvicorn advisor.api:app --app-dir src --reload`), then run `npm --prefix frontend run dev` and open http://localhost:5173.
- **File layout:**
  - Developer (impl): `frontend/src/`, `frontend/public/`, `frontend/index.html`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `frontend/tsconfig*.json`.
  - Tester: `frontend/tests/`, including `frontend/tests/setup.ts`, which at minimum imports `@testing-library/jest-dom/vitest`.
  - Generated folders, ignored by git: `frontend/node_modules/`, `frontend/dist/`.
- Nothing outside `frontend/` changes. The API, planner and data are read-only.

### Modules the tests import
- `frontend/src/App.tsx`: `export default function App(): JSX.Element`. It renders the whole page and takes no props.
- `frontend/src/csv.ts`: `export function planToCsv(plan: Plan): string`. This is a pure function, specified below.
- `frontend/src/api.ts`: `export const API_BASE: string`. Its value is `import.meta.env.VITE_API_URL` if that is set and non-empty, otherwise `"http://127.0.0.1:8000"`. Every request URL is `API_BASE + path`. The tests run with `VITE_API_URL` unset.
- `Plan` is the API's plan object: `{degree_name: string, quarters: {term: string, courses: string[], slots: string[], credits: number}[], ignored_completed: string[], total_credits: number}`.

### Network
All calls use the global `fetch`, which tests replace with a mock.
- On mount, `GET API_BASE + "/courses"` is called exactly once, to fill the course picker.
- "Build plan" sends `POST API_BASE + "/plan"`, with header `Content-Type: application/json` and a JSON body (rules below).
- Opening a course's details sends `GET API_BASE + "/courses/" + encodeURIComponent(id)`.
- No other requests are made. Nothing is stored between visits (no localStorage or cookies).

### Shared display rules
- **Term label:** `AU` → "Autumn", `WI` → "Winter", `SP` → "Spring", `SU` → "Summer". So `"AU2026"` displays as "Autumn 2026".
- **Slot display names:**

  | code | name |
  |---|---|
  | `C` | English Composition |
  | `RSN` | Reasoning |
  | `W` | Additional Writing |
  | `A&H` | Arts and Humanities |
  | `SSc` | Social Sciences |
  | `NSc` | Natural Sciences |
  | `AoI` | Areas of Inquiry (any of A&H, SSc, NSc) |
  | `DIV` | Diversity |
  | `ELECTIVE` | Free elective |

  An unknown code is shown unchanged. The same names are used for the course-details gen-ed tags.

### Page structure (accessible names are the contract)
1. **Header and tabs:**
   - Heading level 1: "UW CS Course Planner".
   - A `button` named "Plan", with `aria-current="page"`.
   - A **disabled** `button` named "Chat (coming soon)".
2. **Form**, with accessible name "Plan settings". Every field is reachable by its label.
   - **Start quarter:** select "Start quarter", with options Autumn, Winter, Spring, Summer (values `AU`, `WI`, `SP`, `SU`). Select "Start year", with one option per year from (current year − 2) to (current year + 8). Defaults: Autumn, current year.
   - **Graduate by:** select "Graduate by quarter" (same 4 options) and select "Graduate by year" (same year range). Defaults: Spring, current year + 4.
     - "Current year" is `new Date().getFullYear()` when the page loads. With the system time at 2026-12-19, the years are 2024–2034 and the defaults are Autumn 2026 and Spring 2030.
   - **Summer:** checkbox "Include summer quarters", unchecked by default.
   - **Max credits:** number input (spinbutton) "Max credits per quarter", default `15`.
   - **Courses already taken:** a searchable picker.
     - A `combobox` named "Courses already taken".
     - Typing filters the loaded course list. A course matches when the trimmed, case-insensitive query, with internal whitespace collapsed to one space, is a substring of its id or its title.
     - Up to 8 matches appear as `option`s in a `listbox`, in `/courses` order. Each option's accessible name starts with the course id, then the title, for example "CSE 121 Introduction to Computer Programming I".
     - Already-selected courses are not offered. An empty query shows no options.
     - Clicking an option, or pressing ArrowDown/ArrowUp to highlight one and then Enter, selects it. Selecting clears the query.
     - Selected courses are listed, in the order picked, in a `list` named "Selected courses". Each item shows the id and has a `button` named "Remove <id>" (e.g. "Remove CSE 121").
     - If `GET /courses` fails (network error or non-2xx), the combobox is disabled. The text "Couldn't load the course list. Is the API running?" is shown. Planning still works with no courses selected.
   - **Credits from elsewhere:**
     - A number input "Credits already earned elsewhere", empty by default.
     - Below it, a `button` named "Advanced", with `aria-expanded` false or true. It toggles 8 number inputs, labeled exactly with the slot display names for `C`, `RSN`, `W`, `A&H`, `SSc`, `NSc`, `AoI`, `DIV`, in that order. All are empty by default.
     - Values entered stay when the section is collapsed, and are still sent.
     - Short help text near the total explains that it covers AP, transfer and other college credit outside this course list. It also explains that "Advanced" lets the student say which gen-ed areas that credit covered.
   - **Submit:** `button` "Build plan". It is disabled while a plan request is in flight.
3. **Request body for POST /plan:**
   - `start`: start quarter value plus start year, e.g. `"AU2026"`.
   - `graduate_by`: same format.
   - `completed`: the selected ids, in picked order. This key is always present, with `[]` if none.
   - `max_credits`: the integer from the field.
   - `include_summer`: `true` if the checkbox is checked **or** either the start or graduate-by quarter is Summer, otherwise `false`.
   - `completed_credits`: the key is omitted when the total and all 8 area fields are empty. Otherwise it is an object containing:
     - `"TOTAL": <total>` only if the total field is non-empty;
     - one entry per non-empty area field, keyed by its code (e.g. `"A&H": 10`).

     Zeros entered are sent as 0.
   - No other keys.
4. **Client-side validation:** each problem below is shown next to its field, and no request is sent while any exists.
   - Max credits is not a whole number from 1 to 20: "Enter a whole number from 1 to 20."
   - The total or any area field is non-empty and not a whole number from 0 to 400: "Enter a whole number from 0 to 400."
   - The total is non-empty and less than the sum of the non-empty area fields: "Credits earned elsewhere must be at least the sum of the per-area credits." This message appears next to the total field.

   Each message is linked to its field: the field has `aria-invalid="true"` and its `aria-describedby` references the element containing the message, so the field's accessible description includes the message text. The sum message belongs to the "Credits already earned elsewhere" field.

   Other value rules, such as start after graduation, are left to the API (see Errors).
5. **Results**, in a region with accessible name "Results", placed below or beside the form. Starting a new request clears the previous result.
   - **Feasible plan with quarters:**
     - Heading level 2: "Your plan".
     - The text "<total_credits> credits planned over <N> quarters", where N is the number of quarters returned. When N is 1, the text says "1 quarter".
     - A `table` with column headers exactly "Quarter", "Courses", "Gen-ed and electives", "Credits", and one body row per returned quarter, in order:
       - Quarter cell: the term label.
       - Courses cell: one `button` per course, named by the course id, in order. A quarter with no courses shows "No classes" in this cell.
       - Gen-ed and electives cell: the slot display names, in order, one per slot, with repeats shown individually.
       - Credits cell: the quarter's credits.
     - If `ignored_completed` is non-empty, the text "Not in the CS course list, ignored: <ids joined by ", ">".
     - A `button` "Download CSV". It downloads `planToCsv(plan)` as a file named `uw-course-plan.csv`, using a `Blob` of type `text/csv`, `URL.createObjectURL` and a temporary `<a download>` click.
   - **Feasible plan with zero quarters:** heading "Your plan" and the text "You've already met every requirement. Nothing left to plan." There is no table and no Download button.
   - **Infeasible** (`feasible: false`): an element with `role="alert"` containing heading level 2 "This plan doesn't fit".
     - If `unscheduled` is non-empty: "Courses that didn't fit: <ids joined by ", ">".
     - If `unscheduled_slots` is non-empty: "Gen-ed and elective slots that didn't fit: <groups>". Groups are formed by slot code, in first-appearance order, and each is written as the display name, followed by " ×N" when N > 1, joined by ", ". Example: `["A&H","ELECTIVE","ELECTIVE"]` → "Arts and Humanities, Free elective ×2".
     - The text "Try more credits per quarter or a later graduation date."
     - **Fix buttons.** Each one updates the form and immediately re-submits:
       - `button` "Raise max credits to <M>", where M = min(20, current + 3). It is shown only when the current max is below 20.
       - `button` "Graduate one quarter later". It moves graduate-by to the next quarter:
         - AU Y → WI Y+1
         - WI → SP
         - SP → SU if "Include summer quarters" is checked, otherwise AU
         - SU → AU

         It is shown only if the new year is within the year options.
   - **Errors:** each is shown in a `role="alert"` element in Results.
     - HTTP 422 or 404 with a JSON body `{error, message}`: the `message` text.
     - Network failure (fetch rejects): "Can't reach the planner API at <API_BASE>. Is it running?"
     - Any other non-2xx: "Something went wrong (HTTP <status>)."
6. **Course details dialog:**
   - Clicking a course button in the plan table opens an element with `role="dialog"`, `aria-modal="true"`, whose accessible name is "<id> <title>" once loaded.
   - While loading it shows "Loading…". On failure it shows "Couldn't load course details."
   - Once loaded it shows:
     - "<credits> credits";
     - "Offered: <term names joined by ", ">", e.g. "Offered: Autumn, Winter, Spring";
     - "Prerequisites: <text>", where `<text>` is "None" if there are no groups. Otherwise each group's ids are joined by " or ", and groups are joined by " and ". A group with more than one id is wrapped in parentheses only when there is more than one group. Examples: `[["CSE 143"],["MATH 125","MATH 135"]]` → "CSE 143 and (MATH 125 or MATH 135)", `[["CSE 123","CSE 143"]]` → "CSE 123 or CSE 143";
     - "Unlocks: <ids joined by ", ">", or "Unlocks: nothing in this course list" if there are none;
     - if `gen_ed` is non-empty, "Counts toward: <display names joined by ", ">".
   - A `button` "Close" and the Escape key both close the dialog. Focus then returns to the course button that opened it.

### planToCsv(plan) contract
- Lines are joined with `"\n"`, with no trailing newline.
- The first line is exactly `Quarter,Courses,Gen-ed and electives,Credits`.
- Each quarter, in order, produces one line with these fields:
  - the term label;
  - the courses joined by `"; "` (empty string if none);
  - the slot display names joined by `"; "`;
  - the credits as a decimal integer.
- The last line is `Total,,,<total_credits>`.
- Quoting: a field is wrapped in double quotes if it contains `,`, `"` or a newline, and inner `"` are doubled. No other field is quoted. Example slot field: `"Areas of Inquiry (any of A&H, SSc, NSc); Free elective"`.
- The function is deterministic and does not mutate `plan`.

### Visual design (not automated; reviewed by screenshots)
- Follow the frontend-design skill at `~/.claude/plugins/marketplaces/claude-plugins-official/plugins/frontend-design/skills/frontend-design/SKILL.md`. Write the short token plan it asks for (color, type, layout, principles) as a comment block at the top of `frontend/src/styles.css` (or the main stylesheet).
- Ground the look in the subject: a UW student planning a degree. Keep it simple and quiet, with one memorable element (most likely the quarter-by-quarter plan itself).
- Responsive down to 360 px wide. At viewport widths of 360–600 px, every part of the plan (quarter, courses, gen-ed and electives, credits) is visible without horizontal scrolling. For example, each quarter can be shown as a stacked block. The DOM must still be a `table` with the same headers, rows and cells, restyled by CSS, so the tests and screen readers are unaffected. Keyboard focus is visible. `prefers-reduced-motion` is respected. Text contrast is at least WCAG AA.
- No external network fonts or CDNs at runtime. Self-host any font in `frontend/public/` or `frontend/src/`, or use a system font stack.

## Acceptance Criteria
**Test setup:**
- `render(<App />)` with global `fetch` mocked.
- `/courses` returns `MINI_COURSES`:

  | id | title | credits |
  |---|---|---|
  | CSE 121 | Introduction to Computer Programming I | 4 |
  | CSE 122 | Introduction to Computer Programming II | 4 |
  | CSE 123 | Introduction to Computer Programming III | 4 |
  | CSE 311 | Foundations of Computing I | 4 |
  | MATH 124 | Calculus with Analytic Geometry I | 5 |

- System time is fixed at 2026-12-19, unless stated otherwise.
- `PLAN_A` is this plan:

  ```json
  {"degree_name":"Mini CS","quarters":[
    {"term":"AU2026","courses":["CSE 121","MATH 124"],"slots":["A&H"],"credits":14},
    {"term":"WI2027","courses":[],"slots":["AoI","ELECTIVE","ELECTIVE"],"credits":15},
    {"term":"SP2027","courses":["CSE 311"],"slots":[],"credits":4}],
   "ignored_completed":[],"total_credits":33}
  ```

### Correct behavior (clearly right)
- AC-1: the page shows heading level 1 "UW CS Course Planner", an enabled "Plan" button with `aria-current="page"`, and a disabled "Chat (coming soon)" button.
- AC-2: on mount, fetch is called exactly once, with `http://127.0.0.1:8000/courses`. `API_BASE === "http://127.0.0.1:8000"`.
- AC-3: the defaults are:
  - Start quarter = AU and Start year = 2026;
  - Graduate by quarter = SP and Graduate by year = 2030;
  - the year options are exactly 2024 to 2034;
  - Include summer is unchecked and Max credits = 15;
  - Credits elsewhere is empty and Advanced is collapsed (`aria-expanded="false"`, area fields not visible).
- AC-4: with system time 2030-03-01, the year options are 2028 to 2038, and the defaults are Autumn 2030 and Spring 2034.
- AC-5: clicking "Build plan" with defaults sends one POST to `http://127.0.0.1:8000/plan`. The header is `Content-Type: application/json` and the JSON body equals exactly `{"start":"AU2026","graduate_by":"SP2030","completed":[],"max_credits":15,"include_summer":false}`.
- AC-6: the picker.
  - Typing "cse 12" into "Courses already taken" shows exactly 3 options, CSE 121, CSE 122, CSE 123, in that order.
  - Typing "calculus" shows only MATH 124.
  - Clicking CSE 122 adds "CSE 122" to the "Selected courses" list, clears the input, and CSE 122 is no longer offered for "cse 12".
- AC-7: keyboard selection. Type "cse", press ArrowDown, then Enter: CSE 121 is selected. Selections are kept in picked order. After picking CSE 123 and then CSE 121, the POST body has `"completed":["CSE 123","CSE 121"]`. Clicking "Remove CSE 123" removes it, and the next POST has `"completed":["CSE 121"]`.
- AC-8: credits from elsewhere.
  - Total 45 with Advanced untouched gives `completed_credits == {"TOTAL":45}`.
  - Total 45, then opening Advanced and entering Arts and Humanities 10 and English Composition 5, gives `{"TOTAL":45,"A&H":10,"C":5}` (key order doesn't matter).
  - Collapsing Advanced afterwards sends the same values.
  - With the total empty and Social Sciences 5 only, the body is `{"SSc":5}`.
- AC-9: the Advanced inputs have exactly these labels, in order: English Composition, Reasoning, Additional Writing, Arts and Humanities, Social Sciences, Natural Sciences, Areas of Inquiry (any of A&H, SSc, NSc), Diversity. They map to codes C, RSN, W, A&H, SSc, NSc, AoI, DIV respectively. Entering 1 to 8 in order gives exactly those code→value pairs.
- AC-10: summer.
  - Checking "Include summer quarters" sends `include_summer:true`.
  - With the checkbox unchecked, choosing start quarter Summer (SU2027) sends `start:"SU2027"`, `include_summer:true`.
  - The same applies to graduate-by Summer.
- AC-11: a feasible response with `PLAN_A` shows:
  - heading level 2 "Your plan";
  - the text "33 credits planned over 3 quarters";
  - a table with headers Quarter, Courses, Gen-ed and electives, Credits, and 3 body rows:
    - "Autumn 2026": course buttons "CSE 121" and "MATH 124", slots "Arts and Humanities", credits 14;
    - "Winter 2027": "No classes", slots "Areas of Inquiry (any of A&H, SSc, NSc)", "Free elective", "Free elective", credits 15;
    - "Spring 2027": "CSE 311", credits 4;
  - a "Download CSV" button.
- AC-12: when the plan has `"ignored_completed":["ENGL 131"]`, the text "Not in the CS course list, ignored: ENGL 131" is shown.
- AC-13: a feasible plan with `quarters: []` and `total_credits: 0` shows "You've already met every requirement. Nothing left to plan.", with no table and no Download CSV button.
- AC-14: an infeasible response `{"feasible":false,"message":"x","unscheduled":["CSE 421"],"unscheduled_slots":["A&H","ELECTIVE","ELECTIVE"]}` shows a `role="alert"` containing:
  - "This plan doesn't fit";
  - "Courses that didn't fit: CSE 421";
  - "Gen-ed and elective slots that didn't fit: Arts and Humanities, Free elective ×2";
  - "Try more credits per quarter or a later graduation date.";
  - buttons "Raise max credits to 18" and "Graduate one quarter later".
- AC-15: fix buttons, starting from the AC-14 state with defaults.
  - "Raise max credits to 18" sets the field to 18 and immediately sends a new POST with `max_credits:18`.
  - "Graduate one quarter later" from Spring 2030, with summer off, sends `graduate_by:"AU2030"`.
  - With summer on, it sends `"SU2030"`.
  - From Autumn 2030 it sends `"WI2031"`.
  - From Summer 2030 it sends `"AU2030"`.
- AC-16: course details. After AC-11, clicking "CSE 311" calls fetch with `http://127.0.0.1:8000/courses/CSE%20311`. It opens a dialog (`aria-modal="true"`) that shows "Loading…" until the response arrives. The response is `{"id":"CSE 311","title":"Foundations of Computing I","credits":4,"prereqs":[["CSE 123","CSE 143"],["MATH 124"]],"offered":["AU","WI","SP"],"gen_ed":["RSN"],"unlocks":["CSE 312","CSE 332"]}`. The dialog then shows:
  - accessible name "CSE 311 Foundations of Computing I";
  - "4 credits";
  - "Offered: Autumn, Winter, Spring";
  - "Prerequisites: (CSE 123 or CSE 143) and MATH 124";
  - "Unlocks: CSE 312, CSE 332";
  - "Counts toward: Reasoning".
- AC-17: prerequisite and unlock text.
  - `prereqs: []` gives "Prerequisites: None".
  - `[["CSE 123","CSE 143"]]` gives "Prerequisites: CSE 123 or CSE 143", with no parentheses.
  - `unlocks: []` gives "Unlocks: nothing in this course list".
  - `gen_ed: []` gives no "Counts toward" text.
- AC-18: "Close" closes the dialog, and so does Escape. After closing, focus is on the "CSE 311" button.
- AC-19: "Download CSV" calls `URL.createObjectURL` once with a `Blob` of type `text/csv` whose text equals `planToCsv(PLAN_A)`. It clicks an anchor whose `download` is `uw-course-plan.csv`.
- AC-20: `planToCsv(PLAN_A)` equals exactly:
  ```
  Quarter,Courses,Gen-ed and electives,Credits
  Autumn 2026,CSE 121; MATH 124,Arts and Humanities,14
  Winter 2027,,"Areas of Inquiry (any of A&H, SSc, NSc); Free elective; Free elective",15
  Spring 2027,CSE 311,,4
  Total,,,33
  ```
  There is no trailing newline.

### Invalid input / error behavior
- AC-21: "Max credits per quarter" values of 0, 21, 15.5 or empty each show "Enter a whole number from 1 to 20.", and no POST is sent. Values 1 and 20 are accepted, and a POST is sent.
- AC-22: Credits elsewhere values of -1, 401 or 2.5 show "Enter a whole number from 0 to 400.", and no POST is sent. The same applies to an Advanced field set to 401. Values 0 and 400 are accepted, and 0 is sent as `"TOTAL":0`.
- AC-23: total 10 with Arts and Humanities 15 shows "Credits earned elsewhere must be at least the sum of the per-area credits.", and no POST is sent. Total 15 with Arts and Humanities 15 is accepted.
- AC-24: a 422 response `{"error":"invalid_input","message":"start is after graduate_by"}` shows that message in a `role="alert"`. No table is shown.
- AC-25: when fetch rejects on POST, the alert reads "Can't reach the planner API at http://127.0.0.1:8000. Is it running?". A 500 response shows "Something went wrong (HTTP 500)."
- AC-26: when `/courses` fails (rejects, or returns 500), the combobox is disabled. "Couldn't load the course list. Is the API running?" is shown, and "Build plan" still sends a POST with `"completed":[]`.
- AC-27: when `/courses/CSE%20311` fails, the dialog shows "Couldn't load course details." and can still be closed.

### Edge cases
- AC-28: "Build plan" is disabled while a POST is pending, so double-clicking sends exactly one request. It is re-enabled after the response. A new submission removes the previous results before the new response arrives.
- AC-29: the picker.
  - Queries "   CSE    121  " and "Cse 121" both match CSE 121.
  - An empty or whitespace-only query shows no options.
  - A query matching nothing shows no options and sends no request.
  - A query matching more than 8 courses shows exactly 8 options (test with a 10-course list).
- AC-30: "Raise max credits" is not shown when max credits is 20. It shows "Raise max credits to 20" when max is 19 or 18. "Graduate one quarter later" is not shown when graduate-by is Autumn of the last year option (moving it would leave the year range).
- AC-31: an unknown slot code `"XYZ"` in a plan is displayed as "XYZ" in the table and in the CSV.
- AC-32: `planToCsv` quoting. A course id containing a `"` is wrapped in quotes with the quote doubled. A plan with zero quarters gives exactly `"Quarter,Courses,Gen-ed and electives,Credits\nTotal,,,0"`. The input object is unchanged after the call.
- AC-34: a feasible plan with exactly one quarter shows "<total> credits planned over 1 quarter".
- AC-35: `API_BASE` env rule. With `VITE_API_URL` stubbed to `""`, a fresh import of `src/api` gives `"http://127.0.0.1:8000"`. With it stubbed to `"http://example.test:9000"`, the fresh import gives `"http://example.test:9000"`.
- AC-33: no network requests other than those listed in Network are made during AC-1 to AC-32. Nothing is written to `localStorage`.

## Manual checks (orchestrator, with screenshots)
- Screenshots at desktop (≈1280 px) and mobile (≈375 px) widths: the empty form, a real plan for AU2026 to SP2030 at 18 credits, an infeasible result, and the course dialog. These run against the real API.
- The token plan comment is present, and the design follows the skill: grounded in the subject, one memorable element, no templated defaults.
- Keyboard-only flow works: the user can tab through the form, use the picker, build a plan and open and close a course.
- `npm --prefix frontend run build` succeeds with no type errors.

## Out of scope
- The chat itself, login, saving plans, multiple degrees, server-side rendering, deployment.
- Drag-and-drop editing of plans, and manual overrides of courses.
- Showing a course's title in the plan table, beyond the course details dialog.
- Any change to the API, planner or data.
