# Spec: rag-backend (hybrid retrieval + Claude answers + /ask + evaluation)

## Goal
A student asks a question about the UW CS B.S. and gets an answer written only from the knowledge base built by `specs/knowledge-base.md`, with citations. When the sources don't cover the question, or it needs personal data or an adviser, the student gets a referral to a human adviser instead. Retrieval is hybrid: BM25 keyword search plus Chroma semantic search, merged with reciprocal rank fusion (RRF). The answer is exposed as `POST /ask` on the existing FastAPI app. An evaluation harness scores retrieval (does it find the right chunks?) and generation (is the answer faithful to the chunks and relevant to the question? does it refuse when it should?).

## Interface Contract

### Environment and dependencies
- Python ≥ 3.11, in the project `.venv/`. Add `anthropic` and `python-dotenv` to `pyproject.toml` `dependencies`.
- Depends on the finished `advisor.knowledge` package from `specs/knowledge-base.md`: `Chunk`, `ChunkStore`, the errors, and `data/knowledge/chunks.jsonl`.
- New modules live in `src/advisor/knowledge/`. `src/advisor/api.py` is extended.
- **Environment variables:**
  - `ANTHROPIC_API_KEY`: needed only for real LLM calls.
  - `ADVISOR_LLM_MODEL`: optional override of the Claude model id.
  - `ADVISOR_KB_DB`: optional path to the Chroma db. The default is `<project root>/data/knowledge/chroma`.
- **`.env`:** when `advisor.api` is imported, it calls `dotenv.load_dotenv(<project root>/.env, override=False)`. A missing `.env` is not an error, and a real environment variable wins over `.env`. The project root is `Path(api.__file__).resolve().parents[2]`.
- **Tests never call the real Anthropic API, never download an embedding model, and never need a key.**

### Errors (`advisor.knowledge.errors`, added to the existing module)
- `LLMNotConfigured(KnowledgeError)`: no API key, and no client was injected.
- `LLMError(KnowledgeError)`: the LLM call failed. Its message contains the underlying error text.
- `EvalError(KnowledgeError)`: a bad answer-key file. Its message contains `line <N>` (1-based) when the problem is on a specific line.

### Tokenizer and BM25 (`advisor.knowledge.bm25`)
- `tokenize(text: str) -> list[str]`, in order:
  1. `text.lower()`.
  2. Insert a space between a letter and a following digit: `re.sub(r"([^\W\d_])(\d)", r"\1 \2", s)`. So `"cse311"` becomes `"cse 311"`.
  3. Tokens are `re.findall(r"[^\W_]+", s)`. Unicode letters and digits are kept; punctuation and `_` are separators.
  4. Drop stopwords. The exact set is: `a an and are as at be by can do does for from how i in is it me my of on or the to what when where which who why with you your`.
  5. Map synonyms: `prereq`, `prereqs`, `prerequisites` → `prerequisite`; `reqs`, `requirements` → `requirement`.
  - The output keeps order and duplicates.
  - Examples:
    - `"What are the prereqs for CSE311?"` → `["prerequisite", "cse", "311"]`
    - `"Prerequisites (prereqs): CSE 123"` → `["prerequisite", "prerequisite", "cse", "123"]`
- `BM25Index(docs: Sequence[tuple[str, str]], k1: float = 1.5, b: float = 0.75)`
  - `docs` holds `(id, text)` pairs. A duplicate id raises `ValueError`.
  - `k1` must be > 0 and `b` must be in [0, 1], else `ValueError`.
- `BM25Index.search(query: str, k: int) -> list[tuple[str, float]]`:
  - `k` must be an int ≥ 1 (bool rejected), else `ValueError`.
  - Let N = the number of docs, `n_t` = the number of docs containing term t, `tf` = the count of t in the doc's tokens, `dl` = the doc's token count, and `avgdl` = the mean `dl` over all docs.
  - Over the **unique** query tokens, a doc's score is
    `score = Σ_t ln(1 + (N − n_t + 0.5)/(n_t + 0.5)) · tf·(k1+1) / (tf + k1·(1 − b + b·dl/avgdl))`
  - Returns only docs with score > 0, sorted by score descending, then by id ascending, at most `k`.
  - An empty index, a query with no tokens, or `avgdl == 0` returns `[]`.
  - Deterministic.

### Fusion (`advisor.knowledge.fusion`)
- `rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]`:
  - Each id scores `Σ 1/(k + rank)` over the lists it appears in, where rank counts from 1 within that list.
  - Repeats within a list are removed first (keeping the first occurrence), and ranks are then counted on the de-duplicated list. So `["a","a","b"]` gives `a` rank 1 and `b` rank 2.
  - Results are sorted by score descending, then by id ascending.
  - `k` must be an int ≥ 1 (bool rejected), else `ValueError`.
  - Empty input, or only empty lists, returns `[]`.

### Retriever (`advisor.knowledge.retriever`)
- `Retrieved`: a frozen dataclass with fields `chunk: Chunk`, `score: float` (the RRF score), `bm25_rank: int | None` and `semantic_rank: int | None`. The ranks count from 1 and are `None` if the chunk wasn't in that list.
- `HybridRetriever(store, k_each: int = 20, top_n: int = 6, degree: str = "cs")`
  - `store` is duck-typed. It needs `all_chunks(degree)` and `semantic_search(query, k, degree)`, as in `ChunkStore`.
  - On construction, it builds a `BM25Index` from `[(c.id, c.text) for c in store.all_chunks(degree)]`.
  - `k_each` and `top_n` must be ints ≥ 1 (bool rejected), else `ValueError`.
- `retrieve(question: str) -> list[Retrieved]`:
  - The question must be a str that is non-empty after strip, else `ValueError`.
  - Steps:
    1. `bm = [id for id, _ in bm25.search(question, k_each)]`
    2. `sem = [id for id, _ in store.semantic_search(question, k_each, degree)]`
    3. `fused = rrf([bm, sem])`
    4. Return the first `top_n` as `Retrieved`, with chunks taken from the chunks loaded at construction.
  - Ids returned by `semantic_search` that aren't among the loaded chunks are skipped.
  - Deterministic for a deterministic store.

### LLM (`advisor.knowledge.llm`)
- An LLM is any callable `llm(system: str, user: str) -> str`.
- `AnthropicLLM(model: str | None = None, max_tokens: int = 1024, client=None)`:
  - **Model:** `model` if given, else env `ADVISOR_LLM_MODEL`, else the module constant `DEFAULT_MODEL`. The developer picks a current Claude model id from Anthropic's docs and names it in the README.
  - **Client:** if `client` is `None`, `ANTHROPIC_API_KEY` must be set and non-empty, otherwise `LLMNotConfigured` is raised at construction. It then creates `anthropic.Anthropic()`. If `client` is given, no key is needed.
  - `__call__(system, user)` calls `client.messages.create(model=<model>, max_tokens=<max_tokens>, system=system, messages=[{"role": "user", "content": user}])`. No other keyword arguments are sent; in particular no `temperature`, which the `anthropic` SDK no longer accepts. It returns the `.text` of all content blocks with `type == "text"`, concatenated in order.
  - Any exception raised by `messages.create` is re-raised as `LLMError`, with the original message in its message.
  - `model` is a read-only attribute.

### Answering (`advisor.knowledge.answer`)
- `REFUSAL_MESSAGE = "I can't answer that reliably from the information I have. Please contact an Allen School academic adviser."`
- `SYSTEM_PROMPT`: a module constant str. Its exact wording is up to the developer, but it must:
  - tell the model to answer only from the numbered sources;
  - require a citation `[n]` after each claim;
  - tell the model to reply starting with `REFUSE` when the sources don't contain the answer, or when the question needs the student's personal records or an adviser action (such as add codes, petitions, holds, GPA or transcript);
  - forbid making up courses, rules or numbers.
- `Answer`: a frozen dataclass with these fields:
  - `question: str`
  - `answer: str`
  - `refused: bool`
  - `refusal_reason: str | None`: `None`, `"no_sources"`, `"llm"` or `"uncited"`
  - `citations: list[Retrieved]`
  - `retrieved: list[Retrieved]`
  - `raw: str | None`
- `answer_question(question: str, retriever, llm) -> Answer`:
  - The question must be a str that is non-empty after strip and at most 1000 characters (after strip), else `ValueError`.
  - Calls `retriever.retrieve(question.strip())`.
  - **No sources:** if retrieval returns `[]`, the result is refused, with reason `"no_sources"` and `raw=None`. The LLM is not called.
  - **The LLM call** is `llm(SYSTEM_PROMPT, user_message)`, made exactly once. `user_message` is exactly:
    ```
    Question: <stripped question>

    Sources:
    [1] <title> (<source>)
    <text>

    [2] <title> (<source>)
    <text>
    ```
    That is: `"Question: " + q + "\n\nSources:\n" + "\n\n".join(f"[{i}] {c.title} ({c.source})\n{c.text}" for i, c in enumerate(chunks, 1))`.
  - **Parsing the reply** (`raw` = the reply as returned):
    - If `raw.strip()` starts with `REFUSE`, the result is refused with reason `"llm"`.
    - Otherwise, the citations are every `[n]` matched by `\[(\d+)\]` with 1 ≤ n ≤ number of sources. They're deduplicated and kept in order of first appearance, then mapped to the corresponding `Retrieved` items. Out-of-range numbers are ignored.
    - If there are no valid citations, the result is refused with reason `"uncited"`. Uncited answers are never shown.
    - Otherwise `answer = raw.strip()` (the `[n]` markers are kept), `refused=False` and `refusal_reason=None`.
  - **For every refusal**, `answer == REFUSAL_MESSAGE` and `citations == []`. `retrieved` always holds what retrieval returned.
  - `LLMError` and `LLMNotConfigured` raised by `llm` propagate.

### API (`advisor.api`, extending `specs/planner-api.md`)
- `create_app(catalog_path, answerer: Callable[[str], Answer] | None = None)`. The existing behavior and the existing tests are unchanged.
- **The default answerer** is used when `answerer is None`. It's built on the first `/ask` call and cached only after it builds successfully. The build steps are:
  1. Resolve the db path (`ADVISOR_KB_DB` or the default). If the directory doesn't exist, raise `StoreError`, and **don't create it**.
  2. If `ANTHROPIC_API_KEY` is missing or empty, raise `LLMNotConfigured`.
  3. Create `ChunkStore(path)` with the default embedder. If `count() == 0`, raise `StoreError`.
  4. Build `HybridRetriever(store)` and `AnthropicLLM()`. The answerer is then `lambda q: answer_question(q, retriever, llm)`.
- **`POST /ask`:**
  - The JSON object body must have exactly one key, `question`. Its value must be a str that is non-empty after strip and at most 1000 characters after strip.
  - Anything else gives **422** `{"error":"invalid_input","message":<non-empty str>}`: a non-object, a missing key, an unknown key, a non-str value, a value that's empty after strip, a value that's too long, invalid JSON or no body.
  - The answerer is called with the stripped question.
  - **200:**
    ```json
    {"answer": str, "refused": bool,
     "citations": [{"id": str, "title": str, "source": str}],
     "retrieved": [{"id": str, "title": str, "source": str, "type": str}]}
    ```
    `citations` follow `Answer.citations` order, and `retrieved` follows `Answer.retrieved` order.
  - **Errors** from building or calling the answerer:
    - `LLMNotConfigured` → **503** `{"error":"llm_not_configured", ...}`
    - any other `KnowledgeError` except `LLMError` (such as `StoreError`) → **503** `{"error":"knowledge_base_unavailable", ...}`
    - `LLMError` → **502** `{"error":"llm_error", ...}`
    - any exception that is not a `KnowledgeError` → **503** `{"error":"internal_error", ...}`. The message is generic, `"Unexpected error while answering."`, and doesn't reveal exception details.
  - The error body is always exactly `{"error", "message"}` with a non-empty message. No input causes a 500. This includes pathological JSON such as deeply nested arrays (`"[" * 200000`), which must give 422 `invalid_input`. The same rule applies to the existing `POST /plan`.
- CORS (already GET/POST for localhost:5173) covers `/ask`.

### Evaluation (`advisor.knowledge.evaluate`)
- **Answer-key file:** UTF-8 JSON Lines. Lines are split on `\n` only, so a raw U+2028 inside a JSON string doesn't split a line. Blank lines are ignored. Each line is an object with exactly these keys:
  - `id`: a non-empty str, unique in the file
  - `question`: a non-empty str
  - `category`: `"fact"`, `"prose"` or `"refuse"`
  - `relevant`: a list of str chunk ids. It must be non-empty for fact and prose items, and empty for refuse items.
  - `must_mention`: a list of non-empty str. It must be empty for refuse items.
- `load_gold(path) -> list[GoldItem]`:
  - `GoldItem` is a frozen dataclass with the same 5 fields, where `relevant` and `must_mention` are tuples.
  - It raises `EvalError` with `line <N>` on any violation: invalid JSON, a missing or extra key, a wrong type, a bad category, a duplicate id, or breaking a relevant/must_mention emptiness rule.
  - A missing file, or a file with no items, raises `EvalError`.
- `evaluate(gold: Sequence[GoldItem], retriever, llm=None, judge=None, k: int = 6) -> EvalReport`:
  - `k` must be an int ≥ 1 (bool rejected), else `ValueError`.
  - **Per item:**
    - If `llm` is `None`, `ret = retriever.retrieve(q)`.
    - Otherwise `ans = answer_question(q, retriever, llm)` and `ret = ans.retrieved`.
    - Let `ids` be the first `k` chunk ids of `ret`.
  - **Retrieval metrics** (fact and prose items only; n = their count):
    - `hit_at_1`: the first id is in `relevant`.
    - `hit_at_k`: any of `ids` is in `relevant`.
    - `recall_at_k` = |relevant ∩ ids| / |relevant|
    - `mrr` = 1/(1-based position of the first relevant id in `ids`), or 0.
    - The report holds the means over the n items, rounded to 4 decimals. If n == 0, each value is `None`.
  - **Generation metrics** are only computed when `llm` is given. Otherwise `generation` is `None`.
    - `refusal_accuracy`: the fraction of refuse items with `ans.refused`. `None` if there are no refuse items.
    - `false_refusal_rate`: the fraction of fact and prose items with `ans.refused`. `None` if there are none.
    - `n_answered`: the number of fact and prose items not refused.
    - `must_mention_coverage`: averaged over answered items with non-empty `must_mention`. Each item scores the fraction of its phrases found in `ans.answer`, case-insensitively, as substrings.
    - **Judge metrics** are computed only if `judge` is given, and only for answered **fact and prose** items (the same items counted by `n_answered`; refuse items are never judged, even if answered), with two calls per item in this order:
      1. **Faithfulness:**
         - Call `judge(FAITHFULNESS_PROMPT, msg)`, where `msg` contains the question, the full user-message source block given to the answerer (same numbering), and the answer.
         - The reply must contain a JSON object `{"supported": int, "total": int}` with 0 ≤ supported ≤ total.
         - Parse it as `json.loads` of the substring from the first `{` to the last `}`.
         - The score is `supported/total`, or 1.0 if total == 0.
      2. **Answer relevance:**
         - Call `judge(RELEVANCE_PROMPT, msg2)`, where `msg2` contains the question and the answer.
         - The reply must contain `{"score": int}` with 1 ≤ score ≤ 5.
         - The value is `(score − 1)/4`.
      - A reply that doesn't parse or breaks the rules (bools are not ints) counts as a judge error for that metric on that item, and is excluded from that metric's mean.
      - `FAITHFULNESS_PROMPT` and `RELEVANCE_PROMPT` are module constants whose wording is up to the developer. They must ask for exactly the JSON above.
    - `faithfulness` and `answer_relevance` are means over valid scores, or `None` if there are none. `judge_errors` is the total count of judge errors.
    - All rates are rounded to 4 decimals.
  - `LLMError` and `LLMNotConfigured` propagate.
- `EvalReport.to_dict()` returns:
  ```
  {"retrieval": {"k", "n", "hit_at_1", "hit_at_k", "recall_at_k", "mrr"},
   "generation": None | {"refusal_accuracy", "false_refusal_rate", "n_answered",
                          "must_mention_coverage", "faithfulness", "answer_relevance", "judge_errors"},
   "items": [{"id", "category", "retrieved": [ids...], "first_relevant_rank": int|None,
              "refused": bool|None, "faithfulness": float|None,
              "answer_relevance": float|None, "must_mention_coverage": float|None}]}
  ```
  Items keep gold order. `refused` is `None` when `llm` is `None`. The result is `json.dumps`-able.
- `TARGETS = {"hit_at_k": 0.90, "mrr": 0.70, "faithfulness": 0.90, "answer_relevance": 0.80, "refusal_accuracy": 0.90, "false_refusal_rate": 0.10}`. `false_refusal_rate` is a maximum; the others are minimums. These are targets to report, not test assertions.
- **CLI:** `python -m advisor.knowledge.evaluate [--gold eval/questions.jsonl] [--db data/knowledge/chroma] [--retrieval-only] [--out PATH]`
  - Relative defaults resolve against the project root.
  - It loads `.env` like the API does and builds `HybridRetriever(ChunkStore(db))` with the default embedder.
  - Unless `--retrieval-only` is given, it uses `AnthropicLLM()` as both `llm` and `judge`.
  - It prints one line per metric in the form `<name>: <value> (target <op> <target>, PASS|MISS)`.
  - It writes `to_dict()` JSON to `--out` if given.
  - It exits 0 when the run completes, whether or not targets are missed, and 1 on `KnowledgeError`, with the message printed to stderr.

### Answer key (tester writes): `eval/questions.jsonl`
- **Scope: questions that RAG should answer.** Course-fact lookups about a specific named course (its prerequisites, what it unlocks, its credits, or the quarters it's offered, e.g. "prereqs for cse332" or "what does CSE 312 unlock?") are deferred to the upcoming tools spec (`get_course` / `get_unlocks`). They must **not** appear in `eval/questions.jsonl`. They're kept, in the same JSONL format, in `eval/tool_questions.jsonl` for that spec. That file isn't validated or used by this spec; its format is now defined by `specs/advisor-tools.md`.
- Allowed fact items: degree requirements, gen-ed, and course-card questions that **don't name the course** (e.g. "Which course covers logic, set theory and induction?"), so that finding the course is a search problem.
- At least 35 items: at least 10 `fact`, at least 15 `prose` and at least 6 `refuse`.
- Written from `data/knowledge/chunks.jsonl` (the manifest) and `data/knowledge/sources/`, not from the implementation.
- Every `relevant` id exists in the manifest. Fact items point to `course_card`, `requirement` or `gen_ed` chunks, and prose items point to `prose` chunks.
- At least 10 fact or prose questions name no course code, using paraphrases like "the first discrete math course" or "intro programming", to exercise semantic search.
- No `fact` or `prose` question asks for the prerequisites, unlocks, credits or offered quarters of a course it names by code.
- Refuse items cover:
  - personal records (GPA, transcript, holds);
  - adviser actions (add codes, petitions, exceptions);
  - questions outside the corpus (e.g. housing, dining).
- `must_mention` holds short facts copied exactly from the relevant chunks, such as `"MATH 126"`.
- The user will spot-check about 10 items after it's written.

### Test command and file layout
- Test command: `.venv/bin/python -m pytest tests/answering -p no:cacheprovider`. The full suite is `.venv/bin/python -m pytest tests -p no:cacheprovider`. In the sandbox, prefix it with `PYTHONDONTWRITEBYTECODE=1`.
- Tests use fake LLMs and judges (plain functions that record their inputs), fake or `ChunkStore`-with-fake-embedder stores in temp dirs, a fake Anthropic client object, and FastAPI `TestClient` with an injected `answerer`. They use the MINI catalog file from the API tests' own fixtures, or their own copy of it.
- Implementation (developer): the new modules `src/advisor/knowledge/{bm25,fusion,retriever,llm,answer,evaluate}.py`, additions to `src/advisor/knowledge/errors.py` and `__init__.py`, `src/advisor/api.py` and `pyproject.toml`. The developer must not change the knowledge-base behavior.
- Tests (tester): `tests/answering/` and `eval/`.
- All existing suites (`tests/planner`, `tests/uw_cs_data`, `tests/api`, `tests/corpus`) must keep passing.
- **Not covered by the automated suite** (the reviewer runs these manually, using the network and the default embedder):
  - building the real index with the CLI;
  - `evaluate --retrieval-only` on the real db with the answer key.

  The full generation evaluation needs the user's `ANTHROPIC_API_KEY` and is run on request.

## Acceptance Criteria

### Correct behavior
- AC-1: `tokenize`:
  - `"What are the prereqs for CSE311?"` → `["prerequisite","cse","311"]`
  - `"Prerequisites (prereqs): CSE 123"` → `["prerequisite","prerequisite","cse","123"]`
  - `"cse-311"` → `["cse","311"]`
  - `"Café naïve"` → `["café","naïve"]`
  - `"requirements"` → `["requirement"]`
  - `"the of and"` → `[]`
  - `"snake_case"` → `["snake","case"]`
- AC-2: BM25 exact score with docs `[("a","cse 311 logic"),("b","cse 312 probability"),("c","admission apply")]` and the defaults:
  - `search("311", 5)` returns only `"a"`, with score `ln(1+(3−1+0.5)/(1+0.5)) · 1·2.5/(1 + 1.5·(1−0.75+0.75·3/(8/3)))` within 1e-9.
  - `search("cse", 5)` returns `a` and `b` with equal scores, in the order `a`, `b` (tie broken by id).
- AC-3: BM25 ranking:
  - With docs `[("x","cse 311 card cse 311"),("y","cse 312 prerequisite cse 311")]`, `search("cse 311", 2)[0][0] == "x"`.
  - A repeated query term counts once: `search("311 311", 5)` gives the same scores as `search("311", 5)`.
  - `k` caps the results.
- AC-4: `rrf([["a","b","c"],["c","a"]])` returns `[("a",1/61+1/62),("c",1/63+1/61),("b",1/62)]`, scores within 1e-12. `rrf([["a","a","b"]])` counts `a` once (score 1/61). `rrf([["b"],["a"]])` returns `a` before `b` (tie broken by id).
- AC-5: `HybridRetriever`, with a fake store that has 8 chunks and fixed `semantic_search` output:
  - `retrieve` returns at most `top_n` items, in RRF order.
  - Each item has the correct `bm25_rank` and `semantic_rank` (`None` when absent).
  - A chunk found by both searches outranks one found by only one at the same rank.
  - `store.semantic_search` is called with `(question, k_each, degree)`.
  - Ids that `semantic_search` returns but the store doesn't have are skipped.
- AC-6: `HybridRetriever` over a real `ChunkStore` built with a fake embedder in a temp dir works end to end. The store holds chunks with texts `"CSE 311 logic proofs"` (id `c311`), `"CSE 312 probability"` (id `c312`) and `"Admission apply deadline"` (id `adm`). The fake embedder maps text containing "logic" or "311" to `[1,0,0]`, text containing "apply" to `[0,1,0]`, and everything else to `[0,0,1]`.
  - The question `"cse311"` returns `c311` first, with `bm25_rank == 1` and `semantic_rank == 1`.
  - Each returned `Retrieved.chunk` equals the stored chunk.
- AC-7: `answer_question`, using a fake retriever returning 3 chunks and a fake llm that replies `"You need MATH 126 [2] and CSE 122 [1][2]. See also [9]."`:
  - `refused=False`, `answer` equals the stripped reply, `refusal_reason=None`;
  - `citations` are the chunks for [2] then [1], with [9] ignored;
  - `retrieved` has 3 items, and `raw` equals the reply;
  - the fake llm was called once, with `SYSTEM_PROMPT` and the exact user message format from the contract (asserted as an exact string).
- AC-8: `answer_question` refusals:
  - a reply of `"REFUSE: needs your transcript"`, or `"  REFUSE"` with leading spaces, gives `refused=True`, `refusal_reason="llm"`, `answer == REFUSAL_MESSAGE` and `citations == []`;
  - a reply with no `[n]`, or only out-of-range `[0]` / `[4]` with 3 sources, gives `refusal_reason="uncited"`;
  - a retriever returning `[]` gives `refusal_reason="no_sources"`, the llm is never called, and `raw` is `None`.
- AC-9: `AnthropicLLM(model="m-test", max_tokens=50, client=fake)`:
  - Calling it with `("SYS","USER")` calls `fake.messages.create` once with exactly `model="m-test", max_tokens=50, system="SYS", messages=[{"role":"user","content":"USER"}]`.
  - Every keyword argument it sends is a parameter of the installed SDK's `anthropic.resources.messages.Messages.create` (checked by signature, with no network call). The same holds for the calls made by `advisor.agent.Agent`.
  - It returns the concatenated text of the `type=="text"` blocks, skipping other block types.
  - With `model=None` and env `ADVISOR_LLM_MODEL=m-env`, `.model == "m-env"`. With neither set, `.model == DEFAULT_MODEL`, which is a non-empty str.
- AC-10: `POST /ask` with an injected answerer returning an `Answer` with 2 retrieved and 1 citation gives 200, with exactly the 4 keys and the shapes and order from the contract. The answerer received the stripped question (`"  hi  "` → `"hi"`).
- AC-11: `evaluate` with `llm=None`, using a fake retriever with a fixed ranking per question and 3 gold items:
  - fact, with the relevant id at rank 1;
  - prose, with the relevant id at rank 3 of 6;
  - prose, with no relevant id in the top 6.

  It gives `hit_at_1 = 0.3333`, `hit_at_k = 0.6667`, `mrr = round((1 + 1/3 + 0)/3, 4)` and `generation is None`, and the items show `first_relevant_rank` values 1, 3 and `None`. With `recall_at_k` and 2 relevant ids of which 1 is found, the score is 0.5.
- AC-12: `evaluate` with a fake llm and a fake judge, using gold with 2 answerable and 2 refuse items:
  - the fake llm answers one answerable item with a citation and refuses the other, and refuses one refuse item and answers the other;
  - the results are `refusal_accuracy = 0.5`, `false_refusal_rate = 0.5`, `n_answered = 1`;
  - with judge replies `'{"supported": 3, "total": 4}'` and `'Score: {"score": 5}'`, the results are `faithfulness = 0.75` and `answer_relevance = 1.0`;
  - `must_mention` `["MATH 126","cse 122"]` against an answer containing `"math 126"` gives coverage 0.5;
  - `to_dict()` passes `json.dumps`.
- AC-13: Judge handling:
  - `'{"supported": 0, "total": 0}'` → faithfulness 1.0.
  - Each of `"not json"`, `'{"supported": 5, "total": 4}'`, `'{"score": 6}'`, `'{"score": true}'` and `'{"supported": -1, "total": 2}'` counts as a judge error and is excluded from the mean. When every item is a judge error, the metric is `None`.
  - The judge is called twice per answered item (faithfulness then relevance) and never for refused items.
  - The faithfulness message contains the answer text and every source's text.
- AC-14: `load_gold` on a valid 3-line file (plus blank lines) returns 3 `GoldItem`s, with tuples for `relevant` and `must_mention`.
- AC-15: The answer key `eval/questions.jsonl`:
  - loads with `load_gold` and meets all the count and coverage rules in the contract (≥35; ≥10/≥15/≥6; ≥10 without a course code);
  - no `fact` or `prose` item whose question contains a course code (matching `(?i)\b[a-z]{2,6}\s*-?\s*\d{3}\b`) and whose `relevant` contains that course's own `course_card`. Such lookups belong to the tools spec;
  - every `relevant` id exists in `data/knowledge/chunks.jsonl`, with the right chunk `type` for its category;
  - every `must_mention` string appears, case-insensitively, in the text of at least one of that item's relevant chunks.

### Invalid input / error behavior
- AC-16: `BM25Index` with duplicate ids, `k1=0`, `b=-0.1` or `b=1.1` raises `ValueError`. `search` with `k` of 0, `-1`, `1.5` or `True` raises `ValueError`. `rrf` with `k=0` or `k=True` raises `ValueError`.
- AC-17: `HybridRetriever` with `top_n=0` or `k_each=0` raises `ValueError`. `retrieve("")` and `retrieve("   ")` raise `ValueError`. `answer_question` raises `ValueError` for `""`, `"  "`, a non-str (`5`) and 1001 characters after strip. Exactly 1000 is accepted.
- AC-18: `AnthropicLLM()` with no client and `ANTHROPIC_API_KEY` unset, or set to `""`, raises `LLMNotConfigured`. A fake client whose `messages.create` raises `RuntimeError("boom")` makes the call raise `LLMError`, with `"boom"` in the message.
- AC-19: `POST /ask` returns 422 `invalid_input`, with the body exactly `{"error","message"}`, for:
  - `{}`
  - `[]`
  - `{"question": 5}`
  - `{"question": ""}`
  - `{"question": "   "}`
  - `{"question": "x"*1001}`
  - `{"question":"hi","degree":"cs"}`
  - invalid JSON
  - no body

  `{"question": "x"*1000}` is accepted.
- AC-20: `POST /ask` error mapping with injected answerers that raise:
  - `LLMNotConfigured` → 503 `llm_not_configured`;
  - `StoreError` → 503 `knowledge_base_unavailable`;
  - `LLMError` → 502 `llm_error`;
  - `RuntimeError("secret detail")` → 503 `internal_error`, and the message doesn't contain `"secret detail"`.

  None of these returns 500.
- AC-21: Default answerer with `answerer=None`:
  - `ADVISOR_KB_DB` set to a path that doesn't exist → 503 `knowledge_base_unavailable`, and the path is still absent afterwards.
  - `ADVISOR_KB_DB` set to an existing empty temp dir with `ANTHROPIC_API_KEY` unset → 503 `llm_not_configured`.
  - After a failed build, a later request tries to build again: fixing the env between requests changes the error from `knowledge_base_unavailable` to `llm_not_configured`.
- AC-22: `load_gold` raises `EvalError`, with `line N` naming the bad line, for:
  - invalid JSON on line 2
  - a missing `category`
  - an extra key
  - category `"other"`
  - a duplicate id
  - a fact item with `relevant: []`
  - a refuse item with non-empty `relevant`
  - a refuse item with non-empty `must_mention`
  - `relevant: "cse-311-card"` (not a list)

  It also raises `EvalError` (no line number needed) for a missing file or an empty file.

### Edge cases
- AC-23: A BM25 index with zero docs returns `[]`. A query made only of stopwords returns `[]`. All-empty doc texts (`avgdl == 0`) return `[]`. `rrf([])` and `rrf([[],[]])` return `[]`.
- AC-24: A store with fewer chunks than `top_n` returns all of them. With BM25 finding nothing (no shared tokens), results still come from the semantic list, with `bm25_rank=None`.
- AC-25: Existing endpoints are unchanged: `create_app(MINI)` with no `answerer` still serves `/health`, `/courses` and `/plan` as before, even when `ANTHROPIC_API_KEY` is unset and no knowledge base exists. The full `tests/api` suite passes.
- AC-26: `evaluate` with `k=1` uses only the first retrieved id for every metric. Gold with only refuse items and `llm=None` gives retrieval `n=0` with `None` metrics, and doesn't crash.

## Out of scope
- **Known limitation, deferred to the tools spec:** questions about a specific named course's facts (prerequisites, unlocks, credits, quarters offered). Hybrid search often ranks other cards that merely mention the course above the course's own card (a measured miss on 4 of 4 such questions). The tools spec adds `get_course` / `get_unlocks`, with RAG as one tool among several. `/ask` should not be connected to the chat UI before that spec lands.
- The chat page in the React site (a later spec).
- Tool calling (such as calling the planner from the LLM), query routing and cross-encoder re-ranking.
- Streaming responses, conversation memory and multi-turn chat.
- Degrees other than CS (`degree` is fixed to `"cs"` in v1).
- Authentication, rate limiting and cost tracking.
- Running the full LLM-judged evaluation in the automated test suite.
