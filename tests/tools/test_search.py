"""search_knowledge: AC-10, 11, 21, 22, 23, 26 (query), 30."""
import copy
import json

import pytest

from advisor.knowledge import KnowledgeError, StoreError
from advisor.tools import Toolbox
from tools_helpers import (FakeRetriever, call, expect_err, fill_store, make_store,
                           mk, mk_retrieved, patch_chunkstore, two_retrieved)


def test_ac10_results_in_order_with_fields():
    items = two_retrieved()
    fake = FakeRetriever(items)
    t = Toolbox(retriever=fake)
    res = call(t, "search_knowledge", {"query": "  admission policy  "})
    assert res.ok is True
    assert fake.calls == ["admission policy"]
    assert set(res.content) == {"results"}
    assert res.content["results"] == [
        {"id": "a1", "title": "Admissions", "source": "https://example.edu/adm",
         "text": "Admission is competitive.\nSecond line."},
        {"id": "r2", "title": "Requirements", "source": "https://example.edu/req",
         "text": "CSE 311 is required."},
    ]
    for r in res.content["results"]:
        assert set(r) == {"id", "title", "source", "text"}


def test_ac10_order_follows_retriever_not_score():
    items = list(reversed(two_retrieved()))
    t = Toolbox(retriever=FakeRetriever(items))
    ids = [r["id"] for r in call(t, "search_knowledge", {"query": "q"}).content["results"]]
    assert ids == ["r2", "a1"]


def test_ac30_empty_results():
    t = Toolbox(retriever=FakeRetriever([]))
    res = call(t, "search_knowledge", {"query": "anything"})
    assert res.ok is True
    assert res.content == {"results": []}


@pytest.mark.parametrize("q", ["", "   ", "\n\t ", "a" * 1001, "  " + "a" * 1001 + "  "])
def test_ac21_bad_query_length(q):
    fake = FakeRetriever(two_retrieved())
    t = Toolbox(retriever=fake)
    expect_err(call(t, "search_knowledge", {"query": q}), "invalid_input")
    assert fake.calls == []


@pytest.mark.parametrize("q", ["a", "a" * 1000, "  " + "a" * 1000 + "\n", " x "])
def test_ac26_query_length_boundaries_accepted(q):
    fake = FakeRetriever(two_retrieved())
    t = Toolbox(retriever=fake)
    res = call(t, "search_knowledge", {"query": q})
    assert res.ok is True
    assert fake.calls == [q.strip()]


@pytest.mark.parametrize("inp", [{"query": 5}, {"query": None}, {"query": ["a"]}, {},
                                 {"query": "a", "k": 3}, {"q": "a"}])
def test_ac17_search_bad_shapes(inp):
    fake = FakeRetriever(two_retrieved())
    t = Toolbox(retriever=fake)
    before = copy.deepcopy(inp)
    expect_err(call(t, "search_knowledge", inp), "invalid_input")
    assert inp == before
    assert fake.calls == []


def test_ac23_store_error_is_unavailable():
    t = Toolbox(retriever=FakeRetriever(exc=StoreError("db gone")))
    expect_err(call(t, "search_knowledge", {"query": "q"}), "knowledge_base_unavailable")


def test_ac23_any_knowledge_error_is_unavailable():
    t = Toolbox(retriever=FakeRetriever(exc=KnowledgeError("kb broken")))
    expect_err(call(t, "search_knowledge", {"query": "q"}), "knowledge_base_unavailable")


def test_ac23_other_exception_is_internal_error_without_detail():
    t = Toolbox(retriever=FakeRetriever(exc=RuntimeError("secret detail")))
    res = call(t, "search_knowledge", {"query": "q"})
    expect_err(res, "internal_error")
    assert res.content == {"error": "internal_error", "message": "Unexpected error in tool."}
    assert "secret" not in json.dumps(res.content)


@pytest.mark.parametrize("exc", [ValueError("secret detail"), KeyError("secret"),
                                 ZeroDivisionError("secret detail")])
def test_ac23_other_exception_types(exc):
    t = Toolbox(retriever=FakeRetriever(exc=exc))
    res = call(t, "search_knowledge", {"query": "q"})
    assert res.content == {"error": "internal_error", "message": "Unexpected error in tool."}


def test_search_run_never_raises_after_error_and_recovers():
    fake = FakeRetriever(exc=RuntimeError("boom"))
    t = Toolbox(retriever=fake)
    expect_err(call(t, "search_knowledge", {"query": "q"}), "internal_error")
    fake.exc = None
    fake.items = two_retrieved()
    assert call(t, "search_knowledge", {"query": "q"}).ok is True


# ------------------------------------------------------------------ default retriever

def test_ac11_default_retriever_with_fake_embedder(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    store = make_store(kb)
    assert store.count() == 2
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    created = patch_chunkstore(monkeypatch)
    t = Toolbox()
    res = call(t, "search_knowledge", {"query": "CSE 311 logic proofs"})
    assert res.ok is True, res.content
    assert created, "the fake-embedder ChunkStore wrapper was never used"
    assert len(created) == 1
    assert [str(p) for p in created] == [str(kb)]
    results = res.content["results"]
    assert results and results[0]["id"] == "c311"
    assert results[0] == {"id": "c311", "title": "CSE 311 card",
                          "source": "https://example.edu/page",
                          "text": "CSE 311 logic proofs"}
    for r in results:
        assert set(r) == {"id", "title", "source", "text"}
    # second call must not rebuild
    res2 = call(t, "search_knowledge", {"query": "admission apply"})
    assert res2.ok is True
    assert len(created) == 1
    assert {r["id"] for r in res2.content["results"]} <= {"c311", "adm"}


def test_ac11_needs_no_api_key(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    make_store(kb)
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    patch_chunkstore(monkeypatch)
    assert call(Toolbox(), "search_knowledge", {"query": "logic"}).ok is True


def test_ac22_missing_path_unavailable_and_not_created(tmp_path, monkeypatch):
    missing = tmp_path / "missing_kb"
    monkeypatch.setenv("ADVISOR_KB_DB", str(missing))
    patch_chunkstore(monkeypatch)
    t = Toolbox()
    expect_err(call(t, "search_knowledge", {"query": "q"}), "knowledge_base_unavailable")
    assert not missing.exists()
    expect_err(call(t, "search_knowledge", {"query": "q"}), "knowledge_base_unavailable")
    assert not missing.exists()
    assert list(tmp_path.iterdir()) == []


def test_ac22_path_is_a_file_unavailable(tmp_path, monkeypatch):
    f = tmp_path / "afile"
    f.write_text("x", encoding="utf-8")
    monkeypatch.setenv("ADVISOR_KB_DB", str(f))
    patch_chunkstore(monkeypatch)
    expect_err(call(Toolbox(), "search_knowledge", {"query": "q"}), "knowledge_base_unavailable")
    assert f.read_text(encoding="utf-8") == "x"


def test_ac22_empty_store_unavailable_then_filled_succeeds(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    store = make_store(kb, fill=False)
    assert store.count() == 0
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    created = patch_chunkstore(monkeypatch)
    t = Toolbox()
    expect_err(call(t, "search_knowledge", {"query": "logic"}), "knowledge_base_unavailable")
    n_failed = len(created)
    assert n_failed >= 1, "the fake-embedder wrapper was never used"
    fill_store(store)
    res = call(t, "search_knowledge", {"query": "logic proofs"})
    assert res.ok is True, res.content
    assert len(created) > n_failed, "failed build must not be cached"
    assert res.content["results"][0]["id"] == "c311"


def test_ac22_missing_then_created_succeeds(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    patch_chunkstore(monkeypatch)
    t = Toolbox()
    expect_err(call(t, "search_knowledge", {"query": "logic"}), "knowledge_base_unavailable")
    make_store(kb)
    res = call(t, "search_knowledge", {"query": "logic proofs"})
    assert res.ok is True, res.content


def test_default_retriever_not_built_for_invalid_query(tmp_path, monkeypatch):
    kb = tmp_path / "kb"
    make_store(kb)
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    created = patch_chunkstore(monkeypatch)
    t = Toolbox()
    expect_err(call(t, "search_knowledge", {"query": "  "}), "invalid_input")
    assert created == []


def test_injected_retriever_ignores_kb_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ADVISOR_KB_DB", str(tmp_path / "nowhere"))
    t = Toolbox(retriever=FakeRetriever(two_retrieved()))
    assert call(t, "search_knowledge", {"query": "q"}).ok is True


def _many(n):
    return [mk(f"m{i}", text=f"logic topic number {i}", title=f"Logic {i}") for i in range(n)]


@pytest.mark.parametrize("n,expected", [(10, 6), (6, 6), (4, 4)])
def test_ac11_default_retriever_uses_hybrid_defaults_top_n(tmp_path, monkeypatch, n, expected):
    kb = tmp_path / "kb"
    s = make_store(kb, fill=False)
    s.add(_many(n))
    assert s.count() == n
    monkeypatch.setenv("ADVISOR_KB_DB", str(kb))
    patch_chunkstore(monkeypatch)
    res = call(Toolbox(), "search_knowledge", {"query": "logic topic"})
    assert res.ok is True, res.content
    assert len(res.content["results"]) == expected
    assert len({r["id"] for r in res.content["results"]}) == expected


def test_default_kb_path_is_repo_data_knowledge_chroma(tmp_path, monkeypatch):
    from tools_helpers import ROOT
    monkeypatch.delenv("ADVISOR_KB_DB", raising=False)
    other = tmp_path / "elsewhere"
    s = make_store(other, fill=False)
    s.add(_many(3))
    s.close() if hasattr(s, "close") else None
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    created = patch_chunkstore(monkeypatch, redirect=other)
    res = call(Toolbox(), "search_knowledge", {"query": "logic topic"})
    assert res.ok is True, res.content
    assert len(created) == 1
    assert str(created[0]) == str(ROOT / "data" / "knowledge" / "chroma")
