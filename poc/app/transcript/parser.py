"""C-04 transcript parser: deterministic template rules, bytes in -> rows out.

The raw PDF bytes are parsed in memory with PyMuPDF (never written to disk, no
temporary files, no UploadFile). An unrecognised layout or image-only PDF raises
UnrecognizedLayoutError and the caller offers manual entry.
"""
from __future__ import annotations

import re

import pymupdf

EXPECTED_MARKERS = ("ZEWAIL CITY", "OFFICIAL ACADEMIC TRANSCRIPT")

_CODE_RE = re.compile(r"^[A-Z]{2,5}\s?\d{3}$")
_GRADE_RE = re.compile(r"^(A-?|B[+-]?|C[+-]?|F|P|I|IP|W|WP|WF)$")

# Column x-boundaries (points) of the transcript template table.
_COL_CODE_END = 110
_COL_TITLE_END = 390
_COL_CREDITS_END = 450


class UnrecognizedLayoutError(ValueError):
    """The PDF is not a transcript in the supported template layout."""


def _page_lines(page) -> list[tuple[float, list]]:
    """Group words on the same baseline (within 3 pt) and sort them by x."""
    words = page.get_text("words")
    if not words:
        return []
    words = sorted(words, key=lambda w: (w[1], w[0]))
    lines: list[tuple[float, list]] = []
    cur: list = []
    cy = None
    for w in words:
        if cy is None or abs(w[1] - cy) <= 3.0:
            cur.append(w)
            cy = w[1] if cy is None else cy
        else:
            lines.append((cy, cur))
            cur = [w]
            cy = w[1]
    if cur:
        lines.append((cy, cur))
    return [(y, sorted(ws, key=lambda w: w[0])) for y, ws in lines]


def parse_transcript(pdf_bytes: bytes) -> dict:
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF"):
        raise UnrecognizedLayoutError("not a PDF file")
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # corrupted PDF
        raise UnrecognizedLayoutError(f"cannot open PDF: {exc}") from exc

    try:
        if doc.page_count < 1:
            raise UnrecognizedLayoutError("empty PDF")
        first_text = " ".join(doc[0].get_text("text").split()).upper()
        if not all(marker in first_text for marker in EXPECTED_MARKERS):
            raise UnrecognizedLayoutError("not a Zewail City official transcript layout")

        student = {"name": None, "id": None, "program": None, "catalog_year": None}
        rows: list[dict] = []
        printed_terms: list[dict] = []
        current: dict | None = None
        warnings: list[str] = []
        printed_total_earned = None
        printed_cgpa = None

        for pno in range(doc.page_count):
            for _y, ws in _page_lines(doc[pno]):
                flat = re.sub(r"\s+", " ", " ".join(w[4] for w in ws)).strip()
                if not flat:
                    continue

                m = re.search(r"Student:\s*(.*?)\s+Student ID:\s*(\S+)", flat)
                if m and student["name"] is None:
                    student["name"], student["id"] = m.group(1).strip(), m.group(2).strip()
                    continue
                m = re.search(r"Program:\s*(.*?)\s+Catalog Year:\s*(\d{4})", flat)
                if m and student["program"] is None:
                    student["program"], student["catalog_year"] = m.group(1).strip(), int(m.group(2))
                    continue

                m = re.search(r"Term Credits:\s*(\d+)\s+Printed Term GPA:\s*([0-9]+(?:\.[0-9]+)?)", flat)
                if m:
                    if current is None:
                        warnings.append(f"term summary without a term header: {flat[:60]}")
                    else:
                        current["credits"] = int(m.group(1))
                        current["term_gpa"] = float(m.group(2))
                    continue

                m = re.match(r"^Term:\s*(.+)$", flat)
                if m:
                    current = {"term": m.group(1).strip(), "credits": None, "term_gpa": None}
                    printed_terms.append(current)
                    continue

                m = re.search(r"Printed Total Earned Credits:\s*(\d+)", flat)
                if m:
                    printed_total_earned = int(m.group(1))
                    continue

                m = re.search(r"Printed Cumulative GPA:\s*([0-9]+(?:\.[0-9]+)?)", flat)
                if m:
                    printed_cgpa = float(m.group(1))
                    continue

                # course rows are recognised by column position
                col0 = " ".join(w[4] for w in ws if w[0] < _COL_CODE_END).strip()
                if not _CODE_RE.match(col0):
                    continue                      # headings, summary labels, notes
                title = " ".join(w[4] for w in ws if _COL_CODE_END <= w[0] < _COL_TITLE_END).strip()
                cr_words = [w[4] for w in ws if _COL_TITLE_END <= w[0] < _COL_CREDITS_END]
                gr_words = [w[4] for w in ws if w[0] >= _COL_CREDITS_END]
                try:
                    credits = int(float(cr_words[0]))
                except (IndexError, ValueError):
                    credits = None
                grade = gr_words[0].upper() if gr_words else ""
                if current is None or credits is None or not _GRADE_RE.match(grade):
                    warnings.append(f"unparsed course row: {flat[:80]}")
                    continue
                rows.append({"term": current["term"], "code": col0, "title": title,
                             "credits": credits, "grade": grade})

        if not rows:
            raise UnrecognizedLayoutError("no transcript rows recognised in this layout")
        return {
            "student": student,
            "rows": rows,
            "printed_terms": printed_terms,
            "printed_total_earned_credits": printed_total_earned,
            "printed_cumulative_gpa": printed_cgpa,
            "parse_warnings": warnings,
        }
    finally:
        doc.close()
