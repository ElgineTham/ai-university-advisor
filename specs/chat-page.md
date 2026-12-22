# Spec: chat-page

## Goal
A student opens the website and can chat with the advisor, including follow-up questions such as "what if I take summers?". The chat is the home page, and the existing plan form moves to its own tab.

## Interface Contract

### 1. Agent (`advisor.agent`)
**`Agent.ask(question: str, history: list[dict] | None = None) -> AgentAnswer`**
- `history` is the earlier conversation, oldest first: `{"role": "user" | "assistant", "content": str}`. `None` and `[]` mean no history and behave exactly as before.
- **Validation (`ValueError`, before any API call):** history must be a list of at most 20 dicts, each with exactly those two keys. Roles alternate, starting with `user` and ending with `assistant`. Content is a non-blank str of at most 1000 characters for `user` and 12000 for `assistant`, measured after stripping.
- **First API call:** `messages` is the history (stripped content), then `{"role": "user", "content": q}`. Citation markers matching `\s*\[\d+\]` are removed from assistant content first, because source numbers restart at 1 for each question. If that leaves nothing, the content is `"(no text)"`.
- The history is never mutated. The rest of the loop, the source numbering and the step limit don't change.

**Small talk.** A final reply starting with the whole word `CHAT` (checked after REFUSE and ASK, before citations) gives `status="chat"`, `refusal_reason=None`, `citations=[]`, and `answer` is the rest, with leading colons and whitespace stripped as for ASK. If the rest is empty or longer than 400 characters, it's a refusal with reason `"uncited"`.

**`AGENT_SYSTEM_PROMPT`** keeps every rule and also tells Claude to:
- use the earlier messages to understand follow-ups, and carry over what the student said (quarters, starting course, limits, completed courses) unless they change it;
- call the tools again for any fact or plan in the new reply, because earlier tool results and citation numbers aren't available;
- reply starting with the word CHAT, in one or two sentences, to greetings, thanks and questions about what it can do, and never put course, plan or policy facts in a CHAT reply.

The evaluation treats `chat` as neither refused nor answered. The answer keys don't change.

### 2. API (`advisor.api`)
- `POST /ask` accepts an optional `history` (array or null) with the same rules. A broken rule gives 422 `invalid_input`, and the answerer isn't called. Unknown fields still give 422.
- The answerer is called as `answerer(q)` with no history, and `answerer(q, history)` otherwise.
- The response keys don't change. `status` can now also be `"chat"`, with `refused: false`.
- The server stores no conversations.

### 3. Website
**Tabs.** The heading becomes "UW CS Advisor". The nav has the buttons "Chat" and "Plan", in that order, and the current one has `aria-current="page"`. Chat is open on load. Both views stay mounted, and the inactive one has the `hidden` attribute, so switching loses nothing. The Plan view works exactly as before.

**Chat view** (a region named "Chat"):
- **Before the first message:** a short welcome, the line "I can make mistakes. Check important decisions with an adviser. Don't share private details like your student number.", and three example buttons that send their own text: "I'm new to programming. Make me a plan from autumn 2026 to spring 2030.", "What do I need to take before CSE 332?", "How do I apply to the CS major?".
- **Input:** a textarea labelled "Message" and a "Send" button. Enter sends and Shift+Enter adds a line. Enter during IME composition doesn't send. Send is disabled when the trimmed text is empty or longer than 1000 characters, and over the limit it shows "Messages can be up to 1000 characters.". Sending clears the box.
- **While waiting:** the student's message shows at once, with the status "Thinking…" (`role="status"`). Nothing else can be sent, and typing still works.
- **Messages:** a list in order (`role="log"`, named "Conversation"). Student messages are plain text. Advisor messages are rendered as Markdown (bold, lists, tables, links). Raw HTML is never rendered as HTML, images aren't loaded, and only `http`, `https` and `mailto` links are clickable. Links open in a new tab with `rel="noopener noreferrer"`.
- **Sources:** an answer with citations shows a "Sources" list under it: `[n] title`, linked when `source` is an http(s) URL and plain text otherwise. No citations means no list.
- **Refusals** show the answer text in a visually distinct box titled "Best for a human adviser".
- **Errors:** the student's message stays, with an error and a "Try again" button that resends the same request without repeating the message. Sending a new message instead removes the error. Messages:
  - network failure: "Can't reach the advisor. Is the API running?"
  - `llm_not_configured`: "The advisor isn't set up yet. Add an API key on the server."
  - 422: the API's own message
  - anything else, or a malformed 200 body: "Something went wrong. Please try again."
- **History sent:** the last 10 completed exchanges (student message and the advisor's `answer`), oldest first. Failed exchanges are left out. `history` is omitted when there are none. Any answer over 12000 characters is cut to 12000.
- **"New chat"** button: shown once there is a message. It clears the conversation, and a reply still on its way is ignored.
- The conversation lives in memory only: no local storage, cookies or URL. Refreshing the page clears it.
- New messages scroll into view. The layout works from 360px wide, and wide tables scroll inside their message.

**Clarifications (settled during the build):** "New chat" also clears the unsent draft. Clicking an example keeps a typed draft. After a failure, sending a new message removes the error but the failed student message stays in the list. Limits count characters (code points), as the server does. Relative and `#` links aren't clickable. The page title is also "UW CS Advisor". Stripping content happens again after citation markers are removed.

### 4. Follow-up fixes
**Plain names (prompt only).** `AGENT_SYSTEM_PROMPT` also tells Claude to:
- write quarters in full in every reply, such as "Autumn 2026", never AU2026;
- write requirement names in full, with the code in brackets the first time in a reply: English Composition (C), Reasoning (RSN), Writing (W), Arts and Humanities (A&H), Social Sciences (SSc), Natural Sciences (NSc), Areas of Inquiry (AoI), Diversity (DIV); and write "free elective" for ELECTIVE. It says "course" rather than "slot";
- keep using the short codes when calling tools, and keep course codes such as CSE 403.

The tools, the planner and their output don't change.

In replies Claude also calls the tool "the planner" and never mentions internal field names such as `facts` or `feasible`. It doesn't use the word "feasible" in replies at all: a plan "fits" or "doesn't fit".

**Credit totals (prompt only).** The planner fills a plan with free electives until earned credits plus the plan reach at least 180, so a plan that fits is never short. The prompt tells Claude: when the student already has credits or completed courses, a plan's total counts only what is left to take; say so, and never suggest that a plan that fits leaves the student short of 180 credits because of it.

**Source titles (website only).** In the Sources list, every standalone quarter code in a title (`\b(AU|WI|SP|SU)\d{4}\b`) is shown in full: "Degree planner: AU2026 to SP2030" becomes "Degree planner: Autumn 2026 to Spring 2030". The rest of the title, the `[n]` and the API response don't change.

**Off-topic questions.** `advisor.agent` exports `OFF_TOPIC_MESSAGE = "I can only help with UW CS advising. Try asking about courses, degree plans or applying to the major."`
- A final reply starting with the whole word `OFFTOPIC` (same whole-word rule, checked right after REFUSE) gives `status="refused"`, `refusal_reason="off_topic"`, `answer=OFF_TOPIC_MESSAGE`, `citations=[]`. Anything after the word is ignored.
- The prompt says to use OFFTOPIC for questions unrelated to UW CS advising, and REFUSE only for questions that need personal records or adviser actions.
- This replaces "every refusal has `answer == REFUSAL_MESSAGE`" in `specs/advisor-agent.md` for this reason only. `/ask` returns it like any refusal (`refused: true`). The evaluation still counts it as refused, with no code change.
- **Website:** a refusal with `refusal_reason` `"off_topic"` shows as a normal advisor message, without the adviser box.

**Adviser link.** The adviser box ends with the link "Contact Allen School advising", to `https://www.cs.washington.edu/academics/undergraduate/advising/`, opening in a new tab with `rel="noopener noreferrer"`. The link is fixed in the website, not taken from the reply.

**Tab scrolling.** Opening the Plan tab from Chat scrolls the page to the top. Going back to Chat restores the scroll position it had when the student left it. Clicking the tab that is already open does nothing. Scrolling uses `window.scrollTo(0, y)`.

If a reply or an error arrived while the Plan tab was open, going back to Chat first restores the position, then scrolls the newest item (the reply, or the error box with "Try again") into view with `scrollIntoView({ block: "nearest" })`, exactly as if the student had stayed on Chat. This happens once per arrival. If nothing arrived, or the item belonged to a conversation that is gone, only the position is restored and `scrollIntoView` isn't called on the return.

**New dependencies (frontend):** `react-markdown` and `remark-gfm`. No other additions, in Python or JavaScript.

### File layout and test commands
- Developer: `src/advisor/agent/`, `src/advisor/api.py`, `frontend/src/`, `frontend/index.html`, `frontend/package.json`, `frontend/package-lock.json`.
- Tester: `tests/chat/` (new), `frontend/tests/chat.test.tsx` (new), and updates to existing tests this spec makes outdated (for example, opening the Plan tab first).
- Commands: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`; `npm --prefix frontend test`; `npm --prefix frontend run build`.

## Acceptance Criteria

### Correct behavior
- AC-1: `ask("hi")`, `ask("hi", None)` and `ask("hi", [])` send identical API calls, with `messages` starting as one user message.
- AC-2: With history `[user "Plan AU2026 to SP2030", assistant "Here it is [1] [2]."]`, the first call's messages are the user text, `"Here it is."`, then the new question.
- AC-3: Source numbers start at 1 for a question with history.
- AC-4: `"CHAT: You're welcome!"` gives status `chat`, answer `"You're welcome!"`, no citations. `"CHATTING..."` isn't CHAT.
- AC-5: The prompt covers follow-ups, calling tools again and CHAT, and keeps the older rules. The check is robust to wording.
- AC-6: `/ask` with valid history calls the answerer with `(q, history)`; without it, with `(q)` only. A `chat` answer gives 200 with `status: "chat"` and `refused: false`.
- AC-7: Chat is open on load. Switching to Plan and back keeps the conversation, the draft text and the plan form.
- AC-8: Typing and pressing Enter shows the message and "Thinking…", posts `{"question": ...}`, then shows the answer. An example button does the same.
- AC-9: A second message sends the first exchange as `history`. After 12 exchanges, only the last 10 are sent.
- AC-10: Markdown bold, lists and a table render as real elements. Sources show with the right links.
- AC-11: Refused, clarify and chat replies display correctly, and only refusals get the adviser box.
- AC-12: "New chat" clears everything, and the next request has no `history`.

### Invalid input and errors
- AC-13: Each broken history rule raises `ValueError` in `ask` with no API call, and gives 422 through `/ask` without calling the answerer.
- AC-14: `CHAT` with nothing after it, or with 401 characters, is refused as `uncited`; 400 is accepted.
- AC-15: Each error type shows its message. "Try again" resends the same body and doesn't repeat the student's message. The failed exchange isn't in later history.
- AC-16: An answer containing `<script>`, `<img onerror>` or a `javascript:` link creates no such element or link.
- AC-17: Empty, blank or 1001-character messages can't be sent; 1000 can.

### Edge cases
- AC-18: History of 20 messages is accepted and 22 rejected; content of exactly 1000 (user) and 12000 (assistant) is accepted and one more rejected.
- AC-19: Double Enter or double click sends one request.
- AC-20: A reply arriving after "New chat" is ignored, and a new message can be sent right away.
- AC-21: Shift+Enter adds a line, and Enter during IME composition doesn't send.
- AC-22: Nothing is written to local storage, session storage or cookies.
- AC-23: History passed to `ask` isn't mutated, and an assistant message of only `"[1]"` is sent as `"(no text)"`.

### Follow-up fixes
- AC-24: The prompt has the plain-names rules: full quarter names in replies, each of the eight requirement names with its code, "free elective", and short codes kept for tool calls. The check is robust to wording.
- AC-25: `"OFFTOPIC"`, `"OFFTOPIC: weather"` and `"  OFFTOPIC weather"` each give `refused` / `off_topic` with `OFF_TOPIC_MESSAGE` and no citations. `"OFFTOPICS are fun [1]."` and `"offtopic"` don't. `REFUSE` still gives `llm` with `REFUSAL_MESSAGE`.
- AC-26: The prompt uses OFFTOPIC for unrelated questions and REFUSE for personal records and adviser actions. `/ask` returns 200 with `refused: true` and `refusal_reason: "off_topic"`.
- AC-27: On the website, an off-topic refusal shows its text without the adviser box or link. Refusals with reason `llm`, `uncited` or `step_limit` show the box with the link, with the right address, target and rel. Answered, clarify and chat replies have no such link.
- AC-28: Leaving Chat at scroll position 500 and opening Plan calls `window.scrollTo(0, 0)`. Going back to Chat calls `window.scrollTo(0, 500)`. Clicking the open tab doesn't scroll.
- AC-29: An off-topic exchange is included in later history like any other completed exchange.
- AC-30: A citation titled "Degree planner: AU2026 to SP2030" shows as "[1] Degree planner: Autumn 2026 to Spring 2030". "Course catalog: CSE 332" and "XAU2026" are unchanged. The prompt tells Claude not to mention internal field names (robust to wording).

- AC-31: Leave Chat at position 500 while waiting; the reply arrives on Plan. Going back calls `window.scrollTo(0, 500)`, then `scrollIntoView({ block: "nearest" })` on the reply's list item. The same holds for an error, on the element containing the alert and "Try again". Opening Plan and Chat again with nothing new calls no `scrollIntoView`. Leaving and returning while still waiting restores the position only; the reply then scrolls into view when it arrives.
- AC-32: The prompt's tool-call rule covers both quarter codes and requirement codes; the CHAT rule itself says not to use REFUSE or OFFTOPIC for greetings, thanks and capability questions; and the prompt says replies use "fits" / "doesn't fit" instead of "feasible". Removing any one of these from the prompt fails a test.

- AC-33: The prompt has the credit-totals rule: with earned credits or completed courses, the plan's total is only what is left to take, Claude says so, and it never suggests a plan that fits leaves the student short of 180. Removing the rule, or either half of it (what the total counts / never suggest short), fails a test. Robust to wording.

## Out of scope
- Saved chats, accounts and login.
- Word-by-word streaming.
- Plan cards inside the chat, or sending a chat plan to the Plan tab.
- Actually contacting a human adviser.
- Rate limits and hosting. Both are needed before the site goes public, because every message costs API credit.
