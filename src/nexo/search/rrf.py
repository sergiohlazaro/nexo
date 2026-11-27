"""Reciprocal Rank Fusion (ADR 0005)."""

from __future__ import annotations

from collections.abc import Hashable, Sequence

RRF_K = 60


def fuse[K: Hashable](rankings: Sequence[Sequence[K]], k: int = RRF_K) -> list[K]:
    """Combine ranked lists: score(d) = sum 1 / (k + rank). Ties keep first appearance."""
    scores: dict[K, float] = {}
    order: dict[K, int] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            order.setdefault(item, len(order))
    return sorted(scores, key=lambda item: (-scores[item], order[item]))
