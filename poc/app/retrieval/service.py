"""Retrieval service: runs any of the five PoC retrieval configurations.

Modes (the four method IDs plus hybrid without the reranker):
  m01_keyword          M-01  PostgreSQL full-text search (OR lexemes, ts_rank_cd)
  m02_vector_minilm    M-02  exact vector search, all-MiniLM-L6-v2 (384-d)
  m03_vector_bge       M-03  exact vector search, bge-base-en-v1.5 (768-d)
  hybrid_rrf           RRF of BGE top-40 and full-text top-40, top-20 fused (no reranker)
  m04_hybrid_rerank    M-04  hybrid top-20 -> cross-encoder reranker -> top-5

All modes call filters.build_where(), so role/status (and, for personal questions,
program/catalog-year) filters are SQL WHERE conditions applied before ranking.
Timings returned are in milliseconds.
"""
from __future__ import annotations

import time

from .. import config
from ..ingest.embed import embed_query
from .filters import CHUNK_COLS, FROM_JOIN, AccessContext, build_where
from .hybrid import rrf_fuse
from .keyword import keyword_search
from .rerank import rerank
from .vector import semantic_similarity, vector_search

MODES = ["m01_keyword", "m02_vector_minilm", "m03_vector_bge", "hybrid_rrf", "m04_hybrid_rerank"]
MODE_LABELS = {
    "m01_keyword": "M-01 keyword (full-text)",
    "m02_vector_minilm": "M-02 vector (MiniLM)",
    "m03_vector_bge": "M-03 vector (BGE)",
    "hybrid_rrf": "Hybrid RRF (no reranker)",
    "m04_hybrid_rerank": "M-04 hybrid + reranker",
}


def _fetch_by_ids(conn, ids: list[int], ctx: AccessContext) -> list[dict]:
    if not ids:
        return []
    where, params = build_where(ctx)
    params["ids"] = ids
    rows = conn.execute(
        f"SELECT {CHUNK_COLS} {FROM_JOIN} WHERE {where} AND c.id = ANY(%(ids)s)", params
    ).fetchall()
    by_id = {r["id"]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def retrieve(conn, query: str, ctx: AccessContext, mode: str, top_k: int | None = None,
             qvecs: dict | None = None) -> tuple[list[dict], dict]:
    if mode not in MODES:
        raise ValueError(f"unknown retrieval mode: {mode}")
    top_k = top_k or config.TOP_K_FINAL
    qvecs = qvecs if qvecs is not None else {}
    timings: dict = {}

    def query_vec(kind: str):
        if kind in qvecs:
            return qvecs[kind], 0.0
        t0 = time.perf_counter()
        v = embed_query(kind, query)
        dt = (time.perf_counter() - t0) * 1000.0
        qvecs[kind] = v
        return v, dt

    if mode == "m01_keyword":
        t0 = time.perf_counter()
        rows = keyword_search(conn, query, ctx, k=top_k)
        timings = {"fts_ms": round((time.perf_counter() - t0) * 1000.0, 2)}
        timings["total_ms"] = timings["fts_ms"]
        return rows, timings

    if mode in ("m02_vector_minilm", "m03_vector_bge"):
        kind = "minilm" if mode == "m02_vector_minilm" else "bge"
        v, embed_ms = query_vec(kind)
        t0 = time.perf_counter()
        rows = vector_search(conn, kind, v, ctx, k=top_k)
        sql_ms = (time.perf_counter() - t0) * 1000.0
        for r in rows:
            r["sim"] = float(r["score"])
        timings = {
            "embed_ms": round(embed_ms, 2),
            "vector_sql_ms": round(sql_ms, 2),
            "total_ms": round(embed_ms + sql_ms, 2),
        }
        return rows, timings

    # hybrid_rrf and m04_hybrid_rerank
    v, embed_ms = query_vec("bge")
    t0 = time.perf_counter()
    vec_rows = vector_search(conn, "bge", v, ctx, k=config.TOP_K_VECTOR)
    t_vec = (time.perf_counter() - t0) * 1000.0
    t0 = time.perf_counter()
    kw_rows = keyword_search(conn, query, ctx, k=config.TOP_K_FULLTEXT)
    t_fts = (time.perf_counter() - t0) * 1000.0
    t0 = time.perf_counter()
    fused = rrf_fuse([[r["id"] for r in vec_rows], [r["id"] for r in kw_rows]],
                     k=config.RRF_K, top=config.TOP_K_FUSED)
    t_fuse = (time.perf_counter() - t0) * 1000.0
    cand = _fetch_by_ids(conn, [i for i, _ in fused], ctx)
    fmap = dict(fused)
    vmap = {r["id"]: r for r in vec_rows}
    for r in cand:
        r["score"] = float(fmap.get(r["id"], 0.0))
        if r["id"] in vmap:
            r["sim"] = float(vmap[r["id"]]["score"])
    pre_ms = embed_ms + t_vec + t_fts + t_fuse
    timings = {
        "embed_ms": round(embed_ms, 2),
        "vector_sql_ms": round(t_vec, 2),
        "fts_ms": round(t_fts, 2),
        "fuse_ms": round(t_fuse, 2),
        "pre_rerank_ms": round(pre_ms, 2),
    }
    if mode == "hybrid_rrf":
        rows = cand[:top_k]
        timings["total_ms"] = round(pre_ms, 2)
        return rows, timings

    t0 = time.perf_counter()
    rows = rerank(query, cand, top_k=top_k)
    t_rr = (time.perf_counter() - t0) * 1000.0
    missing = [r["id"] for r in rows if r.get("sim") is None]
    if missing:
        sims = semantic_similarity(conn, missing, v)
        for r in rows:
            if r.get("sim") is None:
                r["sim"] = sims.get(r["id"])
    timings["rerank_ms"] = round(t_rr, 2)
    timings["total_ms"] = round(pre_ms + t_rr, 2)
    return rows, timings
