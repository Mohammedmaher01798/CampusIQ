"""C-05 extraction: one text string per PDF page (PyMuPDF)."""
from __future__ import annotations

import pymupdf


class NoTextLayerError(RuntimeError):
    """Raised when a PDF has no extractable text (for example a scan)."""


def extract_pages(pdf_path: str) -> list[str]:
    doc = pymupdf.open(pdf_path)
    try:
        pages = [doc[i].get_text("text") for i in range(doc.page_count)]
    finally:
        doc.close()
    if not any(p.strip() for p in pages):
        raise NoTextLayerError("PDF has no extractable text layer")
    return pages
