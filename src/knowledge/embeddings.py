"""LangChain ``Embeddings`` adapter backed by Nebius Token Factory.

The knowledge layer is standardised on LangChain, so the vector store
(:mod:`knowledge.vector_store`) expects a ``langchain_core.embeddings.Embeddings``
object. This adapter is that object: it fulfils LangChain's interface while
delegating the actual work to our Nebius client via the batched
:func:`knowledge.embedder.embed_texts`.

Because the *same* adapter instance is attached to the Chroma collection for both
ingestion and querying, the document and query embeddings are guaranteed to come
from the same model — which is what makes similarity scores meaningful.

Usage
-----
>>> from knowledge.embeddings import NebiusEmbeddings
>>> emb = NebiusEmbeddings()
>>> vecs = emb.embed_documents(["oats", "salmon"])   # ingestion path
>>> qvec = emb.embed_query("high-protein breakfast")  # query path
"""

from __future__ import annotations

from langchain_core.embeddings import Embeddings

from knowledge.embedder import DEFAULT_BATCH_SIZE, default_model_id, embed_texts


class NebiusEmbeddings(Embeddings):
    """Adapt a Nebius embedding model to the LangChain ``Embeddings`` interface.

    Parameters
    ----------
    model_id:
        Nebius embedding model id. Defaults to
        :func:`knowledge.embedder.default_model_id` (``NEBIUS_EMBEDDING_MODEL``
        or ``Qwen/Qwen3-Embedding-8B``).
    batch_size:
        Texts per API request when embedding documents.
    """

    def __init__(
        self, *, model_id: str | None = None, batch_size: int = DEFAULT_BATCH_SIZE
    ) -> None:
        self.model_id = model_id or default_model_id()
        self.batch_size = batch_size

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents (ingestion path)."""
        return embed_texts(
            texts, model_id=self.model_id, batch_size=self.batch_size
        )

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string (retrieval path)."""
        return embed_texts([text], model_id=self.model_id, batch_size=self.batch_size)[0]
