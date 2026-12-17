"""CampusIQ PoC API (FastAPI).

Endpoints:
  GET  /health
  POST /ask                    role-filtered hybrid retrieval -> grounded, validated answer with citations
  GET  /citations/{chunk_id}   passage + page for a citation (403 when the role may not see it)
  GET  /documents/{doc_id}     the cited PDF (same access check) so the viewer can open it at #page=N
  POST /transcript/check       raw PDF bytes in memory -> parsed rows, recomputed/printed GPA, mismatch flags
  GET  /                       one-page demo
"""
from __future__ import annotations

import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config
from ..assistant.answer import answer_question
from ..db import get_conn
from ..retrieval.filters import AccessContext
from ..transcript.parser import UnrecognizedLayoutError, parse_transcript
from ..transcript.reconcile import reconcile

app = FastAPI(title="CampusIQ PoC", version="0.1.0")

VALID_ROLES = {"student", "faculty", "admin"}


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    role: str = "student"
    program: str | None = None
    catalog_year: int | None = None
    mode: str | None = None


@app.get("/health")
def health():
    try:
        with get_conn() as conn:
            n = conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"]
        return {"status": "ok", "chunks": n, "llm_provider": config.LLM_PROVIDER,
                "llm_model": config.LLM_MODEL, "ask_mode": config.DEFAULT_ASK_MODE}
    except Exception as exc:  # pragma: no cover - operational
        raise HTTPException(status_code=503, detail=f"database unavailable: {exc}")


@app.post("/ask")
def ask(req: AskRequest):
    role = (req.role or "").strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=422, detail="role must be student, faculty or admin")
    ctx = AccessContext(role=role, program=req.program, catalog_year=req.catalog_year, personal=False)
    t0 = time.perf_counter()
    try:
        with get_conn() as conn:
            outcome = answer_question(conn, req.question.strip(), ctx, mode=req.mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    resp = outcome.to_dict()
    resp["question"] = req.question.strip()
    resp["role"] = role
    resp["wall_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return resp


@app.get("/citations/{chunk_id}")
def citation(chunk_id: int, role: str = "student"):
    role = role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=422, detail="role must be student, faculty or admin")
    with get_conn() as conn:
        row = conn.execute(
            """SELECT c.id, c.document_id, c.page, c.text, c.allowed_roles, c.status, d.file, d.title
               FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id = %s""",
            (chunk_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="citation not found")
    if row["status"] != "active" or role not in (row["allowed_roles"] or []):
        raise HTTPException(status_code=403,
                            detail="forbidden: this document is not available for your role")
    return {
        "chunk_id": row["id"], "document_id": row["document_id"], "document_file": row["file"],
        "document_title": row["title"], "page": row["page"], "passage": row["text"],
        "pdf_url": f"/documents/{row['document_id']}?role={role}#page={row['page']}",
    }


@app.get("/documents/{doc_id}")
def document(doc_id: int, role: str = "student"):
    role = role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=422, detail="role must be student, faculty or admin")
    with get_conn() as conn:
        row = conn.execute("SELECT file, allowed_roles, status FROM documents WHERE id = %s",
                           (doc_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="document not found")
    if row["status"] != "active" or role not in (row["allowed_roles"] or []):
        raise HTTPException(status_code=403, detail="forbidden: this document is not available for your role")
    path = config.PDF_DIR / row["file"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="file missing")
    return FileResponse(str(path), media_type="application/pdf", filename=row["file"])


@app.post("/transcript/check")
async def transcript_check(request: Request):
    # Raw body is read in memory: no UploadFile (which spools to disk), no temporary file.
    body = await request.body()
    if len(body) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large")
    if not body.startswith(b"%PDF"):
        raise HTTPException(status_code=422, detail="not a PDF file")
    t0 = time.perf_counter()
    try:
        parsed = parse_transcript(body)
    except UnrecognizedLayoutError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    result = reconcile(parsed)
    return {
        "student": result["student"],
        "rows": parsed["rows"],
        "rows_parsed": result["rows_parsed"],
        "printed_terms": parsed["printed_terms"],
        "printed_cumulative_gpa": parsed["printed_cumulative_gpa"],
        "printed_total_earned_credits": parsed["printed_total_earned_credits"],
        "computed_cumulative_gpa": result["cumulative"]["computed_gpa"],
        "computed_earned_credits": result["earned_credits"]["computed"],
        "terms": result["terms"],
        "earned_credits": result["earned_credits"],
        "mismatches": result["mismatches"],
        "mismatch_count": result["mismatch_count"],
        "flagged": result["flagged"],
        "ok": result["ok"],
        "warnings": result["parse_warnings"],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


@app.get("/")
def index():
    return FileResponse(str(config.WEB_DIR / "index.html"))


@app.get("/app.js")
def app_js():
    return FileResponse(str(config.WEB_DIR / "app.js"), media_type="application/javascript")
