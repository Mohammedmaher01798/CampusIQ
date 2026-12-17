"""Central configuration for the CampusIQ PoC (loaded from poc/.env)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]          # poc/
DATA_DIR = ROOT / "data"
PDF_DIR = DATA_DIR / "pdfs"
MANIFEST_PATH = DATA_DIR / "manifest.csv"
SYNTHETIC_DIR = DATA_DIR / "synthetic"
PRIVATE_DIR = DATA_DIR / "private"
RESULTS_DIR = ROOT / "results"
EVAL_DIR = ROOT / "eval"
WEB_DIR = ROOT / "web"
QUESTIONS_PATH = EVAL_DIR / "questions.jsonl"

load_dotenv(ROOT / ".env", override=False)

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://campusiq:campusiq@localhost:5433/campusiq"
)

# LLM
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "stub").strip().lower()   # "openai" | "stub"
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4.1-mini")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

# Models
EMBED_MODELS = {
    "minilm": "all-MiniLM-L6-v2",          # M-02, 384 dims
    "bge": "BAAI/bge-base-en-v1.5",        # M-03, 768 dims
}
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")

# Retrieval pipeline
TOP_K_VECTOR = 40
TOP_K_FULLTEXT = 40
RRF_K = 60
TOP_K_FUSED = 20
TOP_K_FINAL = 5

# Abstention gate used before generation (cosine similarity of best BGE hit).
# The value is a PoC parameter, tuned on the validation data (see README).
ABSTAIN_MIN_SIM = float(os.getenv("ABSTAIN_MIN_SIM", "0.50"))

# Retrieval configuration used by /ask and the transcript-agnostic answer endpoint.
DEFAULT_ASK_MODE = os.getenv("ASK_MODE", "m04_hybrid_rerank")

# Chunking
CHUNK_WORDS = int(os.getenv("CHUNK_WORDS", "300"))      # ~400 tokens
CHUNK_OVERLAP_WORDS = int(os.getenv("CHUNK_OVERLAP_WORDS", "40"))  # ~50 tokens

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
