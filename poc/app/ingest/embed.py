"""Embedding models (M-02 MiniLM 384, M-03 BGE 768), loaded lazily on CPU."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from .. import config

DIMS = {"minilm": 384, "bge": 768}


@lru_cache(maxsize=4)
def get_model(kind: str):
    from sentence_transformers import SentenceTransformer

    name = config.EMBED_MODELS[kind]
    model = SentenceTransformer(name, device="cpu")
    return model


def embed_texts(kind: str, texts: list[str], batch_size: int = 32) -> np.ndarray:
    model = get_model(kind)
    arr = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return np.asarray(arr, dtype=np.float32)


def embed_query(kind: str, query: str) -> list[float]:
    model = get_model(kind)
    v = model.encode([query], normalize_embeddings=True, show_progress_bar=False,
                     convert_to_numpy=True)[0]
    return np.asarray(v, dtype=np.float32)


def vec_literal(vec) -> str:
    """pgvector text literal for a Python list / numpy array."""
    return "[" + ",".join(f"{float(x):.7f}" for x in vec) + "]"
