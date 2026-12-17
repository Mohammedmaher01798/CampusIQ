from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from app.transcript.parser import UnrecognizedLayoutError, parse_transcript
from app.transcript.reconcile import reconcile
from app.transcript.synthetic import bad_cumulative_gpa, build_bad_pdf, build_good_pdf


def _other_pdf() -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, "Some other institutional document that is not a transcript.")
    c.showPage()
    c.save()
    return buf.getvalue()


def test_good_transcript_parses_and_reconciles():
    parsed = parse_transcript(build_good_pdf())
    assert parsed["student"]["id"] == "202499001"
    assert parsed["student"]["program"] == "BSc in Computer Science"
    assert len(parsed["rows"]) == 9
    assert parsed["rows"][0] == {"term": "Fall 2024", "code": "CSAI 101",
                                 "title": "Introduction to Computer Science", "credits": 3, "grade": "A"}
    rec = reconcile(parsed)
    assert rec["flagged"] is False and rec["mismatch_count"] == 0 and rec["ok"] is True
    assert rec["cumulative"]["printed_gpa"] == 3.17
    assert rec["cumulative"]["computed_gpa"] == pytest.approx(3.1733, abs=5e-4)
    assert rec["cumulative"]["match"] is True
    assert rec["earned_credits"]["computed"] == 26 and rec["earned_credits"]["match"] is True
    # the Pass (P) grade is excluded from the GPA but its credit is earned
    assert [t["gpa_credits"] for t in rec["terms"]] == [12.0, 13.0]
    assert len(rec["terms"]) == 2 and all(t["gpa_match"] and t["credits_match"] for t in rec["terms"])


def test_bad_transcript_flags_the_wrong_cumulative_gpa():
    parsed = parse_transcript(build_bad_pdf())
    rec = reconcile(parsed)
    assert rec["flagged"] is True and rec["mismatch_count"] == 1
    mismatch = rec["mismatches"][0]
    assert mismatch["field"] == "printed_cumulative_gpa"
    assert mismatch["printed"] == bad_cumulative_gpa()
    assert rec["cumulative"]["match"] is False
    assert rec["cumulative"]["computed_gpa"] == pytest.approx(3.1733, abs=5e-4)
    assert all(t["gpa_match"] for t in rec["terms"])       # term GPAs are still correct
    assert rec["earned_credits"]["match"] is True


def test_unknown_layout_is_rejected():
    with pytest.raises(UnrecognizedLayoutError):
        parse_transcript(_other_pdf())


def test_non_pdf_bytes_are_rejected():
    with pytest.raises(UnrecognizedLayoutError):
        parse_transcript(b"this is not a pdf")
