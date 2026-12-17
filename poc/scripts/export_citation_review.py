"""Export the citations of the first 20 answered in-corpus questions to
results/citation_review.csv for the two-member citation review (row 2).

Columns: answer_id, question, citation_no, document, page, passage_excerpt, answer,
supporting (left empty; reviewers write yes/no), reviewer.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import config  # noqa: E402


def export_citation_review(answers_path: str | Path, out_path: str | Path, n_answers: int = 20) -> int:
    import json

    with open(answers_path, encoding="utf-8") as fh:
        data = json.load(fh)
    items = data.get("items", data if isinstance(data, list) else [])
    rows = []
    used = 0
    for item in items:
        if item.get("type") != "in_corpus" or item.get("abstained"):
            continue
        citations = item.get("citations") or []
        if not citations:
            continue
        used += 1
        for i, c in enumerate(citations, start=1):
            passage = " ".join((c.get("passage") or "").split())[:400]
            rows.append({
                "answer_id": item.get("id"), "question": item.get("question"),
                "citation_no": i, "document": c.get("document_file"), "page": c.get("page"),
                "passage_excerpt": passage, "answer": item.get("answer", ""),
                "supporting": "", "reviewer": "",
            })
        if used >= n_answers:
            break
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["answer_id", "question", "citation_no", "document", "page",
                                           "passage_excerpt", "answer", "supporting", "reviewer"])
        w.writeheader()
        w.writerows(rows)
    return used


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("answers", nargs="?", default=None)
    ap.add_argument("--out", default=str(config.RESULTS_DIR / "citation_review.csv"))
    args = ap.parse_args(argv)
    answers = args.answers
    if not answers:
        cands = sorted(config.RESULTS_DIR.glob("answers_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not cands:
            print("no answers_*.json in results/ - run bench_answers.py first")
            return 2
        answers = str(cands[0])
    used = export_citation_review(answers, args.out)
    print(f"exported citations from {used} answers -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
