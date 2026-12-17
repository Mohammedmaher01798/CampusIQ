"""C-05 ingestion CLI.

Reads data/manifest.csv, extracts each PDF per page, cleans it, chunks it within
page boundaries, embeds every chunk with M-02 (MiniLM) and M-03 (BGE) and writes
documents / document_versions / chunks to PostgreSQL + pgvector.

Usage:  python -m app.ingest.run_ingest [--manifest data/manifest.csv] [--reset]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from pathlib import Path

from .. import config
from ..db import get_conn
from .chunk import chunk_page
from .clean import clean_pages
from .embed import embed_texts, vec_literal
from .extract import extract_pages

BATCH = 64


def _split_list(value: str) -> list[str]:
    return [v.strip() for v in (value or "").split(";") if v.strip()]


def _split_years(value: str) -> list[int] | None:
    years = [int(v) for v in _split_list(value)]
    return years or None


def read_manifest(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["allowed_roles"] = _split_list(r.get("allowed_roles", ""))
        r["catalog_years"] = _split_years(r.get("catalog_years", ""))
        r["program"] = (r.get("program") or "ALL").strip()
        r["status"] = (r.get("status") or "active").strip().lower()
    return rows


def ingest_document(conn, row: dict) -> dict:
    pdf_path = config.PDF_DIR / row["file"]
    t0 = time.perf_counter()
    pages = extract_pages(str(pdf_path))
    cleaned = clean_pages(pages)
    chunks: list[dict] = []
    for pno, text in enumerate(cleaned, start=1):
        chunks.extend(chunk_page(text, pno, config.CHUNK_WORDS, config.CHUNK_OVERLAP_WORDS))
    texts = [c["text"] for c in chunks]

    emb_minilm = embed_texts("minilm", texts)
    emb_bge = embed_texts("bge", texts)

    checksum = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    doc = conn.execute(
        """
        INSERT INTO documents (file, title, doc_type, allowed_roles, status,
                               catalog_years, program, responsible_office)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (file) DO UPDATE SET
            title = EXCLUDED.title, doc_type = EXCLUDED.doc_type,
            allowed_roles = EXCLUDED.allowed_roles, status = EXCLUDED.status,
            catalog_years = EXCLUDED.catalog_years, program = EXCLUDED.program,
            responsible_office = EXCLUDED.responsible_office
        RETURNING id
        """,
        (row["file"], row["title"], row.get("doc_type"), row["allowed_roles"], row["status"],
         row["catalog_years"], row["program"], row.get("responsible_office")),
    ).fetchone()
    doc_id = doc["id"]

    ver = conn.execute(
        """INSERT INTO document_versions (document_id, version_label, checksum, page_count)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        (doc_id, row.get("doc_type") or "handbook", checksum, len(pages)),
    ).fetchone()
    version_id = ver["id"]

    conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc_id,))

    rows = []
    for i, c in enumerate(chunks):
        rows.append((
            doc_id, version_id, c["page"], c["chunk_index"], c["text"], c["course_codes"],
            vec_literal(emb_minilm[i]), vec_literal(emb_bge[i]),
            row["allowed_roles"], row["status"], row["program"], row["catalog_years"],
        ))
    sql = """
        INSERT INTO chunks (document_id, version_id, page, chunk_index, text, course_codes,
                            embedding_minilm, embedding_bge, allowed_roles, status,
                            program, catalog_years)
        VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s::vector, %s, %s, %s, %s)
    """
    with conn.cursor() as cur:
        for start in range(0, len(rows), BATCH):
            cur.executemany(sql, rows[start:start + BATCH])

    return {
        "file": row["file"], "pages": len(pages), "chunks": len(chunks),
        "empty_pages": sum(1 for t in cleaned if len(t.split()) < 5),
        "seconds": round(time.perf_counter() - t0, 1),
        "status": row["status"], "allowed_roles": ";".join(row["allowed_roles"]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CampusIQ PoC ingestion")
    ap.add_argument("--manifest", default=str(config.MANIFEST_PATH))
    ap.add_argument("--reset", action="store_true", help="empty documents/chunks before ingesting")
    args = ap.parse_args(argv)

    manifest = Path(args.manifest)
    if not manifest.exists():
        print(f"manifest not found: {manifest}")
        return 2
    manifest_rows = read_manifest(manifest)

    with get_conn() as conn:
        if args.reset:
            conn.execute("TRUNCATE chunks, document_versions, documents RESTART IDENTITY CASCADE")
            print("tables truncated")
        for row in manifest_rows:
            if not (config.PDF_DIR / row["file"]).exists():
                print(f"SKIP {row['file']}: missing in {config.PDF_DIR}")
                continue
            info = ingest_document(conn, row)
            print(
                f"{info['file']}: pages={info['pages']} chunks={info['chunks']} "
                f"empty_pages={info['empty_pages']} status={info['status']} "
                f"roles={info['allowed_roles']} time={info['seconds']}s"
            )
        totals = conn.execute(
            "SELECT count(*) AS chunks, count(DISTINCT document_id) AS docs FROM chunks"
        ).fetchone()
        print(f"TOTAL documents={totals['docs']} chunks={totals['chunks']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
