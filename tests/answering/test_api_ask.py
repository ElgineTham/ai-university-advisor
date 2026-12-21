"""POST /ask (spec: specs/rag-backend.md, AC-10, AC-19, AC-20, AC-21, AC-25)."""
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from advisor.api import create_app
from advisor.knowledge.answer import REFUSAL_MESSAGE, Answer
from advisor.knowledge.errors import KnowledgeError, LLMError, LLMNotConfigured, StoreError

from answering_helpers import ROOT, mk, mk_retrieved, write_catalog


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


def make_answer(question="hi"):
    c1 = mk("cse-311-card", text="CSE 311 text", title="CSE 311 Foundations",
            source="https://example.edu/cse", type="course_card", course_id="CSE 311")
    c2 = mk("adm-001", text="Admissions text", title="Admissions",
            source="https://example.edu/adm", type="prose")
    r1 = mk_retrieved(c1, 0.03, 1, 2)
    r2 = mk_retrieved(c2, 0.02, 2, None)
    return Answer(question=question, answer="You need CSE 311 [1].", refused=False,
                  refusal_reason=None, citations=[r1], retrieved=[r1, r2], raw="You need CSE 311 [1].")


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


# ------------------------------------------------------------------ AC-10

def test_ac10_ask_200_shape_and_order(catalog):
    rec = Recorder(make_answer())
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"answer", "refused", "citations", "retrieved"}
    assert body["answer"] == "You need CSE 311 [1]."
    assert body["refused"] is False
    assert body["citations"] == [{"id": "cse-311-card", "title": "CSE 311 Foundations",
                                  "source": "https://example.edu/cse"}]
    assert body["retrieved"] == [
        {"id": "cse-311-card", "title": "CSE 311 Foundations",
         "source": "https://example.edu/cse", "type": "course_card"},
        {"id": "adm-001", "title": "Admissions", "source": "https://example.edu/adm",
         "type": "prose"},
    ]
    for c in body["citations"]:
        assert set(c) == {"id", "title", "source"}
    for c in body["retrieved"]:
        assert set(c) == {"id", "title", "source", "type"}


def test_ac10_question_is_stripped_before_the_answerer(catalog):
    rec = Recorder(make_answer())
    client_with(catalog, rec).post("/ask", json={"question": "  hi  "})
    assert rec.calls == ["hi"]


def test_ac10_citations_and_retrieved_follow_answer_order(catalog):
    base = make_answer()
    r1, r2 = base.retrieved
    ans = Answer(question="q", answer="x [2][1]", refused=False, refusal_reason=None,
                 citations=[r2, r1], retrieved=[r1, r2], raw="x [2][1]")
    body = client_with(catalog, Recorder(ans)).post("/ask", json={"question": "q"}).json()
    assert [c["id"] for c in body["citations"]] == ["adm-001", "cse-311-card"]
    assert [c["id"] for c in body["retrieved"]] == ["cse-311-card", "adm-001"]


def test_ac10_refused_answer_is_a_200_with_refused_true(catalog):
    r1, r2 = make_answer().retrieved
    ans = Answer(question="q", answer=REFUSAL_MESSAGE, refused=True, refusal_reason="llm",
                 citations=[], retrieved=[r1, r2], raw="REFUSE")
    r = client_with(catalog, Recorder(ans)).post("/ask", json={"question": "my gpa?"})
    assert r.status_code == 200
    body = r.json()
    assert body["refused"] is True
    assert body["answer"] == REFUSAL_MESSAGE
    assert body["citations"] == []
    assert len(body["retrieved"]) == 2
    assert set(body) == {"answer", "refused", "citations", "retrieved"}


def test_ac10_no_sources_answer_has_empty_lists(catalog):
    ans = Answer(question="q", answer=REFUSAL_MESSAGE, refused=True, refusal_reason="no_sources",
                 citations=[], retrieved=[], raw=None)
    body = client_with(catalog, Recorder(ans)).post("/ask", json={"question": "q"}).json()
    assert body["citations"] == [] and body["retrieved"] == []
    assert body["refused"] is True


def test_ac10_answerer_called_once_per_request(catalog):
    rec = Recorder(make_answer())
    c = client_with(catalog, rec)
    c.post("/ask", json={"question": "one"})
    c.post("/ask", json={"question": "two"})
    assert rec.calls == ["one", "two"]


def test_ac10_cors_covers_ask(catalog):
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


# ------------------------------------------------------------------ AC-20

@pytest.mark.parametrize("exc,status,code", [
    (LLMNotConfigured("no key set"), 503, "llm_not_configured"),
    (StoreError("db missing"), 503, "knowledge_base_unavailable"),
    (LLMError("upstream failed"), 502, "llm_error"),
    (KnowledgeError("generic knowledge problem"), 503, "knowledge_base_unavailable"),
])
def test_ac20_error_mapping(catalog, exc, status, code):
    rec = Recorder(exc=exc)
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    assert r.status_code != 500
    assert_err(r, status, code)
    assert rec.calls == ["hi"]


def test_ac20_unexpected_exception_is_internal_error_without_leak(catalog):
    rec = Recorder(exc=RuntimeError("secret detail"))
    r = client_with(catalog, rec).post("/ask", json={"question": "hi"})
    assert r.status_code == 503
    body = r.json()
    assert set(body) == {"error", "message"}
    assert body["error"] == "internal_error"
    assert isinstance(body["message"], str)
    assert "secret detail" not in body["message"]
    assert "secret detail" not in r.text


def test_ac20_errors_do_not_poison_later_requests(catalog):
    state = {"n": 0}

    def flaky(q):
        state["n"] += 1
        if state["n"] == 1:
            raise LLMError("first fails")
        return make_answer()

    c = client_with(catalog, flaky)
    assert c.post("/ask", json={"question": "a"}).status_code == 502
    assert c.post("/ask", json={"question": "a"}).status_code == 200


# ------------------------------------------------------------------ AC-21

def test_ac21_missing_db_dir_is_503_and_not_created(catalog, tmp_path, monkeypatch):
    missing = tmp_path / "no" / "such" / "db"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))
    c = TestClient(create_app(catalog))
    r = c.post("/ask", json={"question": "hi"})
    assert_err(r, 503, "knowledge_base_unavailable")
    assert not missing.exists()
    assert not missing.parent.exists()


def test_ac21_existing_empty_dir_without_key_is_llm_not_configured(catalog, tmp_path, monkeypatch):
    db = tmp_path / "emptydb"
    db.mkdir()
    monkeypatch.setenv("ADVISOR_KB_DB", str(db))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(create_app(catalog))
    r = c.post("/ask", json={"question": "hi"})
    assert_err(r, 503, "llm_not_configured")
    assert list(db.iterdir()) == []  # the key check happens before any store is opened


def test_ac21_empty_key_counts_as_missing(catalog, tmp_path, monkeypatch):
    db = tmp_path / "emptydb"
    db.mkdir()
    monkeypatch.setenv("ADVISOR_KB_DB", str(db))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert_err(r, 503, "llm_not_configured")


def test_ac21_failed_build_is_retried_on_next_request(catalog, tmp_path, monkeypatch):
    missing = tmp_path / "later"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))
    c = TestClient(create_app(catalog))
    first = c.post("/ask", json={"question": "hi"})
    assert_err(first, 503, "knowledge_base_unavailable")
    # fix the environment: the directory now exists, key still missing
    missing.mkdir()
    second = c.post("/ask", json={"question": "hi"})
    assert_err(second, 503, "llm_not_configured")
    third = c.post("/ask", json={"question": "hi"})
    assert_err(third, 503, "llm_not_configured")


def test_ac21_db_check_comes_before_key_check(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "absent"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = TestClient(create_app(catalog)).post("/ask", json={"question": "hi"})
    assert_err(r, 503, "knowledge_base_unavailable")


def test_ac21_invalid_input_wins_over_unconfigured_backend(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "absent"))
    r = TestClient(create_app(catalog)).post("/ask", json={"question": ""})
    assert_err(r, 422, "invalid_input")


# ------------------------------------------------------------------ AC-25

def test_ac25_existing_endpoints_unchanged_without_kb_or_key(catalog, tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "absent"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = TestClient(create_app(catalog))
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "degree_name": "Mini CS", "course_count": 8}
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
