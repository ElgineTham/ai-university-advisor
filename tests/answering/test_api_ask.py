"""POST /ask (spec: specs/advisor-agent.md, AC-8, AC-9, AC-16, AC-19; the 422 rules and CORS
from specs/rag-backend.md AC-19 and AC-25 are unchanged).

specs/advisor-agent.md replaces the /ask 200 body, the error mapping and the default answerer
rules (old rag-backend AC-10, AC-20, AC-21). The answerer is now a callable (str) -> AgentAnswer.
"""
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from advisor.agent import AgentAnswer, Source, ToolCall
from advisor.api import create_app
from advisor.knowledge.answer import REFUSAL_MESSAGE
from advisor.knowledge.errors import KnowledgeError, LLMError, LLMNotConfigured, StoreError

from answering_helpers import ROOT, write_catalog


class Recorder:
    """Answerer that records the questions it receives."""

    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    def __call__(self, q):
        self.calls.append(q)
        if self.exc is not None:
            raise self.exc
        return self.result


def mks(n, kind, id, title, source, text="text"):
    return Source(n=n, kind=kind, id=id, title=title, source=source, text=text)


def make_answer(question="hi"):
    s1 = mks(1, "chunk", "cse-311-card", "CSE 311 Foundations", "https://example.edu/cse",
             "[1] CSE 311 Foundations (https://example.edu/cse)\nCSE 311 text")
    s2 = mks(2, "chunk", "adm-001", "Admissions", "https://example.edu/adm")
    s3 = mks(3, "tool", "get_course:CSE 332", "Course catalog: CSE 332", "https://example.edu/332")
    s4 = mks(4, "chunk", "cse-311-card", "CSE 311 Foundations", "https://example.edu/cse")
    s5 = mks(5, "tool", "make_plan:AU2026-SP2030", "Degree planner: AU2026 to SP2030", None)
    calls = [ToolCall(name="search_knowledge", input={"query": "cse 311"}, ok=True,
                      content={"results": []}),
             ToolCall(name="get_course", input={"course_id": "cse332"}, ok=True,
                      content={"id": "CSE 332"}),
             ToolCall(name="get_course", input={"course_id": "CSE 999"}, ok=False,
                      content={"error": "unknown_course", "message": "no"})]
    return AgentAnswer(question=question, answer="You need CSE 311 [1] then CSE 332 [3].",
                       status="answered", refusal_reason=None, citations=[s1, s3],
                       sources=[s1, s2, s3, s4, s5], tool_calls=calls, raw="raw text")


@pytest.fixture
def catalog(tmp_path):
    return write_catalog(tmp_path)


def client_with(catalog, answerer):
    return TestClient(create_app(catalog, answerer=answerer))


def assert_err(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == code
    assert isinstance(body["message"], str) and body["message"].strip()
    return body


BODY_KEYS = {"answer", "status", "refused", "refusal_reason", "citations", "retrieved",
             "tool_calls"}


# ------------------------------------------------------------------ AC-8 (advisor-agent)

def test_ac8_ask_200_has_exactly_the_contract_keys_and_values(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == BODY_KEYS
    assert body["answer"] == "You need CSE 311 [1] then CSE 332 [3]."
    assert body["status"] == "answered"
    assert body["refused"] is False
    assert body["refusal_reason"] is None
    assert body["citations"] == [
        {"n": 1, "kind": "chunk", "id": "cse-311-card", "title": "CSE 311 Foundations",
         "source": "https://example.edu/cse"},
        {"n": 3, "kind": "tool", "id": "get_course:CSE 332", "title": "Course catalog: CSE 332",
         "source": "https://example.edu/332"},
    ]
    for c in body["citations"]:
        assert set(c) == {"n", "kind", "id", "title", "source"}


def test_ac8_retrieved_is_chunk_sources_only_deduped_by_id_in_first_seen_order(catalog):
    body = client_with(catalog, Recorder(make_answer())).post(
        "/ask", json={"question": "hi"}).json()
    assert body["retrieved"] == [
        {"id": "cse-311-card", "title": "CSE 311 Foundations", "source": "https://example.edu/cse"},
        {"id": "adm-001", "title": "Admissions", "source": "https://example.edu/adm"},
    ]
    for c in body["retrieved"]:
        assert set(c) == {"id", "title", "source"}


def test_ac8_tool_calls_carry_name_input_ok_only(catalog):
    body = client_with(catalog, Recorder(make_answer())).post(
        "/ask", json={"question": "hi"}).json()
    assert body["tool_calls"] == [
        {"name": "search_knowledge", "input": {"query": "cse 311"}, "ok": True},
        {"name": "get_course", "input": {"course_id": "cse332"}, "ok": True},
        {"name": "get_course", "input": {"course_id": "CSE 999"}, "ok": False},
    ]
    for c in body["tool_calls"]:
        assert set(c) == {"name", "input", "ok"}


def test_ac8_question_is_stripped_before_the_answerer(catalog):
    rec = Recorder(make_answer())
    client_with(catalog, rec).post("/ask", json={"question": "  hi  "})
    assert rec.calls == ["hi"]


def test_ac8_refused_answer_is_a_200_with_refused_true_and_reason(catalog):
    for reason in ("llm", "uncited", "step_limit"):
        ans = AgentAnswer(question="q", answer=REFUSAL_MESSAGE, status="refused",
                          refusal_reason=reason, citations=[],
                          sources=[mks(1, "chunk", "a", "A", "https://x/a")],
                          tool_calls=[ToolCall(name="get_course", input={"course_id": "x"},
                                               ok=False, content={"error": "e", "message": "m"})],
                          raw=None if reason == "step_limit" else "REFUSE")
        r = client_with(catalog, Recorder(ans)).post("/ask", json={"question": "my gpa?"})
        assert r.status_code == 200
        body = r.json()
        assert set(body) == BODY_KEYS
        assert body["status"] == "refused"
        assert body["refused"] is True
        assert body["refusal_reason"] == reason
        assert body["answer"] == REFUSAL_MESSAGE
        assert body["citations"] == []
        assert body["retrieved"] == [{"id": "a", "title": "A", "source": "https://x/a"}]
        assert len(body["tool_calls"]) == 1


def test_ac8_clarify_answer_is_not_refused(catalog):
    ans = AgentAnswer(question="q", answer="Which quarter do you start?", status="clarify",
                      refusal_reason=None, citations=[], sources=[], tool_calls=[], raw="ASK: x")
    body = client_with(catalog, Recorder(ans)).post("/ask", json={"question": "plan"}).json()
    assert body["status"] == "clarify"
    assert body["refused"] is False
    assert body["refusal_reason"] is None
    assert body["answer"] == "Which quarter do you start?"
    assert body["citations"] == [] and body["retrieved"] == [] and body["tool_calls"] == []


def test_ac8_no_raw_sources_or_text_leak(catalog):
    body = client_with(catalog, Recorder(make_answer())).post(
        "/ask", json={"question": "hi"}).json()
    assert "raw" not in body and "sources" not in body
    assert all("text" not in c and "type" not in c for c in body["retrieved"] + body["citations"])


def test_ac8_answerer_called_once_per_request(catalog):
    rec = Recorder(make_answer())
    c = client_with(catalog, rec)
    c.post("/ask", json={"question": "one"})
    c.post("/ask", json={"question": "two"})
    assert rec.calls == ["one", "two"]


def test_ac8_cors_covers_ask(catalog):
    c = client_with(catalog, Recorder(make_answer()))
    r = c.options("/ask", headers={"Origin": "http://localhost:5173",
                                   "Access-Control-Request-Method": "POST",
                                   "Access-Control-Request-Headers": "content-type"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    r2 = c.post("/ask", json={"question": "hi"}, headers={"Origin": "http://localhost:5173"})
    assert r2.headers.get("access-control-allow-origin") == "http://localhost:5173"


# ------------------------------------------------------------------ AC-19

INVALID_BODIES = [
    ("empty_object", {}),
    ("list", []),
    ("int_value", {"question": 5}),
    ("empty_string", {"question": ""}),
    ("blank_string", {"question": "   "}),
    ("too_long", {"question": "x" * 1001}),
    ("extra_key", {"question": "hi", "degree": "cs"}),
    ("null_value", {"question": None}),
    ("bool_value", {"question": True}),
    ("list_value", {"question": ["hi"]}),
    ("object_value", {"question": {"a": 1}}),
    ("wrong_key", {"q": "hi"}),
    ("too_long_with_padding", {"question": "  " + "x" * 1001 + "  "}),
    ("only_extra_key", {"degree": "cs"}),
]


@pytest.mark.parametrize("name,body", INVALID_BODIES, ids=[n for n, _ in INVALID_BODIES])
def test_ac19_invalid_json_bodies_give_422(catalog, name, body):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json=body)
    assert_err(r, 422, "invalid_input")
    assert rec.calls == []


@pytest.mark.parametrize("raw", ['"just a string"', "5", "null", "true", "[1, 2]", "[]"])
def test_ac19_non_object_json_give_422(catalog, raw):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", content=raw,
                                       headers={"Content-Type": "application/json"})
    assert_err(r, 422, "invalid_input")
    assert rec.calls == []


@pytest.mark.parametrize("raw", ["{not json", "", "{", '{"question": "hi"', "question=hi"])
def test_ac19_invalid_json_text_gives_422(catalog, raw):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", content=raw,
                                       headers={"Content-Type": "application/json"})
    assert_err(r, 422, "invalid_input")
    assert rec.calls == []


def test_ac19_no_body_at_all_gives_422(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask")
    assert_err(r, 422, "invalid_input")
    assert rec.calls == []


def test_ac19_exactly_1000_chars_is_accepted(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json={"question": "x" * 1000})
    assert r.status_code == 200
    assert rec.calls == ["x" * 1000]


def test_ac19_length_limit_counts_after_strip(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json={"question": "  " + "x" * 1000 + "\n"})
    assert r.status_code == 200
    assert rec.calls == ["x" * 1000]


def test_ac19_one_char_question_is_accepted(catalog):
    rec = Recorder(make_answer())
    assert client_with(catalog, rec).post("/ask", json={"question": "x"}).status_code == 200


def test_ac19_unicode_question_passes_through(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json={"question": "Café ¿qué? 😀"})
    assert r.status_code == 200
    assert rec.calls == ["Café ¿qué? 😀"]


def test_ac19_get_ask_is_not_a_200(catalog):
    assert client_with(catalog, Recorder(make_answer())).get("/ask").status_code in (404, 405)


# ------------------------------------------------------------------ error mapping (AC-16, AC-19)

@pytest.mark.parametrize("exc,status,code", [
    (LLMNotConfigured("no key set"), 503, "llm_not_configured"),
    (StoreError("db missing"), 503, "knowledge_base_unavailable"),
    (LLMError("upstream failed"), 502, "llm_error"),
    (KnowledgeError("generic knowledge problem"), 503, "knowledge_base_unavailable"),
])
def test_ac16_ac19_error_mapping(catalog, exc, status, code):
    rec = Recorder(exc=exc)
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    assert r.status_code != 500
    assert_err(r, status, code)
    assert rec.calls == ["hi"]


def test_ac19_unexpected_exception_is_internal_error_without_leak(catalog):
    rec = Recorder(exc=ValueError("secret"))
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    body = assert_err(r, 503, "internal_error")
    assert body["message"] == "Unexpected error while answering."
    assert "secret" not in r.text


def test_ac19_errors_do_not_poison_later_requests(catalog):
    state = {"n": 0}

    def flaky(q):
        state["n"] += 1
        if state["n"] == 1:
            raise LLMError("first fails")
        return make_answer()

    c = client_with(catalog, flaky)
    assert c.post("/ask", json={"question": "a"}).status_code == 502
    assert c.post("/ask", json={"question": "a"}).status_code == 200


# ------------------------------------------------------------------ default answerer (AC-9, AC-19)
# Default-answerer tests with a faked Anthropic client live in tests/agent/test_agent_api.py.
# Here: the points that replaced the old rag-backend AC-21 tests.

def test_ac19_default_answerer_without_key_is_llm_not_configured(catalog, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert_err(r, 503, "llm_not_configured")


def test_ac19_empty_key_counts_as_missing(catalog, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert_err(r, 503, "llm_not_configured")


def test_ac9_missing_kb_no_longer_gives_knowledge_base_unavailable(catalog, tmp_path, monkeypatch):
    """Old AC-21 (missing db dir -> 503 knowledge_base_unavailable, checked before the key) is
    replaced: the default answerer no longer checks the knowledge base, so with no key the answer
    is llm_not_configured, and the db dir is never created."""
    missing = tmp_path / "no" / "such" / "db"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert_err(r, 503, "llm_not_configured")
    assert not missing.exists()
    assert not missing.parent.exists()


def test_ac19_invalid_input_wins_over_unconfigured_backend(catalog, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = TestClient(create_app(catalog)).post("/ask", json={"question": ""})
    assert_err(r, 422, "invalid_input")


# ------------------------------------------------------------------ AC-25

def test_ac25_existing_endpoints_unchanged_without_kb_or_key(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "absent"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(create_app(catalog))
    r = c.get("/health")
    assert r.status_code == 200
    # specs/major-choice.md: /health also lists the major ids.
    assert r.json() == {"status": "ok", "degree_name": "Mini CS", "course_count": 8,
                        "majors": ["cs"]}
    r = c.get("/courses")
    assert r.status_code == 200
    assert [x["id"] for x in r.json()["courses"]] == [
        "CSE 142", "CSE 143", "CSE 311", "CSE 332", "CSE 344", "CSE 421", "MATH 124", "MATH 125"]
    r = c.get("/courses/CSE%20143")
    assert r.status_code == 200
    assert r.json()["id"] == "CSE 143"
    r = c.post("/plan", json={"start": "AU2026", "graduate_by": "AU2028"})
    assert r.status_code == 200
    assert "error" not in r.json()
    assert not (tmp_path / "absent").exists()


def test_ac25_create_app_with_and_without_answerer_serve_the_same_health(catalog):
    a = TestClient(create_app(catalog)).get("/health").json()
    b = TestClient(create_app(catalog, answerer=Recorder(make_answer()))).get("/health").json()
    assert a == b


def test_ac25_unknown_course_still_404(catalog):
    r = TestClient(create_app(catalog)).get("/courses/CSE%20999")
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_course"


# ------------------------------------------------------------------ .env loading on import

def _run_py(code, env_extra=None):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), env.get("PYTHONPATH", "")])
    env.pop("ANTHROPIC_API_KEY", None)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=env, cwd=str(ROOT), timeout=120)


def test_env_import_calls_load_dotenv_with_project_env_and_override_false():
    code = (
        "import json, pathlib, dotenv\n"
        "calls = []\n"
        "def fake(*a, **kw):\n"
        "    calls.append([[str(x) for x in a], {k: (str(v) if k != 'override' else v) for k, v in kw.items()}])\n"
        "    return False\n"
        "dotenv.load_dotenv = fake\n"
        "import advisor.api as api\n"
        "print(json.dumps({'calls': calls, 'file': str(pathlib.Path(api.__file__).resolve())}))\n"
    )
    p = _run_py(code)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert len(out["calls"]) >= 1
    args, kw = out["calls"][0]
    path = args[0] if args else kw.get("dotenv_path")
    from pathlib import Path
    expected = Path(out["file"]).parents[2] / ".env"
    assert Path(path) == expected
    assert expected.parent == ROOT
    assert kw.get("override") is False


def test_env_real_environment_variable_wins_over_dotenv_file():
    code = ("import os\n"
            "import advisor.api\n"
            "print(os.environ.get('ANTHROPIC_API_KEY'))\n")
    p = _run_py(code, {"ANTHROPIC_API_KEY": "sentinel-from-real-env"})
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip().splitlines()[-1] == "sentinel-from-real-env"


def test_env_importing_api_works_without_any_key():
    p = _run_py("import advisor.api\nprint('ok')\n")
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip().splitlines()[-1] == "ok"
