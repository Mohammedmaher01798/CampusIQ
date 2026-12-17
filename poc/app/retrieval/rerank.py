"""M-04: cross-encoder reranking of the fused top-20 candidates."""
from __future__ import annotations

from functools import lru_cache

from .. import config


@lru_cache(maxsize=1)
def get_reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(config.RERANKER_MODEL, device="cpu")


def rerank(query: str, rows: list[dict], top_k: int = 5, max_chars: int = 1600) -> list[dict]:
    if not rows:
        return []
    model = get_reranker()
    pairs = [(query, (r["text"] or "")[:max_chars]) for r in rows]
    scores = model.predict(pairs, batch_size=16, show_progress_bar=False)
    scored = []
    for i, r in enumerate(rows):
        item = dict(r)
        item["rerank_score"] = float(scores[i])
        scored.append(item)
    scored.sort(key=lambda r: (-r["rerank_score"], r["id"]))
    return scored[:top_k]
