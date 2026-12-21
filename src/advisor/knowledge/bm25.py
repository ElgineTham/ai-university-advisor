"""Tokenizer and BM25 keyword index."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Sequence

_STOPWORDS = frozenset(
    "a an and are as at be by can do does for from how i in is it me my of on or "
    "the to what when where which who why with you your".split()
)
_SYNONYMS = {
    "prereq": "prerequisite", "prereqs": "prerequisite",
    "prerequisites": "prerequisite",
    "reqs": "requirement", "requirements": "requirement",
}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def tokenize(text: str) -> list[str]:
    s = text.lower()
    s = re.sub(r"([^\W\d_])(\d)", r"\1 \2", s)
    out = []
    for t in re.findall(r"[^\W_]+", s):
        if t in _STOPWORDS:
            continue
        out.append(_SYNONYMS.get(t, t))
    return out


class BM25Index:
    def __init__(self, docs: Sequence[tuple[str, str]], k1: float = 1.5, b: float = 0.75):
        if not k1 > 0:
            raise ValueError("k1 must be > 0")
        if not 0 <= b <= 1:
            raise ValueError("b must be in [0, 1]")
        self._k1 = k1
        self._b = b
        self._ids: list[str] = []
        self._tfs: list[Counter] = []
        self._dls: list[int] = []
        seen = set()
        for did, text in docs:
            if did in seen:
                raise ValueError(f"duplicate doc id: {did}")
            seen.add(did)
            toks = tokenize(text)
            self._ids.append(did)
            self._tfs.append(Counter(toks))
            self._dls.append(len(toks))
        self._df: Counter = Counter()
        for tf in self._tfs:
            self._df.update(tf.keys())
        n = len(self._ids)
        self._avgdl = sum(self._dls) / n if n else 0.0

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        if not _is_int(k) or k < 1:
            raise ValueError("k must be an int >= 1")
        n = len(self._ids)
        terms = list(dict.fromkeys(tokenize(query)))
        if n == 0 or not terms or self._avgdl == 0:
            return []
        scored = []
        for i, did in enumerate(self._ids):
            tfs = self._tfs[i]
            norm = self._k1 * (1 - self._b + self._b * self._dls[i] / self._avgdl)
            score = 0.0
            for t in terms:
                tf = tfs.get(t, 0)
                if tf == 0:
                    continue
                nt = self._df[t]
                idf = math.log(1 + (n - nt + 0.5) / (nt + 0.5))
                score += idf * tf * (self._k1 + 1) / (tf + norm)
            if score > 0:
                scored.append((did, score))
        scored.sort(key=lambda t: (-t[1], t[0]))
        return scored[:k]
