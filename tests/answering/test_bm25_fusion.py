"""Tokenizer, BM25 and RRF (spec: specs/rag-backend.md, AC-1..4, AC-16, AC-23)."""
import math

import pytest

from advisor.knowledge.bm25 import BM25Index, tokenize
from advisor.knowledge.fusion import rrf

STOPWORDS = ("a an and are as at be by can do does for from how i in is it me my "
             "of on or the to what when where which who why with you your").split()


# ------------------------------------------------------------------ AC-1

@pytest.mark.parametrize("text,expected", [
    ("What are the prereqs for CSE311?", ["prerequisite", "cse", "311"]),
    ("Prerequisites (prereqs): CSE 123", ["prerequisite", "prerequisite", "cse", "123"]),
    ("cse-311", ["cse", "311"]),
    ("Café naïve", ["café", "naïve"]),
    ("requirements", ["requirement"]),
    ("the of and", []),
    ("snake_case", ["snake", "case"]),
])
def test_ac1_tokenize_spec_examples(text, expected):
    out = tokenize(text)
    assert isinstance(out, list)
    assert out == expected


def test_ac1_tokenize_synonyms_all_forms():
    assert tokenize("prereq prereqs prerequisites prerequisite") == ["prerequisite"] * 4
    assert tokenize("reqs requirements requirement") == ["requirement"] * 3


def test_ac1_tokenize_lowercases_before_synonyms():
    assert tokenize("PREREQS Requirements") == ["prerequisite", "requirement"]


@pytest.mark.parametrize("word", STOPWORDS)
def test_ac1_every_listed_stopword_is_dropped(word):
    assert tokenize(word) == []
    assert tokenize(word.upper()) == []


@pytest.mark.parametrize("word", ["any", "this", "that", "not", "whom", "because", "cse"])
def test_ac1_non_stopwords_are_kept(word):
    assert tokenize(word) == [word]


def test_ac1_letter_digit_split_and_order_with_duplicates():
    assert tokenize("MATH126 math 126 MATH-126") == ["math", "126"] * 3


def test_ac1_letter_digit_split_is_only_letter_followed_by_digit():
    # digit followed by letter is NOT split; each letter->digit boundary is.
    assert tokenize("x1y2") == ["x", "1y", "2"]
    assert tokenize("311cse") == ["311cse"]


def test_ac1_empty_and_punctuation_only():
    assert tokenize("") == []
    assert tokenize("  ?! -- __ ") == []


# ------------------------------------------------------------------ AC-2

DOCS_AC2 = [("a", "cse 311 logic"), ("b", "cse 312 probability"), ("c", "admission apply")]


def test_ac2_bm25_exact_score_for_rare_term():
    idx = BM25Index(DOCS_AC2)
    res = idx.search("311", 5)
    assert [d for d, _ in res] == ["a"]
    expected = (math.log(1 + (3 - 1 + 0.5) / (1 + 0.5))
                * 1 * 2.5 / (1 + 1.5 * (1 - 0.75 + 0.75 * 3 / (8 / 3))))
    assert res[0][1] == pytest.approx(expected, abs=1e-9)


def test_ac2_bm25_tie_broken_by_id():
    idx = BM25Index(DOCS_AC2)
    res = idx.search("cse", 5)
    assert [d for d, _ in res] == ["a", "b"]
    assert res[0][1] == pytest.approx(res[1][1], abs=1e-12)
    expected = (math.log(1 + (3 - 2 + 0.5) / (2 + 0.5))
                * 1 * 2.5 / (1 + 1.5 * (1 - 0.75 + 0.75 * 3 / (8 / 3))))
    assert res[0][1] == pytest.approx(expected, abs=1e-9)


def test_ac2_result_types():
    res = BM25Index(DOCS_AC2).search("cse", 5)
    assert isinstance(res, list)
    for d, s in res:
        assert isinstance(d, str) and isinstance(s, float)


def _reference_scores(docs, query, k1, b):
    toks = {i: tokenize(t) for i, t in docs}
    n = len(docs)
    avgdl = sum(len(t) for t in toks.values()) / n
    out = {}
    for q in set(tokenize(query)):
        nt = sum(1 for t in toks.values() if q in t)
        if nt == 0:
            continue
        idf = math.log(1 + (n - nt + 0.5) / (nt + 0.5))
        for i, t in toks.items():
            tf = t.count(q)
            if tf:
                out[i] = out.get(i, 0.0) + idf * tf * (k1 + 1) / (
                    tf + k1 * (1 - b + b * len(t) / avgdl))
    return out


@pytest.mark.parametrize("k1,b", [(1.5, 0.75), (1.2, 0.5), (2.0, 0.0), (0.8, 1.0)])
def test_ac2_bm25_matches_formula_on_multi_term_queries(k1, b):
    docs = [
        ("d1", "cse 311 logic proofs cse 311 induction"),
        ("d2", "cse 312 probability counting"),
        ("d3", "admission apply deadline apply apply"),
        ("d4", "logic gates digital design cse 369"),
        ("d5", "prerequisites for cse 311 and cse 312"),
    ]
    idx = BM25Index(docs, k1=k1, b=b)
    for q in ["cse 311", "logic proofs apply", "prereqs cse", "digital 369 probability"]:
        ref = _reference_scores(docs, q, k1, b)
        got = dict(idx.search(q, 10))
        assert set(got) == {i for i, s in ref.items() if s > 0}
        for i, s in got.items():
            assert s == pytest.approx(ref[i], abs=1e-9)
        scores = [s for _, s in idx.search(q, 10)]
        assert scores == sorted(scores, reverse=True)


# ------------------------------------------------------------------ AC-3

def test_ac3_more_matching_terms_rank_higher():
    idx = BM25Index([("x", "cse 311 card cse 311"), ("y", "cse 312 prerequisite cse 311")])
    res = idx.search("cse 311", 2)
    assert res[0][0] == "x"
    assert res[0][1] > res[1][1]


def test_ac3_repeated_query_term_counts_once():
    idx = BM25Index(DOCS_AC2 + [("d", "311 311 other")])
    a = idx.search("311", 5)
    b = idx.search("311 311", 5)
    c = idx.search("311 311 311", 5)
    assert [d for d, _ in a] == [d for d, _ in b] == [d for d, _ in c]
    for (_, s1), (_, s2), (_, s3) in zip(a, b, c):
        assert s1 == pytest.approx(s2, abs=1e-12)
        assert s1 == pytest.approx(s3, abs=1e-12)


def test_ac3_k_caps_results():
    docs = [(f"d{i}", "cse topic") for i in range(5)]
    idx = BM25Index(docs)
    assert len(idx.search("cse", 1)) == 1
    assert len(idx.search("cse", 3)) == 3
    assert len(idx.search("cse", 5)) == 5
    assert len(idx.search("cse", 99)) == 5
    assert [d for d, _ in idx.search("cse", 3)] == ["d0", "d1", "d2"]


def test_ac3_only_positive_scores_returned_and_deterministic():
    idx = BM25Index(DOCS_AC2)
    r1 = idx.search("logic apply zzz", 10)
    r2 = idx.search("logic apply zzz", 10)
    assert r1 == r2
    assert {d for d, _ in r1} == {"a", "c"}
    assert all(s > 0 for _, s in r1)


def test_ac3_synonyms_apply_to_docs_and_queries():
    idx = BM25Index([("p", "the prereqs are listed"), ("q", "unrelated words")])
    assert [d for d, _ in idx.search("prerequisites", 5)] == ["p"]


# ------------------------------------------------------------------ AC-4

def test_ac4_rrf_spec_example():
    out = rrf([["a", "b", "c"], ["c", "a"]])
    assert [i for i, _ in out] == ["a", "c", "b"]
    exp = {"a": 1 / 61 + 1 / 62, "c": 1 / 63 + 1 / 61, "b": 1 / 62}
    for i, s in out:
        assert s == pytest.approx(exp[i], abs=1e-12)


def test_ac4_rrf_repeated_id_in_one_list_counts_once():
    out = rrf([["a", "a", "b"]])
    d = dict(out)
    assert d["a"] == pytest.approx(1 / 61, abs=1e-12)
    assert [i for i, _ in out][0] == "a"
    assert set(d) == {"a", "b"}


def test_ac4_rrf_tie_broken_by_id():
    out = rrf([["b"], ["a"]])
    assert [i for i, _ in out] == ["a", "b"]
    assert out[0][1] == pytest.approx(out[1][1], abs=1e-12)


def test_ac4_rrf_custom_k():
    out = rrf([["a", "b"]], k=1)
    assert dict(out)["a"] == pytest.approx(1 / 2, abs=1e-12)
    assert dict(out)["b"] == pytest.approx(1 / 3, abs=1e-12)
    out10 = rrf([["a"], ["a"]], k=10)
    assert out10[0][1] == pytest.approx(2 / 11, abs=1e-12)


def test_ac4_rrf_sorted_descending_and_types():
    out = rrf([["x", "y", "z"], ["z", "y"], ["y"]])
    assert isinstance(out, list)
    scores = [s for _, s in out]
    assert scores == sorted(scores, reverse=True)
    assert all(isinstance(i, str) and isinstance(s, float) for i, s in out)
    assert out[0][0] == "y"


def test_ac4_rrf_accepts_tuples_and_does_not_mutate():
    inp = [["a", "b"], ["b", "a"]]
    snapshot = [list(x) for x in inp]
    rrf(inp)
    assert inp == snapshot


# ------------------------------------------------------------------ AC-16

def test_ac16_bm25_constructor_errors():
    with pytest.raises(ValueError):
        BM25Index([("a", "x"), ("a", "y")])
    with pytest.raises(ValueError):
        BM25Index(DOCS_AC2, k1=0)
    with pytest.raises(ValueError):
        BM25Index(DOCS_AC2, k1=-1.0)
    with pytest.raises(ValueError):
        BM25Index(DOCS_AC2, b=-0.1)
    with pytest.raises(ValueError):
        BM25Index(DOCS_AC2, b=1.1)


def test_ac16_bm25_parameter_boundaries_are_accepted():
    BM25Index(DOCS_AC2, b=0)
    BM25Index(DOCS_AC2, b=1)
    BM25Index(DOCS_AC2, k1=0.001)


@pytest.mark.parametrize("k", [0, -1, 1.5, True, False])
def test_ac16_bm25_search_bad_k(k):
    idx = BM25Index(DOCS_AC2)
    with pytest.raises(ValueError):
        idx.search("cse", k)


def test_ac16_bm25_search_k_one_is_valid():
    assert len(BM25Index(DOCS_AC2).search("cse", 1)) == 1


@pytest.mark.parametrize("k", [0, True, -1])
def test_ac16_rrf_bad_k(k):
    with pytest.raises(ValueError):
        rrf([["a"]], k=k)


def test_ac16_rrf_k_one_is_valid():
    assert rrf([["a"]], k=1)[0][1] == pytest.approx(0.5)


# ------------------------------------------------------------------ AC-23

def test_ac23_empty_index_returns_empty():
    assert BM25Index([]).search("cse", 5) == []


def test_ac23_stopword_only_or_empty_query_returns_empty():
    idx = BM25Index(DOCS_AC2)
    assert idx.search("the of and", 5) == []
    assert idx.search("", 5) == []
    assert idx.search("???", 5) == []


def test_ac23_query_with_no_matching_term_returns_empty():
    assert BM25Index(DOCS_AC2).search("zebra", 5) == []


def test_ac23_all_empty_docs_return_empty():
    idx = BM25Index([("a", ""), ("b", "the of and"), ("c", "  ")])
    assert idx.search("cse", 5) == []
    assert idx.search("the", 5) == []


def test_ac23_rrf_empty_inputs():
    assert rrf([]) == []
    assert rrf([[], []]) == []
