"""C-05 cleaning: strip repeated page headers/footers and normalise whitespace."""
from __future__ import annotations

import re
from collections import Counter

_PAGE_NO = re.compile(r"^[\s\-–—]*\d{1,3}[\s\-–—]*$")


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip().lower()


def clean_pages(pages: list[str]) -> list[str]:
    """Remove repeated running headers/footers and page numbers, keep tables as text."""
    n = len(pages)
    # Find lines that repeat at the top or bottom of many pages (running headers/footers).
    counts: Counter[str] = Counter()
    for text in pages:
        lines = [_norm(l) for l in text.splitlines()]
        lines = [l for l in lines if l]
        edge = set(lines[:3] + lines[-3:])
        for l in edge:
            if len(l) >= 6 and not l.isdigit():
                counts[l] += 1
    threshold = max(4, int(0.35 * n))
    boiler = {l for l, c in counts.items() if n >= 8 and c >= threshold}

    cleaned: list[str] = []
    for text in pages:
        # join words hyphenated across a line break -> single word, then drop boilerplate lines
        text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
        raw_lines = text.splitlines()
        keep: list[str] = []
        n_lines = len(raw_lines)
        for i, line in enumerate(raw_lines):
            s = _norm(line)
            near_edge = i < 3 or i >= n_lines - 3
            if near_edge and (s in boiler or _PAGE_NO.match(line.strip())):
                continue
            if _PAGE_NO.match(line.strip()):
                continue
            keep.append(line)
        flat = " ".join(keep)
        flat = re.sub(r"\s+", " ", flat).strip()
        cleaned.append(flat)
    return cleaned
