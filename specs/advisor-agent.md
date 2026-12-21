# Spec: advisor-agent (3b)

## Goal
Make `POST /ask` agentic. Claude gets the four advisor tools from spec 3a. It decides which to call, or none, and answers only from what the tools returned, citing them. It refuses personal or adviser-only questions and can ask a clarifying question when needed. Add an evaluation that measures tool choice, arguments, retrieval, refusals and answer quality on the answer keys.

## Interface Contract

### Packages and files
- Language: Python 3.12. New package `src/advisor/agent/`, imported as `from advisor.agent import Agent, AgentAnswer, Source, ToolCall, AGENT_SYSTEM_PROMPT` and `from advisor.agent.evaluate import load_tool_gold, evaluate_agent, AGENT_TARGETS`.
- Reuses:
  - `advisor.tools` (Toolbox, TOOL_NAMES);
  - `advisor.knowledge.answer.REFUSAL_MESSAGE`;
  - `advisor.knowledge.llm` (`DEFAULT_MODEL`, `AnthropicLLM` as the judge);
  - `advisor.knowledge.evaluate` (`load_gold`, `FAITHFULNESS_PROMPT`, `RELEVANCE_PROMPT`, the same judge-reply parsing rules);
  - `advisor.knowledge.errors` (`LLMError`, `LLMNotConfigured`, `EvalError`).
- `advisor.knowledge.answer.answer_question` and `advisor.knowledge.evaluate` stay unchanged. They are still used by the spec 2 evaluation.
- No new dependencies.

### Data types (frozen dataclasses)
- `Source(n: int, kind: str, id: str, title: str, source: str | None, text: str)`:
  - `n` is the 1-based source number Claude saw;
  - `kind` is `"chunk"` or `"tool"`;
  - `text` is exactly the text block Claude was shown for that source, including its `[n]` header line.
- `ToolCall(name: str, input: dict, ok: bool, content: dict)`: one executed tool call, with `input` exactly as Claude sent it and `content` the `ToolResult.content`.
- `AgentAnswer(question: str, answer: str, status: str, refusal_reason: str | None, citations: list[Source], sources: list[Source], tool_calls: list[ToolCall], raw: str | None)`:
  - `status` is `"answered"`, `"refused"` or `"clarify"`;
  - `refusal_reason` is `None` unless `status == "refused"`, in which case it is `"llm"`, `"uncited"` or `"step_limit"`.

### `Agent(toolbox, client=None, model=None, max_tokens=1024, max_steps=5)`
- `toolbox`: an `advisor.tools.Toolbox`, or any object with `.schemas()` and `.run(name, input)` that behaves the same way.
- `client`: an object with `.messages.create(**kwargs)` returning an Anthropic Messages-API response. If None:
  - an empty or unset `ANTHROPIC_API_KEY` raises `LLMNotConfigured` at construction;
  - otherwise it uses `anthropic.Anthropic()`.
- `model`: the argument, else `ADVISOR_LLM_MODEL`, else `DEFAULT_MODEL`. It is exposed as the read-only property `.model`.
- `max_tokens` and `max_steps` must be ints ≥ 1 (bool rejected), else `ValueError`.

### `Agent.ask(question: str) -> AgentAnswer`
- **Input:** `question` must be a str whose stripped length is 1 to 1000, else `ValueError`. `q` is the stripped question.
- **Each API call** is exactly `client.messages.create(model=<model>, max_tokens=<max_tokens>, system=AGENT_SYSTEM_PROMPT, tools=toolbox.schemas(), messages=<messages>)`. No other keyword arguments are sent; in particular, no `temperature`. The first `messages` is `[{"role": "user", "content": q}]`.
- **Response reading:** `resp.content` is a list of blocks.
  - A block with `type == "text"` contributes `block.text`.
  - A block with `type == "tool_use"` has `block.id`, `block.name` and `block.input`.
  - Other block types are ignored.
- **The loop.** `rounds` starts at 0.
  1. Call the API.
  2. If the response has no tool_use blocks, the text of its text blocks, joined in order with `""` (nothing added in between), is the final reply. Stop.
  3. If it has tool_use blocks and `rounds == max_steps`, stop with a refusal (`step_limit`). Don't execute them.
  4. Otherwise execute every tool_use block in order with `toolbox.run(block.name, block.input)` and record a `ToolCall` for each. Then append two messages:
     - an assistant message `{"role": "assistant", "content": [...]}` listing that response's text and tool_use blocks in order, as dicts `{"type": "text", "text": ...}` and `{"type": "tool_use", "id": ..., "name": ..., "input": ...}`;
     - one user message whose content is a list of `{"type": "tool_result", "tool_use_id": <block.id>, "content": <str>, "is_error": <bool>}`, one per tool_use, in the same order.

     Then `rounds += 1` and go to step 1.
  - So there are at most `max_steps + 1` API calls per question.
- **Source numbering.** Numbers continue across the whole conversation, starting at 1, in execution order. The tool_result `content` string is built as follows:
  - **search_knowledge, ok:** each result becomes a chunk source with the text `"[n] <title> (<source>)\n<text>"`. The results are joined with `"\n\n"`. Zero results gives the content `"No results."` and no sources.
  - **get_course, get_unlocks or make_plan, ok:** one tool source with the text `"[n] <title> (<source or 'advisor tool'>)\n" + json.dumps(content, ensure_ascii=False)`.
    - **get_course:** title `"Course catalog: <content.id>"`, id `"get_course:<content.id>"`, source `content.source`.
    - **get_unlocks:** title `"Course catalog: courses unlocked by <content.id>"`, id `"get_unlocks:<content.id>"`, source `None`.
    - **make_plan:** title `"Degree planner: <input.start> to <input.graduate_by>"`, id `"make_plan:<input.start>-<input.graduate_by>"`, source `None`.
  - **Any tool, not ok:** `json.dumps(content)` with `is_error: true`, and no source number.
  - Each chunk source has `id`, `title` and `source` from the result item and `kind "chunk"`. Tool sources have `kind "tool"`.
- **Final reply processing**, with `raw` the joined final text and `t = raw.strip()`, checked in this order. A "whole word" here means the next character is absent or is not a letter, digit or underscore (regex `^REFUSE\b`, `^ASK\b`), case-sensitive.
  1. `t` starts with the whole word `REFUSE`: `status "refused"`, `refusal_reason "llm"`.
  2. `t` starts with the whole word `ASK`: `status "clarify"`. The answer is `t` with the leading `ASK`, then any leading `:` and whitespace, removed.
     - If that leaves an empty string, the result is instead `"refused"` / `"uncited"`.
     - Clarify answers need no citations, and `citations` is `[]`.
  3. Citations: every `[digits]` in `t` with at most 9 digits whose number is a valid source number `1..N`, de-duplicated, in first-appearance order. None gives `"refused"` / `"uncited"`.
  4. Otherwise `status "answered"`, `answer = t`, and `citations` is the cited `Source`s in that order.
- **Refusals:**
  - Every refusal (llm, uncited, step_limit) has `answer == REFUSAL_MESSAGE` and `citations == []`.
  - `sources` and `tool_calls` still list everything that happened.
  - `raw` is the final text, or `None` for step_limit.
- **Errors:** any exception from `client.messages.create` raises `LLMError`, carrying the original as `__cause__`. Tool problems never raise, because they come back to Claude as error results.
- **Side effects:** only the API calls and tool executions. The toolbox may read the knowledge base.

### `AGENT_SYSTEM_PROMPT`
A module constant str. Its wording is up to the developer, but it must:
- tell Claude it advises UW Allen School CS B.S. students;
- tell it to use the tools rather than its own memory for course facts, plans and policies;
- tell it to answer only from tool results and cite each claim with the `[n]` numbers shown in the tool results;
- tell it never to make up courses, rules, numbers or deadlines;
- tell it to reply starting with `REFUSE` for questions needing personal records or adviser actions (transcripts, GPA, add codes, petitions, holds), or unrelated to UW CS advising;
- tell it to reply starting with `ASK` followed by one short question when it needs information it can't look up, such as the student's start and graduation quarters for a plan;
- tell it to use `make_plan` quarters in the `AU2026` format.

### `POST /ask` (changes to `advisor.api`)
- Request validation, the 422 rules and the error-body rules are unchanged from spec 2.
- `create_app(catalog_path, answerer=None)`: `answerer` is now a callable `(str) -> AgentAnswer`.
- **Default answerer:**
  - Built lazily on the first `/ask` and cached after a successful build; a failed build is retried next time.
  - An empty or unset `ANTHROPIC_API_KEY` gives `LLMNotConfigured`.
  - Otherwise it builds `Agent(Toolbox(catalog_path=<the app's catalog_path>))`.
  - It no longer checks the knowledge base. If the knowledge base is missing, only search_knowledge fails, and that failure goes back to Claude as a tool error.
- **200 body**, exactly these keys:
  ```
  {"answer": str, "status": "answered"|"refused"|"clarify", "refused": bool,
   "refusal_reason": null|"llm"|"uncited"|"step_limit",
   "citations": [{"n", "kind", "id", "title", "source"}],
   "retrieved": [{"id", "title", "source"}],
   "tool_calls": [{"name", "input", "ok"}]}
  ```
  - `refused` is `status == "refused"`.
  - `retrieved` lists the chunk sources (`kind "chunk"`), de-duplicated by id in first-seen order.
- **Error mapping:**
  - `LLMNotConfigured` gives 503 `llm_not_configured`;
  - `LLMError` gives 502 `llm_error`;
  - `KnowledgeError` gives 503 `knowledge_base_unavailable`;
  - any other exception gives 503 `internal_error`, with the message `"Unexpected error while answering."`.
- This **replaces** the `/ask` response and default-answerer rules of `specs/rag-backend.md` (AC-10, AC-20 and AC-21 there). The tester updates `tests/answering/test_api_ask.py` to this contract.

### Evaluation (`advisor.agent.evaluate`)
- **Inputs:**
  - `eval/questions.jsonl`, loaded with spec 2's `load_gold`. The expected behavior comes from the category: `fact` and `prose` expect `search_knowledge`, and `refuse` expects a refusal.
  - `eval/tool_questions.jsonl`, loaded with `load_tool_gold(path) -> list[ToolGoldItem]`. Each line has exactly these keys:
    - `id`: unique across **both** files;
    - `question`;
    - `category`: `"fact"`;
    - `relevant`: a list of str;
    - `must_mention`: a list of str (tool-JSON facts, from spec 3a);
    - `expected_call`: `{"name": one of get_course | get_unlocks | make_plan, "input": dict}`;
    - `answer_must_mention`: a non-empty list of non-empty str, which are facts the final answer text must contain.
  - Violations raise `EvalError` with `line <N>`, using spec 2's rules for blank lines, the `\n` split and missing or empty files.
- **`evaluate_agent(gold, tool_gold, ask, toolbox, judge=None) -> AgentEvalReport`.** `ask` is a callable `(str) -> AgentAnswer`, and `toolbox` resolves expected calls. Each item in `gold + tool_gold` is asked once, in that order.
  - **Tool choice:** n = fact/prose items plus tool items.
    - For a fact/prose item, the choice is correct if `search_knowledge` was called at least once.
    - For a tool item, it is correct if the expected tool name was called at least once.
    - `tool_choice_accuracy` is the fraction correct.
  - **Arguments:** over tool items where the expected tool was called.
    - The arguments are correct if at least one call of that tool **is ok** (`ToolCall.ok` is True) and matches. A failed call never counts, for any tool.
      - **get_course / get_unlocks:** its `content["id"]` equals `toolbox.run(expected_call)`'s `content["id"]`.
      - **make_plan:** stripped, uppercased `start` and `graduate_by` are equal, and every other key in the expected input has an equal value in the call input. `completed` is compared as a set of course ids, each uppercased with all whitespace and hyphens removed, so spelling, order and duplicates don't matter; a missing or extra course doesn't match. If the expected input has `completed` and the call's value is absent or not a list of str, it doesn't match (and never raises). Keys that are only in the call input are ignored.
    - `argument_accuracy` is the fraction correct, or `None` if n is 0.
  - **Effort:**
    - `avg_tool_calls` is the mean number of `tool_calls` over all items.
    - `step_limit_hits` is the count of `refusal_reason == "step_limit"`.
    - `refuse_without_tools` is the fraction of refuse items with zero tool calls (no target).
  - **Retrieval:** over fact/prose items where search_knowledge was called. `search_hit_rate` is the fraction where any `relevant` id appears among the item's chunk sources.
  - **Refusals:**
    - `refusal_accuracy` is the fraction of refuse items with `status == "refused"`.
    - `false_refusal_rate` is the fraction of fact/prose and tool items with `status == "refused"`.
    - `clarify_rate` is the fraction of all items with `status == "clarify"`.
  - **Answer facts:** `must_mention_coverage` is averaged over answered (`status == "answered"`) non-refuse items. The phrases are `must_mention` for gold items and `answer_must_mention` for tool items, matched case-insensitively as substrings of `answer`. Items with no phrases are skipped.
  - **Judge** (only if `judge` is given; answered non-refuse items only): two calls per item, faithfulness then relevance.
    - The prompts are spec 2's `FAITHFULNESS_PROMPT` and `RELEVANCE_PROMPT`, with the same reply parsing, scoring and judge-error rules.
    - The faithfulness message contains the question, all of the item's `Source.text` blocks joined by `"\n\n"`, and the answer.
    - The results are `faithfulness`, `answer_relevance` and `judge_errors`.
  - All rates are rounded to 4 decimals, and are `None` when their n is 0.
  - `LLMError` and `LLMNotConfigured` from `ask` or `judge` propagate.
- **`AgentEvalReport.to_dict()`:**
  ```
  {"tools": {"n", "tool_choice_accuracy", "argument_accuracy", "avg_tool_calls", "step_limit_hits", "refuse_without_tools"},
   "retrieval": {"n", "search_hit_rate"},
   "generation": {"refusal_accuracy", "false_refusal_rate", "clarify_rate", "n_answered",
                  "must_mention_coverage", "faithfulness", "answer_relevance", "judge_errors"},
   "items": [{"id", "source_file": "questions"|"tool_questions", "status", "refusal_reason",
              "tools_called": [names in order], "tool_choice_correct": bool|None,
              "arguments_correct": bool|None, "search_hit": bool|None,
              "must_mention_coverage": float|None, "faithfulness": float|None, "answer_relevance": float|None}]}
  ```
  - `n_answered` counts non-refuse items with `status == "answered"`.
  - Per-item fields are `None` when not applicable.
  - The result is `json.dumps`-able.
- **`AGENT_TARGETS`** = `{"tool_choice_accuracy": 0.90, "argument_accuracy": 0.90, "search_hit_rate": 0.85, "refusal_accuracy": 0.90, "false_refusal_rate": 0.10, "faithfulness": 0.90, "answer_relevance": 0.80, "avg_tool_calls": 3.0}`. `false_refusal_rate` and `avg_tool_calls` are maximums; the rest are minimums.
- **CLI:** `python -m advisor.agent.evaluate [--gold eval/questions.jsonl] [--tool-gold eval/tool_questions.jsonl] [--limit N] [--no-judge] [--out PATH]`.
  - Relative paths resolve against the project root, and `.env` is loaded like the API does (`override=False`).
  - It builds `Agent(Toolbox())`, and `AnthropicLLM()` as the judge unless `--no-judge` is given.
  - `--limit N` (int ≥ 1) uses only the first N items of the combined list, in order.
  - It prints one line per metric, as `<name>: <value>`, with ` (target <op> <target>, PASS|MISS)` appended for metrics in `AGENT_TARGETS`.
  - It writes `to_dict()` JSON to `--out` if given.
  - It exits 0 when the run completes, whether or not targets are met. It exits 1, with the message on stderr and no traceback, on `EvalError`, `LLMNotConfigured` or `LLMError`.

### Answer-key extension (tester-owned)
- Every `eval/tool_questions.jsonl` item gains `answer_must_mention`: short facts a correct final answer must contain as plain text, e.g. `["CSE 311"]` for "what do I need before CSE 332?". Prefer course ids and numbers over phrasing that Claude might word differently. Avoid facts that a correct answer could easily word differently (e.g. "Autumn" vs "AU") and facts so short they match by accident (e.g. a bare "4", which also matches "CSE 142"). Matching stays plain substring matching; if needed, reword the question so that the correct answer must contain the fact. Each fact is checked by hand against the data files.
- Ids must be unique across both answer-key files.
- `eval/questions.jsonl` is unchanged.

### Test command and file layout
- Test command: `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests -p no:cacheprovider -q`. The new tests are in `tests/agent/`.
- Implementation (developer): `src/advisor/agent/` and `src/advisor/api.py`.
- Tests (tester):
  - `tests/agent/`;
  - updates to `tests/answering/test_api_ask.py` (and any other test that pins the old `/ask` contract);
  - updates to `tests/tools/test_tool_answer_key.py` for the new key;
  - `eval/tool_questions.jsonl`.
- Tests never call the real Anthropic API. They use a fake `client` with scripted responses, or a fake `ask` or judge, plus fake or real toolboxes. No test downloads models.

## Acceptance Criteria

### Correct behavior
- AC-1: **No tool call.** With a fake client whose first response is text `"REFUSE personal"` and no tool_use:
  - `ask("What is my GPA?")` returns `status "refused"`, `refusal_reason "llm"`, `answer == REFUSAL_MESSAGE` and `tool_calls == []`;
  - exactly 1 API call was made, with exactly the keyword arguments in the contract (model, max_tokens, system, tools == toolbox.schemas(), messages), and no `temperature`.
- AC-2: **One tool round.**
  1. Response 1 is tool_use `get_course {"course_id": "cse332"}` (id `"t1"`).
  2. Response 2 is the text `"CSE 332 requires CSE 311 [1]."`.

  With the real Toolbox, the result is `status "answered"` with that answer and one citation: `Source(n=1, kind="tool", id="get_course:CSE 332", title="Course catalog: CSE 332", ...)`. The second API call's messages are exactly:
  - the user question;
  - the assistant message `[{"type": "tool_use", "id": "t1", "name": "get_course", "input": {"course_id": "cse332"}}]`;
  - a user message with one tool_result: `tool_use_id "t1"`, `is_error false`, and content starting with `"[1] Course catalog: CSE 332 ("`, followed after the newline by exactly `json.dumps(content, ensure_ascii=False)`.
- AC-3: **Numbering across rounds.**
  1. Round 1: search_knowledge returns 2 chunks (fake retriever), numbered [1] and [2].
  2. Round 2: get_unlocks gives [3].
  3. The final text cites `[3]` and `[1]`.

  Citations are in the order [3], [1]. `sources` has 3 entries with n 1, 2 and 3, and the chunk sources' text is exactly `"[n] <title> (<source>)\n<text>"`.
- AC-4: **Several tool_use blocks in one response** are all executed in order and returned in one user message with tool_results in the same order. If the response also contains a text block, it is echoed in the assistant message, in order.
- AC-5: **A tool error goes back to Claude.** A tool_use `get_course {"course_id": "CSE 999"}` gives a tool_result with `is_error true` and content `json.dumps({"error": "unknown_course", ...})`, and no source number. The loop continues. The `ToolCall` has `ok False`.
- AC-6: **Clarify.** A final text of `"ASK: Which quarter do you start and plan to graduate?"` gives `status "clarify"`, the answer `"Which quarter do you start and plan to graduate?"`, `refusal_reason None`, and `citations []`.
- AC-7: **Model selection:** the `model` argument beats `ADVISOR_LLM_MODEL`, which beats `DEFAULT_MODEL`. The chosen model is sent on every API call.
- AC-8: **`/ask` with an injected answerer** returning a known `AgentAnswer` gives 200 and exactly the contract keys and values. `retrieved` is de-duplicated chunk sources only, and `tool_calls` carries name/input/ok.
- AC-9: **Default answerer with a key set** (the client is faked by patching `anthropic.Anthropic`, or the Agent's client factory, as exposed by the public module `advisor.agent`) builds once and caches. With `ADVISOR_KB_DB` pointing at a missing path, `/ask` still returns 200; a scripted search_knowledge call just gets a tool error.
- AC-10: **`evaluate_agent`** with a scripted fake `ask` over a mini gold of 1 fact, 1 prose, 1 refuse and 2 tool items (get_course, make_plan):
  - it computes every metric by hand-checkable formulas, including `argument_accuracy` through toolbox resolution (`"cse332"` matches expected `"CSE 332"`);
  - for make_plan, matching uses the start/graduate_by normalization, and a matching call with `ok False` does not count;
  - judge metrics use a fake judge, with call order faithfulness then relevance;
  - the faithfulness message contains every `Source.text` and the answer.
- AC-11: **Real answer key.** `load_tool_gold("eval/tool_questions.jsonl")` succeeds. Every item has non-empty `answer_must_mention`, and ids don't collide with `eval/questions.jsonl`.
- AC-12: **`AGENT_SYSTEM_PROMPT`** contains the required instructions: "REFUSE", "ASK", citation with `[`, tool use, never making things up, the personal-records/adviser examples, and "AU2026". The check is case-insensitive and robust to wording.
- AC-13: **CLI** with fakes (patched Agent/Toolbox/AnthropicLLM as looked up by `advisor.agent.evaluate`):
  - the metric line format and PASS/MISS, with `<=` for the maximum metrics;
  - `--limit 2` asks exactly 2 questions;
  - `--no-judge` never builds the judge;
  - `--out` writes `to_dict()`;
  - exit 0 when targets are missed;
  - exit 1 plus stderr for a missing gold file and for no API key.

### Invalid input and errors
- AC-14: `ask` with `""`, `"   "`, a 1001-character string after stripping, or a non-str raises `ValueError` and makes no API call.
- AC-15: `Agent(toolbox)` with no client and no or empty `ANTHROPIC_API_KEY` raises `LLMNotConfigured`. `max_steps` or `max_tokens` of `0`, `True` or `"5"` raises `ValueError`.
- AC-16: A client whose `create` raises `RuntimeError("boom")` makes `ask` raise `LLMError` with `__cause__` being that error. Through `/ask` this gives 502 `llm_error`.
- AC-17: The final reply is uncited text (`"CSE 332 is great."`), cites only out-of-range numbers (`"[7]"` with 2 sources), or is empty: `status "refused"`, `refusal_reason "uncited"`.
- AC-18: An `ASK` reply with nothing after it (`"ASK:"`) gives `"refused"` / `"uncited"`.
- AC-19: `/ask` with no key gives 503 `llm_not_configured`. An answerer raising `ValueError("secret")` gives 503 `internal_error` with no "secret" in the body. The 422 cases from spec 2 are unchanged.
- AC-20: `load_tool_gold` raises `EvalError` naming the line for: a missing `answer_must_mention`, an empty one, an unknown `expected_call.name` (including `"search_knowledge"`), a non-dict input, an extra key, a duplicate id, a missing file and an empty file. `evaluate_agent` raises `EvalError` for an id shared between gold and tool_gold.

### Edge cases
- AC-21: **Step limit.** With `max_steps=2` and a client that always returns a tool_use: exactly 3 API calls, 2 tool rounds executed (the 3rd tool_use isn't executed), and `status "refused"` / `"step_limit"`, `raw None`. With `max_steps=1`, the 2nd API call's tool_use isn't executed.
- AC-22: A search_knowledge result with zero chunks gives the tool_result content `"No results."` and consumes no source number. The next source is still numbered 1.
- AC-23: A citation of 10+ digits is ignored, and a duplicated citation `[1] ... [1]` is listed once.
- AC-24: A question of exactly 1000 characters after stripping is accepted. Surrounding whitespace is stripped before the first API call.
- AC-25: Non-text, non-tool_use blocks (e.g. `type "thinking"`, even one with a `.text` attribute) are ignored, both in the final text and in the echoed assistant message.
- AC-26: A text reply starting with lowercase `"refuse"` isn't a refusal by rule 1. It's judged by the citation rule. Leading whitespace before `REFUSE` or `ASK` is allowed, since `t` is stripped.
- AC-29: **Completed courses in argument accuracy.** With expected `completed` `["cse121", "cse122", "cse123"]` and matching quarters, an ok make_plan call with `["CSE 123", "cse-121", "CSE 122"]` is correct, also with a duplicate added. One course missing, one extra, `completed` absent, or a non-list value is incorrect. Other keys, such as a credit limit, still need equal values.
- AC-27: **Whole-word prefixes.** `"ASK Which quarter?"` and `"ASK: Which quarter?"` are both `clarify` with the answer `"Which quarter?"`. `"REFUSE"`, `"REFUSE: x"` and `"REFUSE x"` are refused / `llm`. `"ASKING your adviser helps [1]."` and `"REFUSED petitions can be resubmitted [1]."`, with 1 source, are `answered` with the full text; without a valid citation they are refused / `uncited`.
- AC-28: **Text joining.** A final response with text blocks `"CSE 332 requires "` and `"CSE 311 [1]."` (1 source) gives the answer `"CSE 332 requires CSE 311 [1]."`, and `raw` is the same string.

## Out of scope
- Multi-turn conversation history. Each `/ask` is one question; history comes with the chat page spec.
- Streaming, the chat page UI, authentication, rate limiting and cost tracking.
- Changing the tools from spec 3a, or the spec 2 RAG pipeline and its evaluation.
- Running the real evaluation in tests. The real run is a manual CLI step that needs the user's API key and costs money.
