"""M-01: keyword retrieval baseline (PostgreSQL full-text search)."""
from __future__ import annotations

from .filters import CHUNK_COLS, FROM_JOIN, AccessContext, build_where


def keyword_search(conn, query: str, ctx: AccessContext, k: int = 40,
                   personal: bool | None = None) -> list[dict]:
    """Lexical baseline: OR-query over the question's lexemes, ranked with ts_rank_cd."""
    where, params = build_where(ctx, personal)
    qt = conn.execute(
        "SELECT plainto_tsquery('english', %(q)s)::text AS qt", {"q": query}
    ).fetchone()["qt"]
    if not qt or not qt.strip():
        return []
    or_query = qt.replace(" & ", " | ")
    params = {**params, "qt": or_query, "k": k}
    sql = f"""
        SELECT {CHUNK_COLS},
               ts_rank_cd(c.tsv, to_tsquery('english', %(qt)s)) AS score
        {FROM_JOIN}
        WHERE {where}
          AND c.tsv @@ to_tsquery('english', %(qt)s)
        ORDER BY score DESC, c.id ASC
        LIMIT %(k)s
    """
    return conn.execute(sql, params).fetchall()
