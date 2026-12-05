"""Local, free text embeddings, used by the collector (documents) and the agent (questions).

Model: intfloat/multilingual-e5-large via fastembed (ONNX runtime, CPU only).
  - 1024 dimensions  -> matches chunks.embedding vector(1024)
  - reads up to 512 tokens, ~100 languages (FR/NL/EN all fine)
  - ~2.2 GB download, cached in the `models` Docker volume (FASTEMBED_CACHE)
e5 models are trained with prefixes: "passage: " for stored text, "query: " for questions.
Using the wrong (or no) prefix quietly makes search worse.
"""
from __future__ import annotations

import os
from functools import lru_cache

MODEL_NAME = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-large")
DIM = 1024


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding  # imported lazily: loading takes seconds
    return TextEmbedding(MODEL_NAME, cache_dir=os.environ.get("FASTEMBED_CACHE", "/models"))


def embed_passages(texts: list[str], batch_size: int = 8) -> list[list[float]]:
    return [v.tolist() for v in _model().embed([f"passage: {t}" for t in texts], batch_size=batch_size)]


def embed_query(text: str) -> list[float]:
    return next(iter(_model().embed([f"query: {text}"]))).tolist()


def to_pgvector(vec: list[float]) -> str:
    """pgvector accepts the text form '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
