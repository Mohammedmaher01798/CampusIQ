"""Rows 2 (export only), 4 and 8: answer benchmark.

Runs all 50 questions through POST /ask (in-process TestClient, no network hop) and records:
- mean / p95 latency from backend receipt to the complete, validated answer (timings.total_ms);
- time to first streamed token (timings.ttft_ms) and the regeneration rate;
- abstentions on the 5 out-of-corpus questions (row 4);
- the first 20 answered in-corpus questions' citations -> results/citation_review.csv (row 2 export).

With LLM_PROVIDER=stub the run is a DRY RUN for wiring only (no reportable numbers);
the measured run uses LLM_PROVIDER=openai with the key in poc/.env.
Output: results/answers_<commit>.json
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as C  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.api.main import app  # noqa: E402
from app.llm.client import provider_info  # noqa: E402
from scripts.export_citation_review import export_citation_review  # noqa: E402


def main() -> int:
    questions = C.load_questions()
    info = provider_info()
    client = TestClient(app)
    # Warm-up (models, reranker, DB buffers, provider connection) - not recorded.
    for _ in range(2):
        client.post("/ask", json={"question": questions[0]["question"], "role": questions[0].get("role", "student")})
    items = []
    latencies, ttfts, walls = [], [], []
    for q in questions:
        payload = {"question": q["question"], "role": q.get("role", "student")}
        resp = client.post("/ask", json=payload)
        if resp.status_code != 200:
            items.append({"id": q["id"], "type": q["type"], "role": payload["role"], "question": q["question"],
                          "error": f"HTTP {resp.status_code}: {resp.text[:200]}"})
            continue
        d = resp.json()
        t = d.get("timings", {})
        latencies.append(float(t.get("total_ms", 0.0)))
        if t.get("ttft_ms") is not None:
            ttfts.append(float(t["ttft_ms"]))
        walls.append(float(d.get("wall_ms", 0.0)))
        items.append({
            "id": q["id"], "type": q["type"], "role": payload["role"], "question": q["question"],
            "answer": d.get("answer"), "abstained": d.get("abstained"),
            "validation_status": d.get("validation_status"), "validation_attempts": d.get("validation_attempts"),
            "regenerated": d.get("regenerated"), "best_semantic_sim": d.get("best_semantic_sim"),
            "retrieved_ids": d.get("retrieved_ids"),
            "citations": [{"chunk_id": c["chunk_id"], "document": c.get("document_file"), "document_title": c.get("document_title"),
                           "page": c.get("page"), "passage": c.get("passage")} for c in d.get("citations", [])],
            "timings": t, "provider": d.get("provider"), "model": d.get("model"), "errors": d.get("errors", []),
        })
        print(f"{q['id']} [{q['type']:13s}] abstain={str(d.get('abstained')):5s} status={d.get('validation_status'):16s} "
              f"total={t.get('total_ms', 0):8.1f} ms  cites={len(d.get('citations', []))}")

    out = [x for x in items if x.get("type") == "out_of_corpus"]
    in_corpus = [x for x in items if x.get("type") == "in_corpus"]
    timing = [x for x in items if x.get("type") == "timing"]
    answered = [x for x in items if "timings" in x]
    out_abstained = sum(1 for x in out if x.get("abstained"))
    summary = {
        "n_questions": len(questions),
        "n_answered": len(answered),
        "latency_ms": C.timing_stats(latencies),
        "ttft_ms": C.timing_stats(ttfts),
        "wall_ms": C.timing_stats(walls),
        "regeneration_rate": round(sum(1 for x in answered if x.get("regenerated")) / max(1, len(answered)), 4),
        "regenerations": sum(1 for x in answered if x.get("regenerated")),
        "status_counts": dict(Counter(x.get("validation_status") for x in answered)),
        "out_of_corpus_abstained": out_abstained,
        "out_of_corpus_total": len(out),
        "in_corpus_abstained": sum(1 for x in in_corpus if x.get("abstained")),
        "in_corpus_total": len(in_corpus),
        "timing_questions_abstained": sum(1 for x in timing if x.get("abstained")),
        "dry_run": bool(info["dry_run"]),
    }
    data = {
        "meta": C.meta(provider=info["provider"], model=info["model"], dry_run=info["dry_run"],
                       questions_file="eval/questions.jsonl", endpoint="POST /ask (in-process TestClient)",
                       latency_definition="backend receipt -> complete validated answer, including any regeneration (timings.total_ms)",
                       note=("DRY RUN with the stub LLM - wiring check only, NOT reportable numbers"
                             if info["dry_run"] else "measured run with hosted LLM")),
        "summary": summary,
        "items": items,
    }
    path = C.save_result("answers", data)
    review_path = config.RESULTS_DIR / "citation_review.csv"
    used = export_citation_review(path, review_path) if not info["dry_run"] else 0
    print("summary:", {k: v for k, v in summary.items()})
    print(f"saved {path} | citation review rows: {used} -> {review_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
