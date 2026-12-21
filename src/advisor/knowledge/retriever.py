"""Hybrid BM25 + semantic retriever."""

from __future__ import annotations

from dataclasses import dataclass

from .bm25 import BM25Index
from .chunks import Chunk
from .fusion import rrf


@dataclass(frozen=True)
class Retrieved:
    chunk: Chunk
    score: float
    bm25_rank: int | None
    semantic_rank: int | None


def _pos_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


class HybridRetriever:
    def __init__(self, store, k_each: int = 20, top_n: int = 6, degree: str = "cs"):
        if not _pos_int(k_each):
            raise ValueError("k_each must be an int >= 1")
        if not _pos_int(top_n):
            raise ValueError("top_n must be an int >= 1")
        self._store = store
        self._k_each = k_each
        self._top_n = top_n
        self._degree = degree
        chunks = store.all_chunks(degree)
        self._chunks = {c.id: c for c in chunks}
        self._bm25 = BM25Index([(c.id, c.text) for c in chunks])

    def retrieve(self, question: str) -> list[Retrieved]:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")
        bm = [i for i, _ in self._bm25.search(question, self._k_each)]
        sem = [i for i, _ in self._store.semantic_search(question, self._k_each, self._degree)
               if i in self._chunks]
        bm_rank = {i: n for n, i in enumerate(bm, 1)}
        sem_rank = {}
        for i in sem:
            sem_rank.setdefault(i, len(sem_rank) + 1)
        fused = rrf([bm, sem])
        return [
            Retrieved(self._chunks[i], s, bm_rank.get(i), sem_rank.get(i))
            for i, s in fused[: self._top_n]
        ]
