"""AC-13, AC-14, AC-15, AC-17 (store part), AC-21, AC-22, AC-26 (store)."""
import gc

import pytest

from advisor.knowledge import IngestError, StoreError
from advisor.knowledge.chunks import chunk_document, make_structured_chunks
from advisor.knowledge.store import ChunkStore
from corpus_helpers import (AC9_BODY, fake_embed, kw_embed, load_doc, mini_cat,
                            mini_desc, mk)


def open_store(path, name="fake-v1", embed=fake_embed):
    return ChunkStore(path, embed=embed, embedder_name=name)


def all_mini(tmp_path):
    doc = load_doc(tmp_path, AC9_BODY, title="T")
    return make_structured_chunks(mini_cat(), mini_desc()) + chunk_document(doc)


# ---------------------------------------------------------------- AC-13

def test_ac13_round_trip_and_reopen(tmp_path):
    chunks = all_mini(tmp_path)
    assert len(chunks) == 11
    db = tmp_path / "db"
    s = open_store(db)
    s.add(chunks)
    assert s.count() == 11
    for c in chunks:
        got = s.get(c.id)
        assert got == c
        assert isinstance(got.degrees, tuple)
        assert got.course_id is None or isinstance(got.course_id, str)
    assert s.get("does-not-exist") is None
    del s
    gc.collect()
    s2 = open_store(db)
    assert s2.count() == 11
    for c in chunks:
        assert s2.get(c.id) == c
    assert s2.get("cse-311-card").course_id == "CSE 311"
    assert s2.get("admissions-faq-001").course_id is None


def test_ac13_multi_degree_tuple_round_trip(tmp_path):
    c = mk("multi-001", degrees=("all", "cs"))
    s = open_store(tmp_path / "db")
    s.add([c])
    assert s.get("multi-001").degrees == ("all", "cs")


def test_contract_embedder_name_property_and_readonly(tmp_path):
    s = open_store(tmp_path / "db", name="fake-v1")
    assert s.embedder_name == "fake-v1"
    with pytest.raises(AttributeError):
        s.embedder_name = "other"


def test_contract_add_empty_is_noop(tmp_path):
    s = open_store(tmp_path / "db")
    s.add([])
    assert s.count() == 0
    s.add([mk("a-1")])
    s.add([])
    assert s.count() == 1


def test_contract_reset_deletes_all(tmp_path):
    s = open_store(tmp_path / "db")
    s.add([mk("a-1"), mk("a-2")])
    assert s.count() == 2
    s.reset()
    assert s.count() == 0
    assert s.get("a-1") is None
    assert s.embedder_name == "fake-v1"
    s.add([mk("a-1")])  # ids are reusable after reset
    assert s.count() == 1


def test_contract_reset_persists_across_reopen(tmp_path):
    db = tmp_path / "db"
    s = open_store(db)
    s.add([mk("a-1")])
    s.reset()
    del s
    gc.collect()
    s2 = open_store(db)
    assert s2.count() == 0


def test_contract_uses_own_embed_function(tmp_path):
    calls = []

    def spy(texts):
        calls.append(list(texts))
        return fake_embed(texts)

    s = open_store(tmp_path / "db", embed=spy)
    s.add([mk("a-1", text="hello world")])
    assert any("hello world" in batch for batch in calls)


# ---------------------------------------------------------------- AC-14

def degree_chunks():
    return [mk("z-cs", degrees=("cs",)), mk("m-all", degrees=("all",)),
            mk("a-both", degrees=("all", "cs"))]


def test_ac14_all_chunks_sorted_and_filtered(tmp_path):
    s = open_store(tmp_path / "db")
    s.add(degree_chunks())
    assert [c.id for c in s.all_chunks()] == ["a-both", "m-all", "z-cs"]
    assert [c.id for c in s.all_chunks("cs")] == ["a-both", "m-all", "z-cs"]
    assert [c.id for c in s.all_chunks("bio")] == ["a-both", "m-all"]
    assert all(isinstance(c.degrees, tuple) for c in s.all_chunks())


def test_ac14_all_only_chunk_visible_to_any_degree_cs_excluded(tmp_path):
    s = open_store(tmp_path / "db")
    s.add([mk("only-all", degrees=("all",)), mk("only-cs", degrees=("cs",))])
    assert [c.id for c in s.all_chunks("bio")] == ["only-all"]
    assert [c.id for c in s.all_chunks("cs")] == ["only-all", "only-cs"]
    assert [c.id for c in s.all_chunks(None)] == ["only-all", "only-cs"]


def test_ac14_empty_store(tmp_path):
    s = open_store(tmp_path / "db")
    assert s.all_chunks() == [] and s.all_chunks("cs") == []


# ---------------------------------------------------------------- AC-15

def kw_store(tmp_path):
    s = ChunkStore(tmp_path / "kw", embed=kw_embed, embedder_name="kw-v1")
    s.add([
        mk("c-other", text="something else entirely", degrees=("cs",)),
        mk("b-apply", text="how to apply now", degrees=("all",)),
        mk("a-logic", text="logic and proofs", degrees=("cs",)),
        mk("d-other", text="another unrelated text", degrees=("all",)),
    ])
    return s


def test_ac15_logic_first_similarity_one(tmp_path):
    s = kw_store(tmp_path)
    res = s.semantic_search("logic", k=4)
    assert res[0][0] == "a-logic"
    assert abs(res[0][1] - 1.0) < 1e-6
    assert all(isinstance(i, str) and isinstance(sim, float) for i, sim in res)
    assert len(res) == 4
    sims = [sim for _, sim in res]
    assert sims == sorted(sims, reverse=True)
    for _, sim in res[1:]:
        assert abs(sim - 0.0) < 1e-6  # orthogonal


def test_ac15_ties_broken_by_id_ascending(tmp_path):
    s = ChunkStore(tmp_path / "t", embed=kw_embed, embedder_name="kw-v1")
    s.add([mk("t-3", text="zzz"), mk("t-1", text="zzz"), mk("t-2", text="zzz"),
           mk("t-0", text="logic")])
    res = s.semantic_search("zzz", k=10)
    assert [i for i, _ in res] == ["t-1", "t-2", "t-3", "t-0"]
    assert all(abs(sim - 1.0) < 1e-6 for _, sim in res[:3])
    assert abs(res[3][1]) < 1e-6


def test_ac15_k_caps_results(tmp_path):
    s = kw_store(tmp_path)
    assert len(s.semantic_search("logic", k=1)) == 1
    assert len(s.semantic_search("logic", k=3)) == 3
    assert len(s.semantic_search("logic", k=100)) == 4


def test_ac15_apply_query(tmp_path):
    s = kw_store(tmp_path)
    assert s.semantic_search("how do I apply", k=1)[0][0] == "b-apply"


def test_ac15_degree_filter(tmp_path):
    s = kw_store(tmp_path)
    res = s.semantic_search("logic", k=10, degree="bio")
    assert {i for i, _ in res} == {"b-apply", "d-other"}
    assert [i for i, _ in res] == ["b-apply", "d-other"]  # tie at 0.0 -> id ascending
    res_cs = s.semantic_search("logic", k=10, degree="cs")
    assert {i for i, _ in res_cs} == {"a-logic", "b-apply", "c-other", "d-other"}
    assert res_cs[0][0] == "a-logic"


def test_ac15_empty_store_returns_empty(tmp_path):
    s = ChunkStore(tmp_path / "e", embed=kw_embed, embedder_name="kw-v1")
    assert s.semantic_search("logic", k=3) == []


# ---------------------------------------------------------------- AC-21

@pytest.mark.parametrize("name", [None, ""])
def test_ac21_embed_requires_name(tmp_path, name):
    with pytest.raises(ValueError):
        ChunkStore(tmp_path / "db", embed=fake_embed, embedder_name=name)


def test_ac21_embed_without_name_arg(tmp_path):
    with pytest.raises(ValueError):
        ChunkStore(tmp_path / "db", embed=fake_embed)


@pytest.mark.parametrize("k", [0, -1, 2.0])
def test_ac21_bad_k(tmp_path, k):
    s = kw_store(tmp_path)
    with pytest.raises(ValueError):
        s.semantic_search("logic", k=k)


@pytest.mark.parametrize("q", ["", "   ", "\n\t "])
def test_ac21_bad_query(tmp_path, q):
    s = kw_store(tmp_path)
    with pytest.raises(ValueError):
        s.semantic_search(q, k=3)


def test_ac21_k_one_ok(tmp_path):
    assert len(kw_store(tmp_path).semantic_search("logic", k=1)) == 1


# ---------------------------------------------------------------- AC-22

def test_ac22_duplicate_in_batch(tmp_path):
    s = open_store(tmp_path / "db")
    s.add([mk("base-1")])
    with pytest.raises(IngestError) as ei:
        s.add([mk("new-1"), mk("dup-1"), mk("dup-1", text="other")])
    assert "dup-1" in str(ei.value)
    assert s.count() == 1
    assert s.get("new-1") is None and s.get("dup-1") is None


def test_ac22_id_already_in_store(tmp_path):
    s = open_store(tmp_path / "db")
    s.add([mk("base-1", text="original")])
    with pytest.raises(IngestError) as ei:
        s.add([mk("new-2"), mk("base-1", text="replacement")])
    assert "base-1" in str(ei.value)
    assert s.count() == 1
    assert s.get("new-2") is None
    assert s.get("base-1").text == "original"


# ---------------------------------------------------------------- AC-17 (store level)

def test_ac17_embedder_mismatch(tmp_path):
    db = tmp_path / "db"
    s = open_store(db, "fake-v1")
    s.add([mk("a-1"), mk("a-2")])
    del s
    gc.collect()
    with pytest.raises(StoreError) as ei:
        open_store(db, "fake-v2")
    assert "fake-v1" in str(ei.value) and "fake-v2" in str(ei.value)
    s3 = open_store(db, "fake-v1")
    assert s3.count() == 2
    assert s3.embedder_name == "fake-v1"


# ---------------------------------------------------------------- AC-26 (store)

def test_ac26_unicode_round_trip_in_store(tmp_path):
    db = tmp_path / "db"
    c = mk("uni-001", text="Café — naïve résumé", title="Café > Résumé")
    s = open_store(db)
    s.add([c])
    assert s.get("uni-001") == c
    del s
    gc.collect()
    assert open_store(db).get("uni-001").text == "Café — naïve résumé"
