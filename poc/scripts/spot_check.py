"""Show 10 random chunks with their page so they can be compared by eye against the PDFs
(NFR-P04 sample)."""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import get_conn  # noqa: E402


def main() -> int:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT c.id, c.page, c.text, d.file, d.title
               FROM chunks c JOIN documents d ON d.id = c.document_id ORDER BY c.id"""
        ).fetchall()
    rng = random.Random(7)
    for r in rng.sample(rows, min(10, len(rows))):
        snippet = r["text"][:260].replace("\n", " ")
        print(f"[chunk {r['id']:>3} | {r['file']} p{r['page']}] {snippet}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
