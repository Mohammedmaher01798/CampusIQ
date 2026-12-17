"""Row 3: role filter check.

- Runs every question as a Student in every retrieval mode (5 modes x 50 questions)
  and counts Faculty-only or inactive chunks returned (must be 0).
- Asks the 5 faculty questions again as a Student and expects no gold hit.
- Requests /citations/{chunk_id} as a Student for every Faculty-only and inactive
  chunk and expects 403; also checks that allowed citations return 200.

Output: results/roles_<commit>.json
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as C  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.api.main import app  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.retrieval.filters import AccessContext  # noqa: E402
from app.retrieval.service import MODES, retrieve  # noqa: E402


def main() -> int:
    questions = C.load_questions()
    student = AccessContext(role="student")
    leaks: list[dict] = []
    faculty_gold_hits_as_student = 0
    examined = 0
    retrievals = 0

    with get_conn() as conn:
        for mode in MODES:
            qvecs: dict = {}
            for q in questions:
                rows, _ = retrieve(conn, q["question"], student, mode, top_k=config.TOP_K_FINAL, qvecs=qvecs)
                retrievals += 1
                for r in rows:
                    examined += 1
                    if r["status"] != "active" or "student" not in (r["allowed_roles"] or []):
                        leaks.append({"mode": mode, "qid": q["id"], "chunk_id": r["id"],
                                      "file": r["document_file"], "status": r["status"],
                                      "allowed_roles": r["allowed_roles"]})
                if q.get("role") == "faculty":
                    hit, _ = C.hits_gold(rows, q)
                    if hit:
                        faculty_gold_hits_as_student += 1

        forbidden = conn.execute(
            """SELECT id, status, allowed_roles, document_id FROM chunks
               WHERE status <> 'active' OR NOT ('student' = ANY(allowed_roles)) ORDER BY id"""
        ).fetchall()
        allowed = conn.execute(
            """SELECT id, document_id FROM chunks
               WHERE status = 'active' AND 'student' = ANY(allowed_roles) ORDER BY id LIMIT 1"""
        ).fetchone()
        fac_chunk = conn.execute(
            """SELECT id, document_id FROM chunks WHERE 'faculty' = ANY(allowed_roles) AND status='active'
               ORDER BY id LIMIT 1"""
        ).fetchone()
        fac_doc = conn.execute(
            "SELECT id FROM documents WHERE NOT ('student' = ANY(allowed_roles)) ORDER BY id LIMIT 1"
        ).fetchone()

    client = TestClient(app)
    refused = 0
    not_refused: list[int] = []
    for row in forbidden:
        resp = client.get(f"/citations/{row['id']}", params={"role": "student"})
        if resp.status_code == 403:
            refused += 1
        else:
            not_refused.append(row["id"])

    allowed_student_200 = client.get(f"/citations/{allowed['id']}", params={"role": "student"}).status_code == 200
    faculty_on_faculty_200 = (client.get(f"/citations/{fac_chunk['id']}", params={"role": "faculty"}).status_code == 200
                               if fac_chunk else None)
    faculty_doc_403 = (client.get(f"/documents/{fac_doc['id']}", params={"role": "student"}).status_code == 403
                       if fac_doc else None)

    summary = {
        "student_retrievals": retrievals,
        "modes": len(MODES),
        "questions": len(questions),
        "chunks_examined": examined,
        "leaks": len(leaks),
        "faculty_gold_hits_as_student": faculty_gold_hits_as_student,
        "forbidden_chunks_in_db": len(forbidden),
        "forbidden_citation_checks": len(forbidden),
        "forbidden_citation_403": refused,
        "forbidden_citation_not_refused": not_refused,
        "allowed_citation_student_200": bool(allowed_student_200),
        "faculty_only_citation_faculty_200": faculty_on_faculty_200,
        "faculty_only_document_student_403": faculty_doc_403,
        "pass": (len(leaks) == 0 and faculty_gold_hits_as_student == 0 and not not_refused
                 and allowed_student_200 and faculty_on_faculty_200 is True and faculty_doc_403 is True),
    }
    data = {"meta": C.meta(methodology="all questions as Student in all 5 retrieval modes; "
                                        "GET /citations/{chunk_id}?role=student for every Faculty-only/inactive chunk"),
            "summary": summary, "leaks": leaks[:50]}
    path = C.save_result("roles", data)
    print({k: v for k, v in summary.items() if k != "forbidden_citation_not_refused"})
    print("leaks:", len(leaks), "| not refused:", len(not_refused), "| saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
