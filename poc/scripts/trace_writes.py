"""Rows 5 and 6: transcript check under a Python audit hook.

For each transcript PDF (the synthetic good copy, the synthetic bad copy, and the
consented real transcript in data/private/ if present):
- runs parse_transcript(pdf_bytes) + reconcile() while a Python audit hook records every
  file write, temp-file creation and logging call;
- searches the database text columns and the repository files/logs for transcript strings;
- reports rows extracted, recomputed vs printed term/cumulative GPA and credits, and the
  flagged mismatches.

Output: results/transcript_<commit>.json
"""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as C  # noqa: E402
from app import config  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.transcript.parser import UnrecognizedLayoutError, parse_transcript  # noqa: E402
from app.transcript.reconcile import load_scale, reconcile  # noqa: E402

DB_TEXT_COLUMNS = [
    ("documents", "title"), ("documents", "doc_type"), ("documents", "responsible_office"),
    ("documents", "file"), ("documents", "program"),
    ("document_versions", "version_label"), ("document_versions", "checksum"),
    ("chunks", "text"), ("chunks", "section_label"), ("chunks", "course_codes"),
    ("chunks", "status"), ("chunks", "program"), ("chunks", "allowed_roles"),
]

_HOOK_INSTALLED = False


def _ensure_hook(state: dict) -> None:
    """Install one process-wide audit hook guarded by state['active']."""
    global _HOOK_INSTALLED

    def hook(event, args):
        if not state.get("active"):
            return
        try:
            if event == "open":
                path, mode, flags = args
                is_write = False
                if isinstance(flags, int) and (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC)):
                    is_write = True
                if isinstance(mode, str) and any(ch in mode for ch in "wax+"):
                    is_write = True
                if is_write:
                    state["events"].append({"event": "open_for_write", "path": str(path)[:200],
                                            "mode": str(mode), "flags": int(flags) if isinstance(flags, int) else None})
            elif event in ("os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink",
                           "shutil.copyfile", "tempfile.mkstemp"):
                state["events"].append({"event": event, "detail": str(args)[:200]})
        except Exception:
            pass

    if not _HOOK_INSTALLED:
        sys.addaudithook(hook)
        _HOOK_INSTALLED = True


def guarded_parse(pdf_path: Path) -> dict:
    data = pdf_path.read_bytes()
    state = {"active": False, "events": []}
    log_calls: list[str] = []
    old_make = logging.Logger.makeRecord

    def patched(self, *a, **k):
        if state.get("active"):
            log_calls.append(str(a[2]) if len(a) > 2 else "log")
        return old_make(self, *a, **k)

    _ensure_hook(state)
    logging.Logger.makeRecord = patched
    state["active"] = True
    t0 = time.perf_counter()
    try:
        parsed = parse_transcript(data)
        result = reconcile(parsed)
    finally:
        parse_ms = (time.perf_counter() - t0) * 1000.0
        state["active"] = False
        logging.Logger.makeRecord = old_make
    return {"parsed": parsed, "reconcile": result, "events": state["events"],
            "log_calls": log_calls, "parse_ms": round(parse_ms, 2), "bytes": len(data)}


def tokens_from_student(student: dict) -> list[str]:
    """Distinctive transcript strings to search for: the student ID and the full name.
    (First names are not used: short words such as 'nour' occur inside ordinary words
    like 'honour' in the handbooks.)"""
    tokens = []
    sid = (student or {}).get("id")
    name = (student or {}).get("name")
    if sid:
        tokens.append(str(sid))
    if name:
        tokens.append(str(name))
    return sorted(set(tokens))


def search_db(tokens: list[str]) -> dict:
    hits: dict[str, int] = {}
    with get_conn() as conn:
        for tok in tokens:
            n = 0
            for table, col in DB_TEXT_COLUMNS:
                try:
                    q = f'SELECT count(*) AS n FROM {table} WHERE {col}::text ILIKE %s'
                    n += int(conn.execute(q, (f"%{tok}%",)).fetchone()["n"])
                except Exception:
                    continue
            hits[tok] = n
    return hits


def search_files(tokens: list[str]) -> list[dict]:
    """Look for transcript strings in repository files and logs (excluding data/ and results/)."""
    matches: list[dict] = []
    skip_dirs = {"data", "results", "__pycache__", ".venv", ".git", ".pytest_cache"}
    # runtime artefacts only (logs, dumps, json/csv): code files define the synthetic fixture
    exts = {".log", ".txt", ".json", ".jsonl", ".csv"}
    for root, dirs, files in os.walk(config.ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fname in files:
            p = Path(root) / fname
            if p.suffix.lower() not in exts:
                continue
            try:
                if p.stat().st_size > 2_000_000:
                    continue
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for tok in tokens:
                if tok in txt:
                    matches.append({"file": str(p.relative_to(config.ROOT)), "token": "***"})
    return matches


def fixture_report(pdf_path: Path, expected_rows: int | None) -> dict:
    run = guarded_parse(pdf_path)
    parsed, rec = run["parsed"], run["reconcile"]
    tokens = tokens_from_student(parsed.get("student", {}))
    db_hits = search_db(tokens) if tokens else {}
    file_hits = search_files(tokens) if tokens else []
    warn_count = len(rec["parse_warnings"])
    return {
        "file": str(pdf_path.relative_to(config.ROOT)).replace("\\", "/"),
        "bytes": run["bytes"],
        "parse_ms": run["parse_ms"],
        "rows_expected": expected_rows if expected_rows is not None else rec["rows_parsed"],
        "rows_parsed": rec["rows_parsed"],
        "terms": rec["terms"],
        "cumulative": rec["cumulative"],
        "earned_credits": rec["earned_credits"],
        "mismatches": rec["mismatches"],
        "mismatch_count": rec["mismatch_count"],
        "flagged": rec["flagged"],
        "ok": rec["ok"],
        "parse_warnings": rec["parse_warnings"],
        "writes_detected": len(run["events"]),
        "write_events": run["events"][:20],
        "log_calls": len(run["log_calls"]),
        "db_matches": sum(db_hits.values()),
        "db_match_breakdown": {("token_%d" % (i + 1)): v for i, v in enumerate(db_hits.values())},
        "file_matches": len(file_hits),
        "file_match_examples": file_hits[:5],
    }


def main() -> int:
    scale = load_scale()
    fixtures: dict[str, dict] = {}
    good = config.SYNTHETIC_DIR / "synthetic_good.pdf"
    bad = config.SYNTHETIC_DIR / "synthetic_bad.pdf"
    if not good.exists() or not bad.exists():
        print("synthetic transcripts missing in data/synthetic - run scripts/make_synthetic_transcripts.py first")
        return 2
    fixtures["synthetic_good"] = fixture_report(good, 9)
    fixtures["synthetic_bad"] = fixture_report(bad, 9)
    real = config.PRIVATE_DIR / "real_transcript.pdf"
    if real.exists():
        fixtures["real"] = fixture_report(real, None)

    good_f, bad_f = fixtures["synthetic_good"], fixtures["synthetic_bad"]
    rows_total = sum(f["rows_parsed"] for f in fixtures.values())
    rows_expected = sum(f["rows_expected"] for f in fixtures.values())
    all_mismatches_flagged = (good_f["mismatch_count"] == 0 and bad_f["flagged"] and bad_f["mismatch_count"] >= 1)
    writes_total = sum(f["writes_detected"] for f in fixtures.values())
    log_total = sum(f["log_calls"] for f in fixtures.values())
    db_total = sum(f["db_matches"] for f in fixtures.values())
    file_total = sum(f["file_matches"] for f in fixtures.values())
    summary = {
        "rows_parsed_total": rows_total,
        "rows_expected_total": rows_expected,
        "rows_extracted_pct": round(100.0 * rows_total / rows_expected, 2) if rows_expected else 0.0,
        "good": {"term_gpas_match": all(t["gpa_match"] for t in good_f["terms"]),
                 "term_credits_match": all(t["credits_match"] for t in good_f["terms"]),
                 "cumulative_match": good_f["cumulative"]["match"],
                 "cumulative_delta": good_f["cumulative"]["gpa_delta"],
                 "earned_credits_match": good_f["earned_credits"]["match"],
                 "earned_credits": good_f["earned_credits"]["computed"]},
        "bad": {"mismatch_count": bad_f["mismatch_count"], "flagged": bad_f["flagged"],
                "mismatches": bad_f["mismatches"]},
        "all_mismatches_flagged": bool(all_mismatches_flagged),
        "writes_detected_total": writes_total,
        "log_calls_total": log_total,
        "db_matches_total": db_total,
        "file_matches_total": file_total,
        "zero_retention_pass": (writes_total == 0 and log_total == 0 and db_total == 0 and file_total == 0),
        "grading_scale_source": {"file": scale["sources"][0]["file"], "table6_page": scale["sources"][0]["page"],
                                 "table7_page": scale["sources"][1]["page"], "repeat_rules_page": scale["sources"][2]["page"]},
    }
    data = {"meta": C.meta(method="Python audit hook around parse_transcript(bytes)+reconcile; DB text-column and "
                                  "repo/log string search; synthetic transcripts are invented records",
                           fixtures=list(fixtures.keys())),
            "fixtures": fixtures, "summary": summary}
    path = C.save_result("transcript", data)
    print({k: v for k, v in summary.items() if k not in ("mismatches", "good", "bad")})
    print("good:", summary["good"])
    print("bad:", summary["bad"])
    print("saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
