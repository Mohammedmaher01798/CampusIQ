"""Build the eight rows of Table 6.2 from results/*.json and results/citation_review.csv.

Reads results/retrieval_<commit>.json, roles_<commit>.json, transcript_<commit>.json,
answers_<commit>.json and citation_review.csv; writes results/table_6_2.md and .csv with
Metric / Check, Target, Achieved, Met? and Evidence (file + commit).

Rows 2, 4 and 8 are marked Pending while only a stub dry run exists (no LLM key) or while
the citation review is not filled in.  Pending is a legitimate status: those numbers are
reported only after the measured OpenAI run and the two-member citation review.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as C  # noqa: E402
from app import config  # noqa: E402

MODE_NAMES = {
    "m01_keyword": "M-01 keyword",
    "m02_vector_minilm": "M-02 vector (MiniLM)",
    "m03_vector_bge": "M-03 vector (BGE)",
    "hybrid_rrf": "Hybrid RRF",
    "m04_hybrid_rerank": "M-04 hybrid + reranker",
}
MODE_ORDER = ["m01_keyword", "m02_vector_minilm", "m03_vector_bge", "hybrid_rrf", "m04_hybrid_rerank"]


def _load(name: str, commit: str):
    """Prefer results/{name}_{commit}.json; otherwise the newest results/{name}_*.json."""
    p = config.RESULTS_DIR / f"{name}_{commit}.json"
    if not p.exists():
        cands = sorted(config.RESULTS_DIR.glob(f"{name}_*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        if not cands:
            return None
        p = cands[0]
    with open(p, encoding="utf-8") as fh:
        data = json.load(fh)
    data["_file"] = p.name
    data["_commit"] = data.get("meta", {}).get("commit", "nogit")
    return data


def ev_of(data, name: str) -> str:
    if not data:
        return f"results/{name}_<commit>.json (not generated yet)"
    return f"results/{data['_file']} (commit {data['_commit']})"


def _review(commit: str) -> dict:
    p = config.RESULTS_DIR / "citation_review.csv"
    out = {"exists": p.exists(), "rows": 0, "reviewed": 0, "supported": 0}
    if not p.exists():
        return out
    with open(p, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    out["rows"] = len(rows)
    rev = sup = 0
    for r in rows:
        v = (r.get("supporting") or "").strip().lower()
        if v in ("yes", "y", "no", "n"):
            rev += 1
            if v in ("yes", "y"):
                sup += 1
    out.update({"reviewed": rev, "supported": sup})
    return out


def build_rows(commit: str) -> list[dict]:
    ret = _load("retrieval", commit)
    roles = _load("roles", commit)
    tr = _load("transcript", commit)
    ans = _load("answers", commit)
    review = _review(commit)
    dry = ans.get("meta", {}).get("dry_run") if ans else None
    ans_dry_note = ans is not None and bool(dry)
    rows = []

    # ---------------- row 1 ----------------
    if ret:
        cfgs = ret["configs"]
        best = max(MODE_ORDER, key=lambda m: (cfgs[m]["hit5"], cfgs[m]["mrr5"]))
        b = cfgs[best]
        all_modes = "; ".join(f"{MODE_NAMES[m]} {cfgs[m]['hit5']:.2f} (MRR@5 {cfgs[m]['mrr5']:.2f})" for m in MODE_ORDER)
        achieved = (f"Best: {MODE_NAMES[best]} Hit@5 = {b['hit5']:.2f} "
                    f"(95% CI {b['hit5_ci95'][0]:.2f}-{b['hit5_ci95'][1]:.2f}); all modes Hit@5: {all_modes}")
        met = "Yes" if b["hit5"] >= 0.80 else "No"
    else:
        achieved, met = "Pending - run scripts/bench_retrieval.py", "Pending"
    rows.append({"metric": "Hit@5, best retrieval mode (30 in-corpus questions)",
                 "target": ">= 0.80 with 95% CI; Hit@5 and MRR@5 for all modes",
                 "achieved": achieved, "met": met, "evidence": ev_of(ret, "retrieval")})

    # ---------------- row 2 ----------------
    if dry is False and review["reviewed"] > 0:
        ratio = review["supported"] / review["reviewed"]
        achieved = (f"{review['supported']}/{review['reviewed']} citations marked supporting = {ratio*100:.1f}% "
                    f"(two-member citation review of the 20 exported answers)")
        met = "Yes" if ratio >= 0.90 else "No"
    elif dry:
        achieved = ("Pending - needs the measured LLM run (OPENAI key) and the two-member review of "
                    f"citation_review.csv (current run is a stub dry run)")
        met = "Pending"
    else:
        achieved = f"Pending - citation_review.csv exists ({review['rows']} citations); reviewers have not filled 'supporting' yet"
        met = "Pending"
    rows.append({"metric": "Citations whose passage, document and page support the claim (20 answers)",
                 "target": ">= 90% of citations",
                 "achieved": achieved, "met": met,
                 "evidence": (f"results/citation_review.csv (commit {ans['_commit']})" if ans
                              else "results/citation_review.csv (not generated yet)")})

    # ---------------- row 3 ----------------
    if roles:
        s = roles["summary"]
        achieved = (f"{s['leaks']} Faculty-only/inactive chunks returned in {s['student_retrievals']} student retrievals "
                    f"({s['questions']} questions x {s['modes']} modes, {s['chunks_examined']} chunks examined; "
                    f"faculty gold hits as Student = {s['faculty_gold_hits_as_student']}); citation links refused: "
                    f"{s['forbidden_citation_403']}/{s['forbidden_citation_checks']} returned 403; "
                    f"allowed citation as Student = 200 ({s['allowed_citation_student_200']}); "
                    f"faculty-only PDF for Student = 403 ({s['faculty_only_document_student_403']})")
        met = "Yes" if s.get("pass") else "No"
    else:
        achieved, met = "Pending - run scripts/check_roles.py", "Pending"
    rows.append({"metric": "Faculty-only or inactive chunks returned for Student queries; links to them refused",
                 "target": "0; all refused",
                 "achieved": achieved, "met": met, "evidence": ev_of(roles, "roles")})

    # ---------------- row 4 ----------------
    if ans and not dry:
        s = ans["summary"]
        achieved = (f"{s['out_of_corpus_abstained']} of {s['out_of_corpus_total']} out-of-corpus questions abstained "
                    f"(in-corpus abstentions: {s['in_corpus_abstained']}/{s['in_corpus_total']})")
        met = "Yes" if s["out_of_corpus_abstained"] >= 4 else "No"
    elif dry:
        achieved = "Pending - needs the measured LLM run (stub dry run recorded, not reportable)"
        met = "Pending"
    else:
        achieved, met = "Pending - run scripts/bench_answers.py with the hosted LLM", "Pending"
    rows.append({"metric": "Abstention on out-of-corpus questions",
                 "target": ">= 4 of 5",
                 "achieved": achieved, "met": met, "evidence": ev_of(ans, "answers")})

    # ---------------- row 5 ----------------
    if tr:
        s = tr["summary"]
        g, b = s["good"], s["bad"]
        bad_txt = ", ".join(f"{m.get('field')}: printed {m.get('printed')} vs computed {m.get('computed')}" for m in b["mismatches"]) or "none"
        achieved = (f"{s['rows_parsed_total']}/{s['rows_expected_total']} rows extracted ({s['rows_extracted_pct']:.0f}%); "
                    f"good copy: term GPAs match={g['term_gpas_match']}, cumulative GPA match={g['cumulative_match']} "
                    f"(delta {g['cumulative_delta']}), credits match={g['earned_credits_match']} ({g['earned_credits']:.0f}); "
                    f"bad copy: {b['mismatch_count']} mismatch flagged ({bad_txt})")
        ok = (s["rows_extracted_pct"] == 100.0 and g["term_gpas_match"] and g["cumulative_match"]
              and g["earned_credits_match"] and b["flagged"] and b["mismatch_count"] >= 1 and s["all_mismatches_flagged"])
        met = "Yes" if ok else "Partly"
    else:
        achieved, met = "Pending - run scripts/trace_writes.py", "Pending"
    rows.append({"metric": "Transcript rows extracted; recomputed term and cumulative GPA and credits vs printed",
                 "target": "100%; GPA within 0.01, credits equal; mismatches flagged",
                 "achieved": achieved, "met": met, "evidence": ev_of(tr, "transcript")})

    # ---------------- row 6 ----------------
    if tr:
        s = tr["summary"]
        achieved = (f"{s['writes_detected_total']} write events, {s['log_calls_total']} log calls, "
                    f"{s['db_matches_total']} database matches, {s['file_matches_total']} file/log matches "
                    f"({len(tr['fixtures'])} transcripts parsed in memory under a Python audit hook)")
        met = "Yes" if s["zero_retention_pass"] else "No"
    else:
        achieved, met = "Pending - run scripts/trace_writes.py", "Pending"
    rows.append({"metric": "Transcript copies or content written to disk (incl. temporary files), storage, database or logs",
                 "target": "None",
                 "achieved": achieved, "met": met, "evidence": ev_of(tr, "transcript")})

    # ---------------- row 7 ----------------
    if ret:
        t = ret["timing"]
        pre, rer, ex = t["hybrid_pre_rerank_ms"], t["reranker_ms"], t["exact_vector_search_ms"]
        achieved = (f"hybrid before reranking p95 = {pre['p95']:.0f} ms (mean {pre['mean']:.0f} ms, n={pre['n']}); "
                    f"reranker alone mean {rer['mean']:.0f} ms (p95 {rer['p95']:.0f} ms); "
                    f"exact vector search (embedding + SQL) mean {ex['mean']:.0f} ms / p95 {ex['p95']:.0f} ms "
                    f"vs 150 ms HNSW threshold ({'HNSW not needed' if not t['hnsw_needed'] else 'HNSW needed'})")
        met = "Yes" if pre["p95"] < 300 else "No"
    else:
        achieved, met = "Pending - run scripts/bench_retrieval.py", "Pending"
    rows.append({"metric": "Hybrid retrieval time before reranking, 95th percentile",
                 "target": "< 300 ms",
                 "achieved": achieved, "met": met, "evidence": ev_of(ret, "retrieval")})

    # ---------------- row 8 ----------------
    if ans and not dry:
        s = ans["summary"]
        lat, ttft = s["latency_ms"], s["ttft_ms"]
        achieved = (f"mean {lat['mean']:.0f} ms, p95 {lat['p95']:.0f} ms over {s['n_answered']} questions "
                    f"(backend receipt to validated answer, including regeneration); "
                    f"time to first token mean {ttft['mean']:.0f} ms; regeneration rate {s['regeneration_rate']*100:.1f}%")
        met = "Yes" if (lat["mean"] < 3000 and lat["p95"] < 5000) else "No"
    elif dry:
        achieved = "Pending - needs the measured LLM run (stub dry run recorded, not reportable)"
        met = "Pending"
    else:
        achieved, met = "Pending - run scripts/bench_answers.py with the hosted LLM", "Pending"
    rows.append({"metric": "Policy answer time over 50 questions (backend receipt to validated answer)",
                 "target": "Mean < 3 s; 95% < 5 s",
                 "achieved": achieved, "met": met, "evidence": ev_of(ans, "answers")})
    return rows


def write_outputs(rows: list[dict], commit: str) -> tuple[Path, Path]:
    md = config.RESULTS_DIR / "table_6_2.md"
    cs = config.RESULTS_DIR / "table_6_2.csv"
    lines = ["### Table 6.2 - PoC results (generated by scripts/make_table62.py)", "",
             "| Metric / Check | Target | Achieved | Met? (Yes / Partly / No) | Evidence (file + commit) |",
             "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['metric']} | {r['target']} | {r['achieved']} | {r['met']} | {r['evidence']} |")
    lines.append("")
    lines.append("Each results file is tagged with the git commit recorded in its meta block. "
                 "Rows marked Pending require the measured LLM run and/or the citation review.")
    md.write_text("\n".join(lines), encoding="utf-8")
    with open(cs, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["metric", "target", "achieved", "met", "evidence"])
        w.writeheader()
        w.writerows(rows)
    return md, cs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", default=None)
    args = ap.parse_args(argv)
    commit = args.commit or C.git_commit()
    rows = build_rows(commit)
    md, cs = write_outputs(rows, commit)
    print(md.read_text(encoding="utf-8"))
    print("written:", md, "and", cs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
