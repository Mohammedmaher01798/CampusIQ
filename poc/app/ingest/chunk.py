"""C-05 chunking: ~400-token chunks (~300 words), ~50-token overlap (~40 words),
never crossing a page boundary, so every chunk maps to exactly one page."""
from __future__ import annotations

import re

_COURSE = re.compile(r"\b[A-Z]{2,5}\s?\d{3}[A-Z]?\b")


def chunk_page(text: str, page: int, chunk_words: int, overlap_words: int) -> list[dict]:
    words = text.split()
    if not words:
        return []
    step = max(1, chunk_words - overlap_words)
    chunks: list[dict] = []
    start = 0
    idx = 0
    while start < len(words):
        piece = words[start:start + chunk_words]
        if len(piece) < 15 and chunks:      # merge a tiny tail into the previous chunk
            prev = chunks[-1]
            prev["text"] = prev["text"] + " " + " ".join(piece)
            break
        body = " ".join(piece)
        codes = sorted(set(m.group(0) for m in _COURSE.finditer(body)))
        chunks.append({
            "page": page,
            "chunk_index": idx,
            "text": body,
            "course_codes": codes,
        })
        idx += 1
        if start + chunk_words >= len(words):
            break
        start += step
    return chunks
