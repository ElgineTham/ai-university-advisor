"""Reciprocal rank fusion."""

from __future__ import annotations

from typing import Sequence


def rrf(rankings: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("k must be an int >= 1")
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen = set()
        pos = 0
        for did in ranking:
            if did in seen:
                continue
            seen.add(did)
            pos += 1
            scores[did] = scores.get(did, 0.0) + 1.0 / (k + pos)
    return sorted(scores.items(), key=lambda t: (-t[1], t[0]))
