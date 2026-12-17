"""AccessContext -> SQL WHERE clause, shared by all retrieval modes.

Every retrieval mode (keyword, vector, hybrid, reranked) applies this filter in
SQL *before* ranking, so restricted or inactive passages never become candidates.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AccessContext:
    role: str
    program: str | None = None
    catalog_year: int | None = None
    personal: bool = False


# Columns returned for every retrieved chunk (never includes embeddings).
CHUNK_COLS = (
    "c.id, c.document_id, c.page, c.chunk_index, c.text, c.course_codes, "
    "c.allowed_roles, c.status, c.program, c.catalog_years, "
    "d.file AS document_file, d.title AS document_title, d.doc_type"
)
FROM_JOIN = "FROM chunks c JOIN documents d ON d.id = c.document_id"


def build_where(ctx: AccessContext, personal: bool | None = None) -> tuple[str, dict]:
    """Return (sql_where_fragment, named_params) for alias c = chunks."""
    is_personal = ctx.personal if personal is None else personal
    clauses = [
        "c.status = 'active'",
        "c.allowed_roles @> ARRAY[%(role)s]::text[]",
    ]
    params: dict = {"role": ctx.role}
    if is_personal and ctx.program:
        clauses.append("(c.program = 'ALL' OR c.program = %(program)s)")
        params["program"] = ctx.program
    if is_personal and ctx.catalog_year is not None:
        clauses.append("(c.catalog_years IS NULL OR %(catalog_year)s = ANY(c.catalog_years))")
        params["catalog_year"] = ctx.catalog_year
    return " AND ".join(clauses), params
