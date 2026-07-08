"""Tests for the LangChain-backed Chroma storage layer (`src/knowledge/vector_store.py`).

Uses the deterministic offline ``FakeEmbeddings`` and a temporary on-disk store
from conftest, so no NEBIUS_API_KEY and no network calls — Chroma runs local.

Run with:  uv run pytest tests/test_vector_store.py -v
"""

import sys
from pathlib import Path

import pytest
from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from knowledge.vector_store import (  # noqa: E402
    add_chunks,
    chunk_id,
    chunk_to_document,
    chunk_to_metadata,
    get_vectorstore,
)


@pytest.fixture()
def store(tmp_path, fake_embeddings):
    """A fresh persistent Chroma store in a temp dir for each test."""
    return get_vectorstore(
        embedding=fake_embeddings,
        persist_dir=tmp_path / "chroma",
        name="test_kb",
        reset=True,
    )


def test_chunk_id_is_deterministic_and_namespaced(make_chunks):
    chunk = make_chunks(1)[0]
    assert chunk_id(chunk) == "Doc-0000"
    assert chunk_id(chunk) == chunk_id(chunk)


def test_chunk_to_metadata_is_scalar_only(make_chunks):
    meta = chunk_to_metadata(make_chunks(1)[0])
    assert meta["page_start"] == 1 and meta["page_end"] == 2
    assert meta["section_title"] == "Section 0"
    assert meta["breadcrumb"] == "Chapter › Section 0"
    assert isinstance(meta["token_count"], int) and meta["token_count"] > 0
    assert all(isinstance(v, (str, int, float, bool)) for v in meta.values())


def test_chunk_to_document_enriches_page_content(make_chunks):
    doc = chunk_to_document(make_chunks(1)[0])
    assert isinstance(doc, Document)
    # page_content is breadcrumb-enriched so the embedding gets section context.
    assert doc.page_content.startswith("Chapter › Section 0\n\n")
    assert "hydration and vegetables" in doc.page_content
    assert doc.metadata["breadcrumb"] == "Chapter › Section 0"


def test_add_chunks_stores_documents_and_metadata(store, make_chunks):
    chunks = make_chunks(3)
    added = add_chunks(store, chunks)
    assert added == 3
    assert store._collection.count() == 3

    got = store.get(ids=["Doc-0001"])
    assert got["metadatas"][0]["breadcrumb"] == "Chapter › Section 1"
    assert got["metadatas"][0]["page_start"] == 2
    assert got["documents"][0].startswith("Chapter › Section 1\n\n")


def test_add_chunks_is_idempotent(store, make_chunks):
    chunks = make_chunks(3)
    add_chunks(store, chunks)
    add_chunks(store, chunks)  # same ids -> overwrite, not duplicate
    assert store._collection.count() == 3


def test_add_chunks_empty_is_noop(store):
    assert add_chunks(store, []) == 0
    assert store._collection.count() == 0


def test_similarity_search_returns_matching_chunk(store, make_chunks):
    chunks = make_chunks(3)
    add_chunks(store, chunks)

    # Query with a chunk's exact stored content -> that chunk ranks first
    # (FakeEmbeddings maps identical text to an identical vector).
    target = chunk_to_document(chunks[2]).page_content
    results = store.similarity_search(target, k=1)
    assert results[0].metadata["chunk_index"] == 2


def test_reset_clears_prior_collection(tmp_path, fake_embeddings, make_chunks):
    kwargs = dict(
        embedding=fake_embeddings, persist_dir=tmp_path / "chroma", name="test_kb"
    )
    store = get_vectorstore(reset=True, **kwargs)
    add_chunks(store, make_chunks(2))
    assert store._collection.count() == 2

    store2 = get_vectorstore(reset=True, **kwargs)
    assert store2._collection.count() == 0
