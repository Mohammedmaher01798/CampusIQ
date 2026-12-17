"""Row 1 (Hit@5 / MRR@5 for all five retrieval configurations) and row 7 (timing:
hybrid retrieval before reranking, reranker alone, exact vector search vs the 150 ms
HNSW threshold), after a warm-up.

Output: results/retrieval_<commit>.json
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as C  # noqa: E402
from app import config  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.ingest.embed import embed_query  # noqa: E402
from app.retrieval.filters import AccessContext  # noqa: E402
from app.retrieval.rerank import rerank  # noqa: E402
from app.retrieval.service import MODE_LABELS, MODES, retrieve  # noqa: E402
from app.retrieval.vector import vector_search  # noqa: E402

HNSW_THRESHOLD_MS = 150.0


def evaluate(questions: list[dict]) -> dict:
    configs: dict[str, dict] = {}
    with get_conn() as conn:
        for mode in MODES:
            per_q = []
            for q in questions:
                ctx = AccessContext(role=q.get("role", "student"))
                rows, _ = retrieve(conn, q["question"], ctx, mode, top_k=config.TOP_K_FINAL)
                hit, rr = C.hits_gold(rows, q)
                per_q.append({"id": q["id"], "hit": bool(hit), "rr": round(rr, 4),
                              "top": [{"chunk_id": r["id"], "file": r["document_file"], "page": r["page"]} for r in rows]})
            n = len(per_q)
            hits = sum(1 for x in per_q if x["hit"])
            rrs = [x["rr"] for x in per_q]
            lo, hi = C.wilson_ci(hits, n)
            mlo, mhi = C.bootstrap_ci(rrs)
            configs[mode] = {
                "label": MODE_LABELS[mode], "n": n, "hits": hits,
                "hit5": round(hits / n, 4) if n else 0.0,
                "hit5_ci95": [round(lo, 4), round(hi, 4)],
                "mrr5": round(sum(rrs) / n, 4) if n else 0.0,
                "mrr5_ci95": [round(mlo, 4), round(mhi, 4)],
                "per_question": per_q,
            }
            print(f"{mode:20s} Hit@5={configs[mode]['hit5']:.3f} CI[{lo:.3f},{hi:.3f}] MRR@5={configs[mode]['mrr5']:.3f} ({hits}/{n})")

        # ---------------- timing (row 7) after a warm-up ----------------
        for q in questions[:3]:                       # warm-up: models, caches, DB buffers
            retrieve(conn, q["question"], AccessContext(role="student"), "m04_hybrid_rerank")
        time.sleep(0.5)

        pre_rerank_ms: list[float] = []
        rerank_ms: list[float] = []
        exact_sql_ms: list[float] = []
        for q in questions:
            ctx = AccessContext(role=q.get("role", "student"))
            # hybrid retrieval before reranking (embed query + vector top-40 + fts top-40 + RRF + fetch)
            _, t = retrieve(conn, q["question"], ctx, "hybrid_rrf", top_k=config.TOP_K_FUSED)
            pre_rerank_ms.append(float(t.get("pre_rerank_ms", t.get("total_ms", 0.0))))
            # reranker alone on the fused top-20 candidates
            cand, _ = retrieve(conn, q["question"], ctx, "hybrid_rrf", top_k=config.TOP_K_FUSED)
            t0 = time.perf_counter()
            rerank(q["question"], cand, top_k=config.TOP_K_FINAL)
            rerank_ms.append((time.perf_counter() - t0) * 1000.0)
            # exact vector search: query embedding + SQL scan over all chunks (no ANN index)
            t0 = time.perf_counter()
            qv = embed_query("bge", q["question"])
            t_emb = (time.perf_counter() - t0) * 1000.0
            t0 = time.perf_counter()
            vector_search(conn, "bge", qv, ctx, k=config.TOP_K_VECTOR)
            sql = (time.perf_counter() - t0) * 1000.0
            exact_sql_ms.append(sql + t_emb)          # embedding + exact SQL query

    timing = {
        "n_questions": len(questions),
        "hybrid_pre_rerank_ms": C.timing_stats(pre_rerank_ms),
        "reranker_ms": C.timing_stats(rerank_ms),
        "exact_vector_search_ms": C.timing_stats(exact_sql_ms),
        "hnsw_threshold_ms": HNSW_THRESHOLD_MS,
        "hnsw_needed": C.percentile(exact_sql_ms, 0.95) > HNSW_THRESHOLD_MS,
        "note": "hybrid_pre_rerank = query embedding (BGE) + vector top-40 SQL + full-text top-40 SQL + RRF + fetch; "
                "reranker timed on the fused top-20; exact_vector_search = query embedding + brute-force SQL (no ANN index).",
    }
    print("timing:", {k: v for k, v in timing.items() if k.endswith("_ms")})

    with get_conn() as conn:
        counts = conn.execute(
            "SELECT count(*) AS chunks, count(DISTINCT document_id) AS docs FROM chunks"
        ).fetchone()
        docs = conn.execute("SELECT file, pages.page_count, pages.n FROM documents d "
                            "JOIN (SELECT document_id, max(v.page_count) AS page_count, count(*) AS n "
                            "FROM document_versions v GROUP BY document_id) pages ON pages.document_id = d.id "
                            "ORDER BY d.file").fetchall()
    return {
        "meta": C.meta(
            corpus={"chunks": counts["chunks"], "documents": counts["docs"],
                    "docs": [{"file": d["file"], "pages": d["page_count"], "chunks": d["n"]} for d in docs]},
            configurations={"modes": MODES, "top_k": config.TOP_K_FINAL,
                            "vector_top": config.TOP_K_VECTOR, "fts_top": config.TOP_K_FULLTEXT,
                            "rrf_k": config.RRF_K, "rerank_top": config.TOP_K_FUSED},
            embed_models=config.EMBED_MODELS, reranker_model=config.RERANKER_MODEL,
            questions_file="eval/questions.jsonl", gold_note="30 in-corpus labelled questions (25 student, 5 faculty)",
        ),
        "configs": configs,
        "timing": timing,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=str(config.QUESTIONS_PATH))
    args = ap.parse_args(argv)
    questions = [q for q in C.load_questions(args.questions) if q.get("type") == "in_corpus"]
    print(f"in-corpus questions: {len(questions)}")
    data = evaluate(questions)
    path = C.save_result("retrieval", data)
    print("saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
