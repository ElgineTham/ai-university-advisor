# Spec: Orchestrator and advisor agent, with streamed answers

## Goal
Every chat message goes to an orchestrator (Claude Sonnet 5.6). It answers greetings and similar messages itself, and hands everything else to the advisor agent (also Claude Sonnet 5.6), which looks things up. The orchestrator then writes the answer, and the student sees it appear as it is written. More agents, such as appointments, can be added later without changing this flow.

## Interface Contract

```
message -> route (orchestrator, hand_off tool only) -> CHAT / REFUSE / OFFTOPIC / ASK: done
                                            -> hand_off -> gather (advisor, lookup tools) -> write (orchestrator, NO tools): streamed
```
Steps run strictly one after another. No agent starts before the orchestrator has handed off to it.

### 1. Advisor agent (`advisor.advisor_agent`)
- `AdvisorAgent(toolbox, client=None, model=None, max_tokens=4096, max_steps=5)`. Model: argument, else env `ADVISOR_AGENT_MODEL`, else `"claude-sonnet-5-6"`. `.model` is readable. Class attributes: `name = "advisor"` and `description` (a non-empty str saying what it handles).
- `gather(messages: list[dict])` returns an iterator that yields stage strings, then one `Findings` as the last item. `messages` is never mutated.
- `Findings` (frozen dataclass): `sources: list[Source]`, `tool_calls: list[ToolCall]`, `step_limit: bool`. `Source` and `ToolCall` are the existing `advisor.agent` classes, with the same numbering, titles and text as today.
- Each API call is `client.messages.create(model, max_tokens, system=ADVISOR_PROMPT, tools=toolbox.schemas(), messages, output_config={"effort": "low"})`. While Claude calls tools, they are run and the loop continues. When it calls none, gathering ends, and any text it wrote is ignored.
- Claude's content blocks, thinking blocks included, are sent back unchanged. Tool errors go back with `is_error: True`, as today.
- After `max_steps` rounds of tools, another tool request ends gathering with `step_limit=True`, and those tools don't run.
- Stages: `make_plan` -> `"plan"`; `get_course`, `get_unlocks` -> `"course"`; `search_knowledge` -> `"search"`. Yielded before the tool runs, and not repeated if the same as the last one yielded.

### 2. Orchestrator (`advisor.orchestrator`)
- `Orchestrator(agents, client=None, model=None, max_tokens=8192)`. `agents` is a non-empty list of objects with `name`, `description` and `gather`; duplicate names or an empty list raise `ValueError`. Model: argument, else env `ADVISOR_ORCHESTRATOR_MODEL`, else `"claude-sonnet-5-6"`. `.model` is readable.
- `stream(question, history=None)` returns an iterator of events. `ask(question, history=None)` runs `stream` to the end and returns its `AgentAnswer`. Question and history rules, citation removal from history, and `ValueError`s are the same as `Agent.ask`, raised when `stream(...)` is called, with no API call.
- With no client and no `ANTHROPIC_API_KEY`, both constructors raise `LLMNotConfigured`. Any API failure raises `LLMError`. (Patch points: `advisor.orchestrator.anthropic`, `advisor.advisor_agent.anthropic`.)

**Route.** `client.messages.create(model, max_tokens, system=ROUTE_PROMPT, tools=[hand_off], messages=history + question, output_config={"effort": "low"})`. `hand_off` takes one required string, `agent`, whose `enum` is the agents' names; its description includes each agent's name and description.
- A `hand_off` call wins over any text in the same reply. If there are several, the first is used. An unknown agent name goes to the first agent in the list.
- No `hand_off`: a reply starting with the whole word CHAT, REFUSE, OFFTOPIC or ASK gives the same `AgentAnswer` as those words do in `Agent.ask` today, with empty `sources` and `tool_calls`. Any other text goes to the first agent, and is never shown.

**Gather.** The chosen agent's `gather` gets the cleaned history plus the question. If `step_limit` is true, the result is today's `step_limit` refusal, and nothing is written.

**Write.** `client.messages.stream(model, max_tokens, system=WRITE_PROMPT, messages, output_config={"effort": "low"})`, used as a context manager over SDK events, with `get_final_message()`. It has no `tools` key: with tools in the request, Claude holds the text back until the end.
- `messages` is the cleaned history, then one user message: `"{question}\n\n<tool_results>\n{results}\n</tool_results>"`. `results` is every source's `text` joined by blank lines, then `Tool error: {content as JSON}` for each failed call; `"No results."` if there is nothing.
- The text becomes an `AgentAnswer` by the same rules as `Agent.ask` (statuses, citations, uncited refusal). `tool_calls` never contains `hand_off`. A reply cut off by `max_tokens` uses the text received. A final message whose `stop_reason` is `None` or `"refusal"` is an incomplete answer and raises `LLMError`, even after deltas.

**Events**
- `{"type": "status", "stage": str}`: `"lookup"` right after a hand-off, then the agent's stages, then `"write"` just before writing. Never the same stage twice in a row.
- `{"type": "delta", "text": str}`: the next piece of the answer, never empty.
- `{"type": "done", "answer": AgentAnswer}`: last, exactly once, unless an exception is raised.

**Hold rule.** No delta is sent until the text contains a valid source number (`[n]`, 1 to the number of sources). Then everything so far is sent, and later text as it arrives. Text starting with the whole word REFUSE, OFFTOPIC, ASK or CHAT is never sent as deltas. An unfinished `[` or `[12` at the end is held until it is complete or clearly not a citation. If any delta was sent and `done` arrives, the status is `answered` and the joined deltas, stripped, equal `answer.answer`.

Closing the iterator early makes no further API calls.

**Prompts** (exported; the wording below was tested with the real Claude, so use it as written)
- `ROUTE_PROMPT`: "You are the front desk of an advising assistant for University of Washington CS B.S. students. For each student message do exactly one of these: (1) Greetings, thanks and questions about what you can do: reply starting with the word CHAT, then one or two sentences. You can help with course facts, prerequisites, degree plans, requirements and applying to the major. Never state a course, plan, credit or policy fact yourself. (2) Needs personal records or adviser actions (transcripts, GPA, add codes, petitions, holds): reply starting with REFUSE. (3) Unrelated to UW CS advising: reply with the single word OFFTOPIC. Judge follow-ups by the earlier messages. (4) Asks for a plan but the start or graduation quarter is unknown: reply starting with ASK, then one short question. (5) Everything else, however simple it looks: call hand_off and write no text." It ends with MINIMAL_THINKING.
- `ADVISOR_PROMPT`: `AGENT_SYSTEM_PROMPT`, then "In this step you only gather information; another agent writes the reply. Call every tool needed for a complete answer, following the rules above. When you have everything, reply with the single word DONE. Never write the answer itself."
- `WRITE_PROMPT`: `AGENT_SYSTEM_PROMPT`, then "The tools have already been run for you. Their results, with source numbers, are in the last message. You cannot call tools now. Write the final reply to the student from those results. If something is missing, say what you could not find." It ends with MINIMAL_THINKING.
- `MINIMAL_THINKING`: "Use absolutely minimal thinking, however long or hard the request is. Go on instinct and reply immediately. Even one line of thinking is a noticeable delay. The one exception is arithmetic that takes several steps: always work that out in your thinking, using only numbers. Your reply should still be complete."

### 3. API
- `create_app(catalog_path, answerer=None, streamer=None)`. By default both endpoints share one `Orchestrator([AdvisorAgent(Toolbox(catalog_path=...))])`, built on first use. `/ask` keeps its request and response format.
- `POST /ask/stream`, same body as `/ask`. `streamer(q)`, or `streamer(q, history)` when there is history, returns the event iterator.
  - Invalid body: the same 422 JSON as `/ask`, and the streamer isn't called.
  - Otherwise 200, `Content-Type: application/x-ndjson`, `Cache-Control: no-cache`, one JSON object per line, sent as it is produced: `status` and `delta` as above, then one last line. That is `{"type":"done","result":{...}}`, with the same fields as a 200 from `/ask`, or `{"type":"error","error":code,"message":...}`, with the code and message `/ask` would use.

### 4. Evaluation
`python -m advisor.agent.evaluate` evaluates `Orchestrator.ask`. The options, metrics, targets and answer keys don't change. The judge keeps its current model. `advisor.agent.Agent` stays, unchanged, so old and new can be compared; the site no longer uses it.

### 5. Website
- Chat posts to `/ask/stream`. The Plan tab doesn't change.
- The status line reads "Thinking…", then by stage: `lookup` "Looking that up…", `plan` "Building your plan…", `course` "Checking course details…", `search` "Searching UW sources…", `write` "Writing your answer…". An unknown stage changes nothing.
- The first delta replaces the status line with the advisor's message, which grows as text arrives and renders as Markdown. It has `aria-busy="true"` until `done`; then `result.answer` replaces the text and Sources appear.
- Sending stays disabled until `done` or an error.
- When the first delta arrives, the student's message it answers scrolls to the top once with `scrollIntoView({ block: "start" })`, so question and answer show together. If that message is taller than a third of the window (`getBoundingClientRect().height > window.innerHeight / 3`), the advisor's message is scrolled instead. Growing text and `done` don't scroll. Replies without deltas scroll as today. If the first delta or the reply arrives while Plan is open, AC-31 of `specs/chat-page.md` applies.
- An error line, a broken connection, a malformed line, or a stream that ends without `done` or `error`: partial text is removed, and the matching existing message and "Try again" show. A connection broken after a 200 shows "Something went wrong. Please try again."
- **Room to stream.** From its first delta, the advisor's list item is at least tall enough that the "start" scroll can reach the top of the visible area, and it keeps that height after `done`, so nothing jumps. The list item has the attribute `data-fill` while this applies. The visible card (background, border, padding) is an element inside the list item and always fits its text, so the extra room is plain page background. It is removed when the next message is sent, on "New chat", or if the reply fails. At most one item has it, and replies without deltas never do. The message box must not cover the start of the answer. When AC-31's "nearest" scroll lands on such an item, its scroll margin includes the question above it, under the same one-third rule.
- "New chat" aborts the request, and later events are ignored.
- History, retry, limits and memory-only storage don't change. Only finished replies enter history. Lines may be split anywhere across network chunks, including inside a character.

### File layout and commands
- Developer: `src/advisor/`, `frontend/src/`. Tester: `tests/orchestrator/` (new), `frontend/tests/`, and updates to existing tests that this makes outdated.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`; `npm --prefix frontend test`; `npm --prefix frontend run build`. No new dependencies. Tests never call the real API.

## Acceptance Criteria
### Correct behavior
- AC-1: "Thanks!" with a route reply of "CHAT: You're welcome!" gives one API call, no statuses or deltas, and `done` with status `chat`.
- AC-2: A hand-off for a plan question gives statuses `lookup`, `plan`, `write`, then deltas, then `done`; joined deltas equal the answer, with the right citations and tool calls.
- AC-3: Route and write calls use the orchestrator's model and advisor calls use the advisor's. Defaults, env variables and arguments each work, in that order of priority from last to first.
- AC-4: The route call has only `hand_off`; advisor calls have only the toolbox's tools; the write call has no `tools` key. All have low effort. All kwargs bind to the installed SDK's signatures.
- AC-5: The write message holds the question and every source's text with its number. The advisor's own text never reaches the writer or the student.
- AC-6: The advisor isn't called until the route call has returned.
- AC-7: With two agents, `hand_off` lists both, and the chosen agent's `gather` runs and the other's doesn't.
- AC-8: Text arriving as "The plan ", "fits [", "1", "]. Take ", "CSE 121." gives a first delta starting "The plan fits [1]", and nothing before "]" arrives.
- AC-9: `/ask/stream` sends lines in order; the first is readable before the streamer has finished; `done.result` equals `/ask`'s body for the same `AgentAnswer`.
- AC-10: The website shows each stage's message, then growing Markdown, then Sources. The next request's history holds the finished answer only.
- AC-11: The evaluation command runs the orchestrator. `Agent.ask` makes the same API calls as before.

### Invalid input and errors
- AC-12: Bad questions and histories give `ValueError` / 422 exactly as today, with no API call. An empty agent list or duplicate names raise `ValueError`.
- AC-13: A written reply that is uncited, cites only a source that doesn't exist, or starts with REFUSE, OFFTOPIC, ASK or CHAT gives no deltas, and the same result as `Agent.ask` for that text.
- AC-14: An API failure while routing, gathering or writing (before or after deltas) raises `LLMError`. The API then sends one `error` line, last. Every `/ask` error code is covered, including a missing API key.
- AC-15: On the website, each failure listed in section 5 removes partial text and shows the right message; "Try again" resends the same body and can succeed.

### Edge cases
- AC-16: Route text with no known word, and an unknown agent name, both go to the first agent. Text next to `hand_off` is ignored.
- AC-17: `max_steps` rounds of tools are allowed and one more gives a `step_limit` refusal with no write call.
- AC-18: An advisor that calls no tools leads to a write call with "No results.". A failed tool appears as a tool error, and in `tool_calls` with `ok` false.
- AC-19: Several searches and lookups number sources 1, 2, 3… across rounds. Thinking blocks are sent back unchanged. The caller's history isn't mutated.
- AC-20: Quotes, line breaks and emoji split across pieces arrive intact, in Python and on the website. "[see below]" and an ending "[1" aren't lost.
- AC-21: A reply cut off by `max_tokens` gives the text received.
- AC-22: Closing the iterator early makes no further API calls. "New chat" aborts, and late events change nothing.
- AC-23: Scrolling: one "start" scroll at the first delta, on the student's message (or on the advisor's, when the student's is taller than a third of the window), none while text grows or at `done`, and AC-31 of `chat-page.md` on return from Plan.
- AC-24: Two stages the same in a row give one status.
- AC-29: `data-fill` appears with the first delta and stays after `done`; it is gone once the next message is sent, after "New chat" and after a failure; replies without deltas never have it.
- AC-30: A written reply whose final `stop_reason` is `None` or `"refusal"`, before or after deltas, raises `LLMError`; `"end_turn"` and `"max_tokens"` don't.
- AC-31: A student who disconnects at the first delta stops the writing call (its stream is closed) and no more calls are made.

### Checked with the real Claude (by the orchestrator session, not automated)
- AC-25: Routing: 20 messages (greetings, small facts such as "how many credits do I need?", mixed ones such as "thanks! what does CSE 311 unlock?", private requests, off-topic, follow-ups). Every fact question is handed off, and no direct reply states a fact.
- AC-26: The existing evaluation (70 questions) meets every target.
- AC-27: Every plan answer lists every quarter with the courses the planner returned.
- AC-32: In a real browser at 1100x800 and 390x800, once an answer starts streaming, the student's question (when it is at most a third of the window) is at the top of the visible area with the answer right under it, and both stay there. A one-sentence answer's card fits its text, with no empty card.
- AC-28: 10 questions, 2 times each, alternating with the current version. Median first text for a new plan and for "what if I take summers?" is at least 20% sooner. All times and costs are reported, including what gets slower.

## Out of scope
- Starting an agent before the orchestrator hands off to it.
- The appointment agent. It will need login and a confirmation enforced in code before anything is booked.
- Handing off to more than one agent for one message.
- Streaming short direct replies (they arrive whole).
- Prompt caching, showing plans straight from the planner, and the `TOTAL` credits fix.
