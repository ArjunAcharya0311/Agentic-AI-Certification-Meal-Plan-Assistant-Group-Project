"""Shared test fixtures for the knowledge-layer tests.

Provides an offline, deterministic ``Embeddings`` implementation and a ``Chunk``
factory so the LangChain vector-store and retriever tests need no NEBIUS_API_KEY
and make no network calls.
"""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from langchain_core.embeddings import Embeddings  # noqa: E402

from knowledge.pdf_loader import Chunk  # noqa: E402


class FakeEmbeddings(Embeddings):
    """Deterministic, offline embeddings: identical text → identical vector."""

    dim = 16

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [b / 255.0 for b in digest[: self.dim]]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


@pytest.fixture()
def fake_embeddings() -> FakeEmbeddings:
    return FakeEmbeddings()


@pytest.fixture()
def make_chunks():
    """Factory: build a list of `n` Chunks with distinct, realistic-ish content."""

    def _make(n: int = 3, source: str = "/x/Doc.pdf") -> list[Chunk]:
        return [
            Chunk(
                text=f"chunk number {i} about hydration and vegetables",
                index=i,
                source=source,
                pages=(i + 1, i + 2),
                section_title=f"Section {i}",
                breadcrumb=f"Chapter › Section {i}",
            )
            for i in range(n)
        ]

    return _make
