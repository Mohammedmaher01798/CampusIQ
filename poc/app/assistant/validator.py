"""Answer validation: every number must appear in a cited passage (or facts pack),
every citation must refer to a retrieved passage, and a non-empty answer must cite.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(%?)(?![\w])")


def extract_numbers(text: str) -> list[tuple[str, float]]:
    """All numeric literals in text as (raw_token, normalised_value)."""
    out: list[tuple[str, float]] = []
    for m in _NUM_RE.finditer(text or ""):
        raw = m.group(0)
        digits = m.group(1).replace(",", "")
        try:
            value = round(float(digits), 4)
        except ValueError:
            continue
        out.append((raw, value))
    return out


def number_values(text: str) -> set[float]:
    return {v for _, v in extract_numbers(text)}


@dataclass
class ValidationResult:
    ok: bool
    bad_numbers: list[str] = field(default_factory=list)
    bad_citations: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def validate(answer_text: str,
             cited_ids: list[int],
             retrieved_ids: list[int],
             passages_by_id: dict[int, str],
             facts_text: str = "") -> ValidationResult:
    """Check a draft answer before it is shown to the user.

    - Every cited chunk_id must be one of the retrieved passages.
    - Every number in the answer must occur in a cited passage (or in the facts pack).
    - A non-empty answer must carry at least one citation.
    """
    retrieved = set(int(i) for i in retrieved_ids)
    cited = [int(c) for c in cited_ids]
    errors: list[str] = []
    bad_citations = sorted({c for c in cited if c not in retrieved})

    answer_text = (answer_text or "").strip()
    if bad_citations:
        errors.append(f"citation ids not in the retrieved passages: {bad_citations}")
    if answer_text and not cited:
        errors.append("answer has no citation")

    allowed_text = " ".join(passages_by_id.get(c, "") for c in cited if c in retrieved)
    if facts_text:
        allowed_text += " " + facts_text
    allowed_numbers = number_values(allowed_text)
    answer_numbers = extract_numbers(answer_text)
    bad_numbers = sorted({raw for raw, val in answer_numbers if val not in allowed_numbers})
    if bad_numbers:
        errors.append(f"numbers not found in cited passages: {bad_numbers}")

    return ValidationResult(ok=not errors, bad_numbers=bad_numbers,
                            bad_citations=bad_citations, errors=errors)
