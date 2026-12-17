"""Synthetic transcript fixtures (invented student, courses and grades).

Layout: a single-page text-based PDF (reportlab) with a clear table:
Student/ID/Program header, one block per term (Code | Title | Credits | Grade and a
"Term Credits / Printed Term GPA" line) and a Summary block with
"Printed Total Earned Credits" and "Printed Cumulative GPA".
`build_good_pdf()` prints values computed from the rows; `build_bad_pdf()` prints a
wrong cumulative GPA (computed + 0.08) to exercise mismatch flagging.
"""
from __future__ import annotations

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from .reconcile import compute_metrics, load_scale

SYNTHETIC_STUDENT = {
    "name": "Nour A. Synthetic",
    "id": "202499001",
    "program": "BSc in Computer Science",
    "catalog_year": 2024,
}

DEFAULT_TERMS = [
    {"term": "Fall 2024", "courses": [
        ("CSAI 101", "Introduction to Computer Science", 3, "A"),
        ("MATH 101", "Calculus I", 4, "B+"),
        ("PHYS 101", "General Physics I", 3, "B"),
        ("ENGL 101", "Technical Writing", 2, "A-"),
        ("UNIV 101", "University Seminar", 1, "P"),
    ]},
    {"term": "Spring 2025", "courses": [
        ("CSAI 201", "Data Structures", 3, "A-"),
        ("MATH 201", "Linear Algebra", 3, "B"),
        ("CSAI 102", "Discrete Mathematics", 3, "C+"),
        ("PHYS 201", "General Physics II", 4, "B-"),
    ]},
]

_X_CODE, _X_TITLE, _X_CREDITS, _X_GRADE = 50, 120, 440, 500


def _metrics(terms):
    scale = load_scale()
    rows = [{"term": t["term"],
             "rows": [{"code": c[0], "title": c[1], "credits": c[2], "grade": c[3]} for c in t["courses"]]}
            for t in terms]
    return compute_metrics(rows, scale)


def build_transcript_pdf(terms=None, student=None, *, cumulative_gpa_override: float | None = None,
                         term_gpa_overrides: dict | None = None,
                         earned_credits_override: int | None = None) -> bytes:
    terms = terms or DEFAULT_TERMS
    student = student or SYNTHETIC_STUDENT
    term_gpa_overrides = term_gpa_overrides or {}
    metrics = _metrics(terms)

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    def center(y: float, text: str, font: str, size: float) -> None:
        c.setFont(font, size)
        c.drawCentredString(W / 2, y, text)

    center(800, "ZEWAIL CITY OF SCIENCE, TECHNOLOGY AND INNOVATION", "Helvetica-Bold", 12)
    center(784, "UNIVERSITY OF SCIENCE AND TECHNOLOGY", "Helvetica-Bold", 10.5)
    center(768, "OFFICIAL ACADEMIC TRANSCRIPT", "Helvetica-Bold", 12)
    center(752, "SYNTHETIC SAMPLE - INVENTED STUDENT, COURSES AND GRADES - NOT A REAL RECORD",
           "Helvetica", 7.5)

    c.setFont("Helvetica", 10)
    c.drawString(50, 726, f"Student: {student['name']}")
    c.drawString(330, 726, f"Student ID: {student['id']}")
    c.drawString(50, 710, f"Program: {student['program']}")
    c.drawString(330, 710, f"Catalog Year: {student['catalog_year']}")
    c.line(50, 698, W - 50, 698)

    y = 680.0
    for ti, tm in enumerate(terms):
        m = metrics["terms"][ti]
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(50, y, f"Term: {tm['term']}")
        y -= 16
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(_X_CODE, y, "Code")
        c.drawString(_X_TITLE, y, "Title")
        c.drawRightString(_X_CREDITS, y, "Credits")
        c.drawRightString(_X_GRADE, y, "Grade")
        c.line(50, y - 3, 520, y - 3)
        y -= 14
        c.setFont("Helvetica", 9.5)
        for code, title, credits, grade in tm["courses"]:
            c.drawString(_X_CODE, y, code)
            c.drawString(_X_TITLE, y, title)
            c.drawRightString(_X_CREDITS, y, str(credits))
            c.drawRightString(_X_GRADE, y, grade)
            y -= 13.5
        printed_tg = float(term_gpa_overrides.get(tm["term"], round(m["gpa"] or 0.0, 2)))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(50, y - 2, f"Term Credits: {int(m['credits'])}    Printed Term GPA: {printed_tg:.2f}")
        y -= 34

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Summary")
    y -= 16
    c.setFont("Helvetica", 9.5)
    earned = int(earned_credits_override if earned_credits_override is not None
                 else metrics["earned_credits"])
    cgpa = float(cumulative_gpa_override if cumulative_gpa_override is not None
                 else round(metrics["cumulative_gpa"] or 0.0, 2))
    c.drawString(50, y, f"Printed Total Earned Credits: {earned}")
    y -= 14
    c.drawString(50, y, f"Printed Cumulative GPA: {cgpa:.2f}")

    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 40, "Synthetic test fixture generated for the CampusIQ PoC (Milestone 6). "
                         "Not an official university document.")
    c.showPage()
    c.save()
    return buf.getvalue()


def build_good_pdf() -> bytes:
    """Printed term GPA, cumulative GPA and credits are computed correctly."""
    return build_transcript_pdf()


def bad_cumulative_gpa() -> float:
    m = _metrics(DEFAULT_TERMS)
    return round(round(m["cumulative_gpa"], 2) + 0.08, 2)


def build_bad_pdf() -> bytes:
    """Same rows, but the printed cumulative GPA is wrong by +0.08."""
    return build_transcript_pdf(cumulative_gpa_override=bad_cumulative_gpa())
