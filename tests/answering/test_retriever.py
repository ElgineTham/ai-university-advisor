"""HybridRetriever (spec: specs/rag-backend.md, AC-5, AC-6, AC-17, AC-24)."""
import dataclasses

import pytest

from advisor.knowledge.fusion import rrf
from advisor.knowledge.retriever import HybridRetriever, Retrieved
from advisor.knowledge.store import ChunkStore

from answering_helpers import FakeStore, mk

TEXTS = {
    "c1": "alpha logic",
    "c2": "beta logic",
    "c3": "gamma proofs",
    "c4": "delta",
    "c5": "epsilon",
    "c6": "zeta",
    "c7": "eta",
    "c8": "theta",
}
QUESTION = "logic proofs"
# BM25 for QUESTION over TEXTS: c3 (rarest term) > c1 == c2 (tie -> id) ; others no match.
# => bm ranks: c3=1, c1=2, c2=3
SEM = ["c2", "c4", "c1", "ghost"]  # "ghost" is not a stored chunk


def eight_chunks():
    return [mk(i, text=t) for i, t in TEXTS.items()]


def make_retriever(**kw):
    store = FakeStore(eight_chunks(), SEM)
    return store, HybridRetriever(store, **kw)


# ------------------------------------------------------------------ AC-5

def test_ac5_retrieved_is_frozen_dataclass_with_contract_fields():
    assert dataclasses.is_dataclass(Retrieved)
    assert [f.name for f in dataclasses.fields(Retrieved)] == [
        "chunk", "score", "bm25_rank", "semantic_rank"]
    r = Retrieved(chunk=mk("z"), score=0.1, bm25_rank=None, semantic_rank=2)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.score = 5.0


def test_ac5_order_ranks_and_scores():
    store, ret = make_retriever()
    out = ret.retrieve(QUESTION)
    assert [r.chunk.id for r in out] == ["c2", "c1", "c3", "c4"]
    ranks = {r.chunk.id: (r.bm25_rank, r.semantic_rank) for r in out}
    assert ranks == {"c2": (3, 1), "c1": (2, 3), "c3": (1, None), "c4": (None, 2)}
    expected = dict(rrf([["c3", "c1", "c2"], ["c2", "c4", "c1", "ghost"]]))
    for r in out:
        assert r.score == pytest.approx(expected[r.chunk.id], abs=1e-12)
    scores = [r.score for r in out]
    assert scores == sorted(scores, reverse=True)


def test_ac5_found_by_both_outranks_found_by_one():
    _, ret = make_retriever()
    out = ret.retrieve(QUESTION)
    order = [r.chunk.id for r in out]
    # c1 (bm rank 2, sem rank 3) beats c3 (bm rank 1 only) and c4 (sem rank 2 only)
    assert order.index("c1") < order.index("c3")
    assert order.index("c1") < order.index("c4")


def test_ac5_returns_at_most_top_n():
    _, ret = make_retriever(top_n=2)
    out = ret.retrieve(QUESTION)
    assert [r.chunk.id for r in out] == ["c2", "c1"]
    _, ret1 = make_retriever(top_n=1)
    assert [r.chunk.id for r in ret1.retrieve(QUESTION)] == ["c2"]
    _, ret3 = make_retriever(top_n=3)
    assert len(ret3.retrieve(QUESTION)) == 3


def test_ac5_unknown_semantic_ids_are_skipped():
    _, ret = make_retriever(top_n=6)
    out = ret.retrieve(QUESTION)
    assert "ghost" not in [r.chunk.id for r in out]
    assert len(out) == 4  # c2, c1, c3, c4 only; nothing padded in


def test_ac5_semantic_search_called_with_question_k_each_degree():
    store, ret = make_retriever(k_each=7)
    ret.retrieve(QUESTION)
    assert store.sem_calls == [(QUESTION, 7, "cs")]
    store2, ret2 = make_retriever(k_each=3, degree="all")
    ret2.retrieve("anything at all")
    assert store2.sem_calls == [("anything at all", 3, "all")]


def test_ac5_bm25_built_from_all_chunks_of_degree_at_construction():
    store = FakeStore(eight_chunks(), SEM)
    assert store.all_calls == []
    HybridRetriever(store)
    assert store.all_calls[0] == "cs"
    store2 = FakeStore(eight_chunks(), SEM)
    HybridRetriever(store2, degree="all")
    assert store2.all_calls[0] == "all"


def test_ac5_k_each_limits_each_list():
    store, ret = make_retriever(k_each=2, top_n=6)
    out = ret.retrieve(QUESTION)
    # bm list = [c3, c1]; sem list = [c2, c4]; ties at equal score broken by id
    assert [r.chunk.id for r in out] == ["c2", "c3", "c1", "c4"]
    ranks = {r.chunk.id: (r.bm25_rank, r.semantic_rank) for r in out}
    assert ranks == {"c2": (None, 1), "c3": (1, None), "c1": (2, None), "c4": (None, 2)}


def test_ac5_chunks_come_from_loaded_chunks_and_are_equal():
    store, ret = make_retriever()
    by_id = {c.id: c for c in store.chunks}
    for r in ret.retrieve(QUESTION):
        assert r.chunk == by_id[r.chunk.id]


def test_ac5_deterministic():
    _, ret = make_retriever()
    assert ret.retrieve(QUESTION) == ret.retrieve(QUESTION)


def test_ac5_default_top_n_is_six_and_k_each_twenty():
    chunks = [mk(f"d{i:02d}", text="shared token") for i in range(10)]
    store = FakeStore(chunks, [f"d{i:02d}" for i in range(10)])
    ret = HybridRetriever(store)
    out = ret.retrieve("shared")
    assert len(out) == 6
    assert store.sem_calls == [("shared", 20, "cs")]


# ------------------------------------------------------------------ AC-6

def fake_embed(texts):
    out = []
    for t in texts:
        low = t.lower()
        if "logic" in low or "311" in low:
            out.append([1.0, 0.0, 0.0])
        elif "apply" in low:
            out.append([0.0, 1.0, 0.0])
        else:
            out.append([0.0, 0.0, 1.0])
    return out


def test_ac6_end_to_end_with_real_chunk_store(tmp_path):
    chunks = [
        mk("c311", text="CSE 311 logic proofs", title="CSE 311", type="course_card",
           course_id="CSE 311"),
        mk("c312", text="CSE 312 probability", title="CSE 312", type="course_card",
           course_id="CSE 312"),
        mk("adm", text="Admission apply deadline", title="Admissions"),
    ]
    store = ChunkStore(tmp_path / "db", embed=fake_embed, embedder_name="fake")
    store.add(chunks)
    ret = HybridRetriever(store)
    out = ret.retrieve("cse311")
    assert out[0].chunk.id == "c311"
    assert out[0].bm25_rank == 1
    assert out[0].semantic_rank == 1
    assert [r.chunk.id for r in out] == ["c311", "c312", "adm"]
    stored = {c.id: c for c in chunks}
    for r in out:
        assert r.chunk == stored[r.chunk.id]
        assert r.chunk == store.get(r.chunk.id)
    assert isinstance(out[0].score, float)


# ------------------------------------------------------------------ AC-17

@pytest.mark.parametrize("kw", [{"top_n": 0}, {"k_each": 0}, {"top_n": -1}, {"k_each": -3},
                                {"top_n": 1.5}, {"k_each": 2.0}])
def test_ac17_retriever_bad_constructor_args(kw):
    with pytest.raises(ValueError):
        HybridRetriever(FakeStore(eight_chunks(), SEM), **kw)


def test_ac17_retriever_boundary_one_is_valid():
    HybridRetriever(FakeStore(eight_chunks(), SEM), top_n=1, k_each=1)


@pytest.mark.parametrize("q", ["", "   ", "\n\t "])
def test_ac17_retrieve_blank_question_raises(q):
    store, ret = make_retriever()
    with pytest.raises(ValueError):
        ret.retrieve(q)
    assert store.sem_calls == []


@pytest.mark.parametrize("q", [5, None, ["x"]])
def test_ac17_retrieve_non_str_raises(q):
    _, ret = make_retriever()
    with pytest.raises(ValueError):
        ret.retrieve(q)


# ------------------------------------------------------------------ AC-24

def test_ac24_fewer_chunks_than_top_n_returns_all():
    chunks = [mk("c1", text="alpha"), mk("c2", text="beta")]
    store = FakeStore(chunks, ["c2", "c1"])
    out = HybridRetriever(store, top_n=6).retrieve("alpha")
    assert sorted(r.chunk.id for r in out) == ["c1", "c2"]


def test_ac24_no_bm25_hits_still_returns_semantic_results():
    chunks = [mk("c1", text="alpha"), mk("c2", text="beta"), mk("c4", text="delta")]
    store = FakeStore(chunks, ["c4", "c2"])
    out = HybridRetriever(store).retrieve("xylophone")
    assert [r.chunk.id for r in out] == ["c4", "c2"]
    assert [r.bm25_rank for r in out] == [None, None]
    assert [r.semantic_rank for r in out] == [1, 2]


def test_ac24_no_semantic_hits_still_returns_bm25_results():
    chunks = [mk("c1", text="alpha"), mk("c2", text="beta")]
    store = FakeStore(chunks, [])
    out = HybridRetriever(store).retrieve("alpha")
    assert [r.chunk.id for r in out] == ["c1"]
    assert out[0].bm25_rank == 1 and out[0].semantic_rank is None


def test_ac24_nothing_found_anywhere_returns_empty_list():
    store = FakeStore([mk("c1", text="alpha")], [])
    assert HybridRetriever(store).retrieve("xylophone") == []
