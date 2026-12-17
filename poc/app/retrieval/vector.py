"""M-02 / M-03: exact (brute-force) vector search over pgvector."""
from __future__ import annotations

from ..ingest.embed import vec_literal
from .filters import CHUNK_COLS, FROM_JOIN, AccessContext, build_where

_COL = {"minilm": "embedding_minilm", "bge": "embedding_bge"}


def vector_search(conn, kind: str, qvec, ctx: AccessContext, k: int = 40,
                  personal: bool | None = None) -> list[dict]:
    col = _COL[kind]
    where, params = build_where(ctx, personal)
    params.update({"qv": vec_literal(qvec), "k": k})
    sql = f"""
        SELECT {CHUNK_COLS},
               1 - (c.{col} <=> %(qv)s::vector) AS score,
               1 - (c.embedding_bge <=> %(qv)s::vector) AS bge_sim,
               1 - (c.embedding_minilm <=> %(qv)s::vector) AS minilm_sim
        {FROM_JOIN}
        WHERE {where}
        ORDER BY c.{col} <=> %(qv)s::vector ASC, c.id ASC
        LIMIT %(k)s
    """
    return conn.execute(sql, params).fetchall()


def semantic_similarity(conn, ids: list[int], qvec_bge) -> dict[int, float]:
    """Cosine similarity (BGE embeddings) for a list of chunk ids."""
    if not ids:
        return {}
    rows = conn.execute(
        """SELECT id, 1 - (embedding_bge <=> %(qv)s::vector) AS sim
           FROM chunks WHERE id = ANY(%(ids)s)""",
        {"qv": vec_literal(qvec_bge), "ids": ids},
    ).fetchall()
    return {r["id"]: float(r["sim"]) for r in rows}
