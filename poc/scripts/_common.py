"""Shared helpers for the PoC scripts (git tag, result files, statistics)."""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import platform
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402


def git_commit() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT),
                                      stderr=subprocess.DEVNULL)
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(ROOT),
                                        stderr=subprocess.DEVNULL).decode().strip()
        return out.decode().strip() + ("-dirty" if dirty else "")
    except Exception:
        return "nogit"


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def hardware() -> dict:
    return {
        "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpus": os.cpu_count(),
        "platform": platform.platform(),
        "machine": platform.machine(),
    }


def meta(commit: str | None = None, **extra) -> dict:
    base = {"commit": commit or git_commit(), "timestamp": now_iso(), "hardware": hardware()}
    base.update(extra)
    return base


def save_result(name: str, data: dict) -> Path:
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    commit = data.get("meta", {}).get("commit", "nogit")
    path = config.RESULTS_DIR / f"{name}_{commit}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    return path


def load_questions(path: str | Path | None = None) -> list[dict]:
    p = Path(path) if path else config.QUESTIONS_PATH
    with open(p, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def norm_text(s: str) -> str:
    return " ".join((s or "").split()).lower()


def chunk_matches_gold(chunk: dict, gold: dict) -> bool:
    """A retrieved chunk matches a gold passage if it is from the same document and page
    and contains the quoted support text."""
    if chunk.get("document_file") != gold.get("file"):
        return False
    if int(chunk.get("page", -1)) != int(gold.get("page", -2)):
        return False
    return norm_text(gold.get("quote", "")) in norm_text(chunk.get("text", ""))


def hits_gold(rows: list[dict], question: dict) -> tuple[bool, float]:
    """Return (hit at any rank in rows, reciprocal rank of the first matching chunk)."""
    golds = question.get("gold") or []
    for rank, chunk in enumerate(rows, start=1):
        if any(chunk_matches_gold(chunk, g) for g in golds):
            return True, 1.0 / rank
    return False, 0.0


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap_ci(values: list[float], n_boot: int = 1000, seed: int = 42) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        means.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    return (means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1])


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = (len(s) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def timing_stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0}
    return {
        "n": len(values),
        "mean": round(sum(values) / len(values), 2),
        "p50": round(percentile(values, 0.50), 2),
        "p95": round(percentile(values, 0.95), 2),
        "max": round(max(values), 2),
    }
