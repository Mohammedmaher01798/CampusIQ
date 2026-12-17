"""Write the two synthetic transcript fixtures to data/synthetic/.

synthetic_good.pdf : printed term GPA, cumulative GPA and credits are computed correctly.
synthetic_bad.pdf  : same rows, printed cumulative GPA is wrong by +0.08 (one mismatch to flag).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402
from app.transcript.synthetic import build_bad_pdf, build_good_pdf  # noqa: E402


def main() -> int:
    config.SYNTHETIC_DIR.mkdir(parents=True, exist_ok=True)
    good = config.SYNTHETIC_DIR / "synthetic_good.pdf"
    bad = config.SYNTHETIC_DIR / "synthetic_bad.pdf"
    good.write_bytes(build_good_pdf())
    bad.write_bytes(build_bad_pdf())
    print("wrote", good, good.stat().st_size, "bytes")
    print("wrote", bad, bad.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
