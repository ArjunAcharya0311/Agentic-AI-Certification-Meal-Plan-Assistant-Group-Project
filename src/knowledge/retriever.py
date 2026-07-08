"""Agent-facing retrieval over the Dietary Guidelines knowledge base.

Query side of the RAG pipeline, built on LangChain. It exposes three things:

* :func:`get_retriever` — a LangChain ``VectorStoreRetriever`` for composing into
  chains / LangGraph.
* :func:`retrieve` / :func:`format_context` — a convenience search returning
  ``Document`` objects, and a formatter that renders them into a citation-tagged
  context block suitable for dropping into a prompt.
* :data:`search_dietary_guidelines` — a LangChain ``@tool`` the LLM can call
  directly (and which slots into a LangGraph ``ToolNode`` when the reasoning loop
  is built).

The underlying :mod:`knowledge.vector_store` collection has a
:class:`~knowledge.embeddings.NebiusEmbeddings` function attached, so query text
is embedded with the same model used at ingestion — callers just pass strings.
"""

from __future__ import annotations

from functools import lru_cache

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.tools import tool

from knowledge.vector_store import get_vectorstore

# Default number of passages to return. "top_k only" — no metadata filters yet.
DEFAULT_K = 5

_CONTEXT_SEPARATOR = "\n\n---\n\n"


@lru_cache(maxsize=1)
def _default_store() -> Chroma:
    """Lazily open the default persistent store once and reuse it."""
    return get_vectorstore()


def get_retriever(*, k: int = DEFAULT_K, vectorstore: Chroma | None = None):
    """Return a LangChain retriever over the knowledge base (top-``k``)."""
    store = vectorstore or _default_store()
    return store.as_retriever(search_kwargs={"k": k})


def retrieve(
    query: str, *, k: int = DEFAULT_K, vectorstore: Chroma | None = None
) -> list[Document]:
    """Return the ``k`` most similar chunks to ``query`` as ``Document`` objects."""
    store = vectorstore or _default_store()
    return store.similarity_search(query, k=k)


def _citation(metadata: dict) -> str:
    """Build a human-readable citation line from a document's metadata."""
    title = metadata.get("doc_title", metadata.get("source", "Unknown source"))
    start, end = metadata.get("page_start", -1), metadata.get("page_end", -1)
    if start and start > 0:
        pages = f"p{start}" if start == end else f"p{start}–{end}"
    else:
        pages = ""
    breadcrumb = metadata.get("breadcrumb", "")
    parts = [title]
    if pages:
        parts.append(pages)
    if breadcrumb:
        parts.append(breadcrumb)
    return " — ".join(parts)


def _clean_excerpt(doc: Document) -> str:
    """Return the chunk text without the embedded breadcrumb prefix, if present."""
    breadcrumb = doc.metadata.get("breadcrumb", "")
    prefix = f"{breadcrumb}\n\n"
    text = doc.page_content
    return text[len(prefix):] if breadcrumb and text.startswith(prefix) else text


def format_context(docs: list[Document]) -> str:
    """Render retrieved documents into a citation-tagged prompt context block."""
    if not docs:
        return "No relevant passages found in the Dietary Guidelines."
    entries = [
        f"[{i}] {_citation(doc.metadata)}\n{_clean_excerpt(doc)}"
        for i, doc in enumerate(docs, 1)
    ]
    return _CONTEXT_SEPARATOR.join(entries)


@tool
def search_dietary_guidelines(query: str, k: int = DEFAULT_K) -> str:
    """Search the official Dietary Guidelines for Americans (2020-2025) knowledge base.

    Use this to ground answers about nutrition, healthy eating patterns, food
    groups, hydration, added sugars, sodium, alcohol, and dietary advice for
    specific life stages (infants, children, pregnancy, older adults) in the
    authoritative U.S. federal guidelines.

    Args:
        query: A natural-language question or topic to look up.
        k: How many passages to return (default 5).

    Returns:
        The most relevant passages, each prefixed with a citation (document,
        page, and section breadcrumb).
    """
    return format_context(retrieve(query, k=k))
