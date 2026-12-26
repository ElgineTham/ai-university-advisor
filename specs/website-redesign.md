# Spec: Website redesign

## Goal
Make the website easy to understand on the first try, and interactive: the plan answers while the student changes things. The look is calm and official. The chat stays the first screen. The planner, the chat's answers and the API don't change.

Chosen by the user on 2026-12-25: a plan that responds (option B), no Astryx, chat first, calm and official. Moving classes by hand is a later spec.

## Interface Contract

### 1. Skills and look
- **Hallmark** (`~/.claude/skills/hallmark/SKILL.md`) leads, as `redesign`, depth **full**, app-screen scope (`references/redesign.md`, `references/flow.md` "App screens"). Answers to its questions: UW purple `#4b2e83` and gold `#b7a57a` stay (a brand), gold is never text; tone: calm, official; audience: UW undergraduates, often on a phone; nothing new to show. No questions to the user; decisions go in the developer's report.
- **Hairline** (`~/.claude/skills/hairline-create/SKILL.md`): exactly one figure, on the start page only (section 2). Its kernel is used unchanged.
- **Astryx isn't used.** No new runtime dependency. No fonts, scripts or images from other sites.
- No UW logo or seal, and nothing that says the site belongs to UW. The start page has the line `An independent student project, not an official UW site.`
- Light theme only. `prefers-reduced-motion: reduce` removes all movement; the changed-class marks then appear without a transition.

### 2. Start page (no major chosen)
- Heading `What's your major?`, one line `Plan your classes quarter by quarter, or ask a question.`, one button per major (name = `title`, API order), the line about independence, and the Hairline figure.
- The figure is decoration: `aria-hidden="true"`, not focusable, no text of its own. On screens under 600 px it's below the buttons or left out. The page works the same if it fails to load.
- **Figure (the user picks one, recommended: Steps):**
  - *Steps.* A staircase of twelve blocks, one per quarter, in four flights. Pointing at a block raises it and the ones after it.
  - *Drawer.* A drawer of index cards, one per class. The cards near the pointer tip open.
  - *Shelf.* A shelf of books. The one under the pointer slides out and its neighbors lean in.

### 3. Frame
- Header: `UW Advisor`, the major select (label `Major`), and the sections `Chat` and `Plan`. Chat is first and is what opens.
- The address keeps the section: `?major=biology&tab=plan`. `tab` is only written for `plan`; an unknown value means chat. Reloading keeps major and section, not the form.
- Switching majors works as today, with its question when something would be lost.

### 4. Chat
- All behavior and texts stay. New: the composer stays visible at the bottom of the window while a long conversation scrolls, and never covers the end of the last answer.
- The empty chat also has the button `Build a plan step by step`, which opens the Plan section and moves focus to its heading. It sends nothing.

### 5. Plan: settings
Three groups, each a heading with a button (`aria-expanded`). At most one is open. At first the first one is open.

| Group | Contents |
|---|---|
| `When` | Start, Graduate by, the admission question if the major has one |
| `What you've finished` | Courses already taken, Credits already earned elsewhere, Advanced |
| `Where you start` | starting questions and sequence questions; the group is left out if the major has none (HCDE) |

- All labels, options, defaults, help texts and error messages of the fields stay as today.
- An open group ends with `Next: <name of the next group>`, which opens it and moves focus to its heading. The last group has none.
- A closed group shows a one-line summary of its values:
  - `When`: `Autumn 2026 to Spring 2030`, then `, ` and the chosen admission option's label in lower case at the first letter, if the major asks.
  - `What you've finished`: `Nothing yet`, or `2 classes`, `30 other credits`, or `2 classes, 30 other credits` (`1 class`, `1 other credit`). 0 credits count as nothing.
  - `Where you start`: the course ids of the starting questions, then the choice's label of each sequence question that isn't `Choose for me`, joined with `; `.
- Always visible below the groups:
  - `Credits per quarter`: a slider from 1 to 20 in steps of 1, **default 15**, with the value as text (`Up to 15`; the slider's `aria-valuetext` is `Up to 15 credits`).
  - `Include summer quarters`, as today.
  - `Build plan`, until the first answer that is a plan or "doesn't fit". One click with nothing filled in works. After that the button is gone and the text `The plan updates as you change things.` is there.
- After the first answer all groups close.
- Texts longer than a select's width are readable: the full label of the chosen option is shown below a select whenever it's longer than 32 characters.

### 6. Live updates
- After the first answer, every change of a valid form asks `POST /plan` again, 400 ms after the last change. The request body is exactly what `Build plan` would send for the same form. If the body is the same as that of the last request, nothing is sent.
- Pressing Enter in a field sends at once.
- **Only the newest request counts.** An older answer that arrives late is ignored, also if it is an error. A request may start while another runs.
- While waiting, the last plan stays visible and usable, and a status says `Updating…`, but only when the wait is longer than 300 ms.
- An invalid field shows today's message. No request is sent, and the last plan stays, with the text `Fix the marked field to update the plan.` A group with an invalid field opens.
- If the request fails, the last plan stays, with today's error message and the button `Try again`, which sends the current form at once.
- Leaving the Plan section or switching majors cancels a waiting update. Coming back to the section sends it if the form still differs from the last request.

### 7. What changed
After an update that gives a plan, compared with the last plan shown:
- A sentence in a polite live region above the plan, with only the parts that aren't zero, in this order: `1 class added, 2 removed, 3 moved.` (`added` = in the new plan only; `removed` = in the old one only; `moved` = another quarter). The noun follows the first number: `1 class`, `2 classes`. The first part names the noun, the others don't.
- If no class changed but gen-eds or electives did: `Only gen-eds and electives changed.` If nothing did: `Same plan as before.`
- Added and moved classes get a visible mark, not by color alone: the word `New` or `Moved` in the class's button, until the next update.
- The first plan, and a plan after "doesn't fit" with no earlier plan, has no sentence and no marks. After "doesn't fit", the comparison is with the last plan that was shown.

### 8. When it doesn't fit
- As today: heading `This plan doesn't fit` and what didn't fit. The earlier plan isn't shown.
- **The site finds the credit limit that works:** it sends the same body with `max_credits` one higher, then the next, one at a time, up to 20, and stops at the first plan. Meanwhile: `Checking higher credit limits…`. Any new change stops the search; its answers are ignored.
  - Found: `It fits with up to 18 credits per quarter.` and the button `Use 18 credits`, which sets the slider and shows that plan without a new request.
  - None: `It doesn't fit with 20 credits per quarter either.` No raise button. With the limit already at 20 no search is made, and the same sentence is shown.
  - A failed request during the search ends it, with the sentence `Try more credits per quarter or a later graduation date.`
- `Graduate one quarter later` stays, with today's rules. The old button `Raise max credits to …` is gone.

### 9. The plan
- Still one `table` with the same four column headers, one row per quarter, in the same order. On phones each quarter is a block, without sideways scrolling.
- A class is a button with its id and title (`BIOL 180 Introductory Biology`; the mark of section 7 comes after). If the course list didn't load, the id alone.
- Equal gen-eds in a quarter are joined: `Arts and Humanities ×3`, in order of first appearance.
- A quarter without classes says `Gen-eds and electives only`; one with nothing at all says `Nothing planned`.
- The credits have the load bar, and the text stays a number.
- The notes keep their exact texts, in two groups:
  - `Before you rely on this plan`, always open, in this order: ignored courses, draft, admission, foreign language, overlaps. Left out if empty.
  - `More about this plan`, closed at first (`details`): sequences, suggestions. Left out if empty.
- `Download CSV` and the file itself stay as they are.

### 10. Class connections
Clicking a class in the plan opens its details **beside the plan** (on phones: a sheet at the bottom, at most 60% of the height, the plan stays scrollable). It isn't a modal dialog: the plan stays usable. It's a `region` named by the class's id and title.
- Facts and texts as in today's dialog (loading, error, credits, offered, prerequisites, recommended first, unlocks, counts toward).
- **In the plan, linked classes are marked** while it's open: classes that the class's prerequisites or recommendations name get the word `Before`, planned classes it unlocks get `After`, the class itself is `aria-pressed="true"`. All others are quieter but still readable (contrast at least 4.5:1). Only direct links count.
- In the region, two lists of buttons: `Before this, in your plan` and `After this, in your plan`, in plan order; `None` if empty. Clicking one opens that class.
- If the class is in `suggested`: `This is a suggestion. Other classes count too.`
- Clicking the same class again, `Close`, or Escape closes it; focus goes back to the class's button in the plan, or to the plan's heading if it's no longer planned.
- If an update removes the open class from the plan, the region closes. If it stays, the region stays and the marks are updated. The marks `New` and `Moved` can stand next to `Before` and `After`.
- An answer for a class that is no longer open is ignored. Details already loaded aren't requested again.

### 11. Quality
- Keyboard only: everything works, in a sensible order, with a visible focus. Slider: arrow keys.
- Text contrast at least 4.5:1, controls 3:1. Touch targets at least 44 px on phones.
- No sideways scrolling at 360, 375, 768, 1280 and 1920 px, or at 200% zoom.
- After the first plan at 375 x 800, the plan's heading and the first quarter are visible without the student scrolling.
- Hallmark's `sloplint --render --scope app`: no open Floor finding; Reflex findings fixed or waived with a reason.

### 12. Files and commands
- Developer: `frontend/src/`, `frontend/index.html`, `frontend/public/`, `README.md`, `.gitignore` (only to add `.hallmark/`). `src/`, `data/` and `frontend/package.json` don't change.
- Tester: `frontend/tests/`. Existing tests may change only for what sections 2 to 10 change: the empty chat's extra button, `max credits` as a slider, grouped fields, when requests are sent, class button names, grouped gen-eds, the texts for quarters without classes, where notes are, the raise button, and the dialog that is now a region. Each change is listed with the section that causes it. Request bodies, the CSV, chat behavior and error texts are checked as strictly as before.
- `npm --prefix frontend test`, `npm --prefix frontend run build`

## Acceptance Criteria

### Correct behavior
- AC-1: Start page: seven buttons in API order, both lines, a decorative figure hidden from screen readers. A figure that throws doesn't break the page.
- AC-2: Chat opens first; `?tab=plan` opens Plan; `?tab=x` opens Chat; clicking a section updates the address; `major` is kept.
- AC-3: `Build a plan step by step` opens Plan, focuses its heading and sends nothing.
- AC-4: Groups, `Next` buttons, focus and summaries as in section 5, for a major with all questions, for CS (no admission) and for HCDE (no third group).
- AC-5: `Build plan` with nothing filled in sends today's default body, with `max_credits: 15`. For any form, the body equals what the site sent before the redesign.
- AC-6: After the first answer a change sends one request 400 ms later; five quick changes send one; changing something back sends none.
- AC-7: Section 7's sentences and marks: added only, removed only, moved only, all three, one and several, gen-eds only, nothing changed.
- AC-8: Doesn't fit at 15, fits at 18: requests for 16, 17, 18 in this order and no more; the text; `Use 18 credits` shows the plan without another request and sets the slider.
- AC-9: The plan: button names, joined gen-eds, both texts for quarters without classes, both groups of notes with their exact texts.
- AC-10: Details beside the plan: facts, `Before` and `After` in the plan and in the lists, the suggestion line, moving from class to class.

### Errors
- AC-11: An invalid field after the first plan: message, group open, no request, plan stays. Fixing it sends one request.
- AC-12: A failed update: the plan stays, message, `Try again` sends the current form. A failure on the very first request: today's error, and `Build plan` is still there.
- AC-13: A failed request during the credit search ends it with the fallback sentence. None up to 20 fits; the limit is already 20 (no search).
- AC-14: Details fail to load: today's text, no `Before` or `After` marks, the plan stays usable. The course list fails to load: ids alone.

### Edge cases
- AC-15: Order of answers: A sent, B sent, B answers, A answers late (plan, "doesn't fit" or error): B stays. The same for the credit search and for class details.
- AC-16: A change during the credit search, while an update waits, on the way to another section, or right before switching majors: no stale answer appears and nothing is sent for the wrong major.
- AC-17: The open class disappears from the plan; it moves; it's the only class; it has no links; it has links that aren't planned (not listed).
- AC-18: A plan with no quarters left (`You've already met every requirement. Nothing left to plan.`), before and after an update.
- AC-19: Slider at 1 and 20. Dates in the wrong order: today's server message.
- AC-20: `Updating…` isn't shown for a fast answer (under 300 ms) and is for a slow one.
- AC-21: Keyboard alone: start page to plan to details and back. Reduced motion: no transitions.
- AC-22: All chat tests pass with only the changes section 12 allows. The composer never covers the last answer.

### Proof
- AC-23: In a real browser, for all seven majors: the first plan, one live change, a plan that doesn't fit and its credit button, a class with links. Screenshots at 375 and 1280 px of every state of sections 2 to 10. Measured: sideways scrolling at the widths of section 11, contrast, target sizes.
- AC-24: Report to the user: what succeeded and what failed, with evidence, screenshots before and after, and every waived Hallmark finding. No live questions with Claude without a new yes, because they cost API credit.

## Out of scope
- Moving or locking classes by hand; saving plans or accounts; sharing a form by link; undo; dark theme.
- Links between the chat and the plan beyond the one button; showing class details in chat answers.
- Changing the default of 15 credits, the planner, the API, or the chat's answers.
- Trying it with real students. Recommended before or right after release: two or three UW students, each building one plan while someone watches.
