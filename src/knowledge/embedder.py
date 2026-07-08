"""Embed text with a Nebius embedding model, in batches.

Thin wrapper over :func:`agent.nebius_model.create_model` for the knowledge-base
ingestion pipeline. It exists mainly to **batch** requests: the embeddings
endpoint accepts many inputs per call, so sending them in groups (rather than one
HTTP round-trip per chunk) is far faster and easier on rate limits.

The embedding model id defaults to ``NEBIUS_EMBEDDING_MODEL`` from the
environment, falling back to ``Qwen/Qwen3-Embedding-8B`` — the same model must be
used later to embed queries, or similarity scores are meaningless.

Usage
-----
>>> from knowledge.embedder import embed_texts
>>> vectors = embed_texts(["oats and berries", "grilled chicken salad"])
>>> len(vectors), len(vectors[0])
(2, 4096)
"""

from __future__ import annotations

import os

from agent.nebius_model import create_model

DEFAULT_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-8B"
DEFAULT_BATCH_SIZE = 64


def default_model_id() -> str:
    """Embedding model id from ``NEBIUS_EMBEDDING_MODEL`` or the built-in default."""
    return os.environ.get("NEBIUS_EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL


def embed_texts(
    texts: list[str],
    *,
    model_id: str | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[list[float]]:
    """Embed ``texts`` into vectors, one per input, preserving order.

    Parameters
    ----------
    texts:
        Strings to embed. An empty list returns ``[]`` without any API call.
    model_id:
        Nebius embedding model id; defaults to :func:`default_model_id`.
    batch_size:
        Number of texts per API request. Must be positive.

    Returns
    -------
    list[list[float]]
        Embedding vectors aligned 1:1 with ``texts``.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")
    if not texts:
        return []

    model = create_model(model_id or default_model_id())
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        vectors.extend(model.embed(batch))
    return vectors
