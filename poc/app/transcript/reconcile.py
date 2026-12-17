"""C-04 reconciliation: recompute term/cumulative GPA and credits from the parsed rows
with the handbook grading scale, and compare them with the values printed on the transcript.
"""
from __future__ import annotations

import json
from pathlib import Path

GRADING_SCALE_PATH = Path(__file__).with_name("grading_scale.json")


def load_scale(path: str | Path | None = None) -> dict:
    with open(path or GRADING_SCALE_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def compute_metrics(terms: list[dict], scale: dict) -> dict:
    """terms: [{"term": name, "rows": [{"code","title","credits","grade"}, ...]}, ...]"""
    grades = {k.upper(): float(v) for k, v in scale["grades"].items()}
    excluded = {g.upper() for g in scale["excluded_from_gpa"]}
    pass_grades = {g.upper() for g in scale.get("pass_grades", [])}

    out_terms: list[dict] = []
    warnings: list[str] = []
    cum_quality = 0.0
    cum_gpa_credits = 0.0
    earned_total = 0.0
    for t in terms:
        credits_total = 0.0
        gpa_credits = 0.0
        quality = 0.0
        earned = 0.0
        for row in t.get("rows", []):
            g = str(row.get("grade") or "").strip().upper()
            cr = float(row.get("credits") or 0)
            credits_total += cr
            if g in grades:
                gpa_credits += cr
                quality += cr * grades[g]
                if grades[g] > 0:
                    earned += cr
            elif g in excluded:
                if g in pass_grades:          # 'P' carries earned credit but no quality points
                    earned += cr
            else:
                warnings.append(f"unknown grade '{row.get('grade')}' for {row.get('code')}")
        term_gpa = round(quality / gpa_credits, 6) if gpa_credits > 0 else None
        out_terms.append({
            "term": t.get("term"),
            "credits": round(credits_total, 2),
            "gpa_credits": round(gpa_credits, 2),
            "quality_points": round(quality, 4),
            "gpa": term_gpa,
            "earned_credits": round(earned, 2),
        })
        cum_quality += quality
        cum_gpa_credits += gpa_credits
        earned_total += earned
    cgpa = round(cum_quality / cum_gpa_credits, 6) if cum_gpa_credits > 0 else None
    return {
        "terms": out_terms,
        "cumulative_gpa": cgpa,
        "cumulative_quality_points": round(cum_quality, 4),
        "cumulative_gpa_credits": round(cum_gpa_credits, 2),
        "earned_credits": round(earned_total, 2),
        "total_credits": round(sum(t["credits"] for t in out_terms), 2),
        "warnings": warnings,
    }


def _close(a, b, tol: float = 0.01) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol + 1e-9


def reconcile(parsed: dict, scale: dict | None = None, gpa_tol: float = 0.01) -> dict:
    """Compare printed values on the transcript with values recomputed from the rows."""
    scale = scale or load_scale()
    rows = [dict(r) for r in parsed.get("rows", [])]
    terms: list[dict] = []
    by_term: dict[str, dict] = {}
    printed_order = parsed.get("printed_terms") or parsed.get("terms") or []
    for r in printed_order:                     # keep printed term order
        entry = by_term.setdefault(r["term"], {"term": r["term"], "rows": []})
        terms.append(entry)
    for r in rows:                              # a term with rows but no printed header
        if r.get("term") is not None and r["term"] not in by_term:
            entry = by_term.setdefault(r["term"], {"term": r["term"], "rows": []})
            terms.append(entry)
    stray_rows = []
    for r in rows:
        if r.get("term") in by_term:
            by_term[r["term"]]["rows"].append(r)
        else:
            stray_rows.append(r)

    computed = compute_metrics(terms, scale)
    mismatches: list[dict] = []
    warnings: list[str] = list(computed["warnings"]) + list(parsed.get("parse_warnings", []))
    if stray_rows:
        warnings.extend(f"row outside any term: {r.get('code')}" for r in stray_rows)

    term_results: list[dict] = []
    printed_terms = {t["term"]: t for t in parsed.get("printed_terms", [])}
    for comp in computed["terms"]:
        pr = printed_terms.get(comp["term"], {})
        p_gpa, p_cr = pr.get("term_gpa"), pr.get("credits")
        gpa_match = _close(p_gpa, comp["gpa"], gpa_tol)
        cr_match = (p_cr is None) or (abs(float(p_cr) - comp["credits"]) < 1e-9)
        if not gpa_match:
            mismatches.append({"scope": "term", "term": comp["term"], "field": "printed_term_gpa",
                               "printed": p_gpa, "computed": round(comp["gpa"], 4) if comp["gpa"] is not None else None})
        if not cr_match:
            mismatches.append({"scope": "term", "term": comp["term"], "field": "printed_term_credits",
                               "printed": p_cr, "computed": comp["credits"]})
        term_results.append({
            **comp,
            "printed_term_gpa": p_gpa,
            "printed_credits": p_cr,
            "gpa_match": bool(gpa_match),
            "credits_match": bool(cr_match),
            "gpa_delta": round(comp["gpa"] - float(p_gpa), 4) if (comp["gpa"] is not None and p_gpa is not None) else None,
        })

    p_cgpa = parsed.get("printed_cumulative_gpa")
    cum_match = _close(p_cgpa, computed["cumulative_gpa"], gpa_tol)
    if not cum_match:
        mismatches.append({"scope": "cumulative", "field": "printed_cumulative_gpa",
                           "printed": p_cgpa,
                           "computed": round(computed["cumulative_gpa"], 4) if computed["cumulative_gpa"] is not None else None})

    p_earned = parsed.get("printed_total_earned_credits")
    earned_match = (p_earned is None) or (abs(float(p_earned) - computed["earned_credits"]) < 1e-9)
    if not earned_match:
        mismatches.append({"scope": "cumulative", "field": "printed_total_earned_credits",
                           "printed": p_earned, "computed": computed["earned_credits"]})

    return {
        "rows_expected": len(rows),
        "rows_parsed": len(rows),
        "parse_warnings": warnings,
        "terms": term_results,
        "cumulative": {
            "printed_gpa": p_cgpa,
            "computed_gpa": round(computed["cumulative_gpa"], 4) if computed["cumulative_gpa"] is not None else None,
            "match": bool(cum_match),
            "gpa_delta": round(computed["cumulative_gpa"] - float(p_cgpa), 4) if (computed["cumulative_gpa"] is not None and p_cgpa is not None) else None,
        },
        "earned_credits": {
            "printed": p_earned,
            "computed": computed["earned_credits"],
            "match": bool(earned_match),
        },
        "mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "flagged": bool(mismatches),
        "ok": (len(mismatches) == 0 and len(warnings) == 0),
        "student": parsed.get("student", {}),
    }
