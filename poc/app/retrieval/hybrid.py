"""Hybrid retrieval: Reciprocal Rank Fusion of the full-text and vector rankings."""
from __future__ import annotations

from collections import defaultdict


def rrf_fuse(ranked_id_lists: list[list[int]], k: int = 60, top: int = 20) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion. ranked_id_lists: one ordered id list per retriever."""
    scores: dict[int, float] = defaultdict(float)
    for ids in ranked_id_lists:
        for rank, cid in enumerate(ids, start=1):
            scores[cid] += 1.0 / (k + rank)
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return ordered[:top]
