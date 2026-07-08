"""Tests for the agent-facing retrieval module (`src/knowledge/retriever.py`).

Offline: a temp Chroma store populated with ``FakeEmbeddings`` (from conftest)
stands in for the real knowledge base — no NEBIUS_API_KEY, no network.

Run with:  uv run pytest tests/test_retriever.py -v
"""

import sys
from pathlib import Path

import pytest
from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from knowledge import retriever as retriever_mod  # noqa: E402
from knowledge.retriever import (  # noqa: E402
    format_context,
    get_retriever,
    retrieve,
    search_dietary_guidelines,
)
from knowledge.vector_store import add_chunks, get_vectorstore  # noqa: E402


@pytest.fixture()
def populated_store(tmp_path, fake_embeddings, make_chunks):
    store = get_vectorstore(
        embedding=fake_embeddings,
        persist_dir=tmp_path / "chroma",
        name="test_kb",
        reset=True,
    )
    add_chunks(store, make_chunks(4))
    return store


def test_retrieve_returns_documents(populated_store):
    docs = retrieve("hydration and vegetables", k=3, vectorstore=populated_store)
    assert 1 <= len(docs) <= 3
    assert all(isinstance(d, Document) for d in docs)
    assert all("breadcrumb" in d.metadata for d in docs)


def test_get_retriever_respects_k(populated_store):
    retr = get_retriever(k=2, vectorstore=populated_store)
    docs = retr.invoke("hydration")
    assert len(docs) == 2


def test_format_context_includes_citations(populated_store):
    docs = retrieve("hydration", k=2, vectorstore=populated_store)
    ctx = format_context(docs)
    # Numbered entries + citation fields (doc title, page marker, breadcrumb).
    assert "[1]" in ctx
    assert "Dietary Guidelines for Americans 2020-2025" in ctx
    assert "p" in ctx  # page citation like "p2" or "p2–3"
    assert "Chapter › Section" in ctx


def test_format_context_strips_breadcrumb_prefix(populated_store):
    """The excerpt body should not repeat the breadcrumb (it's in the header)."""
    docs = retrieve("hydration", k=1, vectorstore=populated_store)
    ctx = format_context(docs)
    # The raw chunk text is present, but not the doubled "breadcrumb\n\n" prefix.
    assert "about hydration and vegetables" in ctx
    assert "\n\nChapter › Section" not in ctx  # prefix was stripped from the body


def test_format_context_empty():
    assert "No relevant passages" in format_context([])


def test_tool_returns_formatted_string(monkeypatch, populated_store):
    """The @tool uses the default store; point that at our offline store."""
    monkeypatch.setattr(retriever_mod, "_default_store", lambda: populated_store)
    out = search_dietary_guidelines.invoke({"query": "hydration", "k": 2})
    assert isinstance(out, str) and out
    assert "[1]" in out
    assert "Dietary Guidelines for Americans 2020-2025" in out


def test_tool_has_agent_facing_schema():
    """Sanity: the tool exposes a name/description/args the LLM can use."""
    assert search_dietary_guidelines.name == "search_dietary_guidelines"
    assert "Dietary Guidelines" in search_dietary_guidelines.description
    assert "query" in search_dietary_guidelines.args
