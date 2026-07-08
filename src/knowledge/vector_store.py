"""Persist knowledge-base chunks in a Chroma vector store (via LangChain).

Storage layer of the ingestion pipeline. Chunks
(:class:`~knowledge.pdf_loader.Chunk`) become LangChain ``Document`` objects and
are added to a persistent ``langchain_chroma.Chroma`` collection. The collection
has a real :class:`~knowledge.embeddings.NebiusEmbeddings` function attached, so
the *same* model embeds both documents (here) and queries
(:mod:`knowledge.retriever`) — no manual vector bookkeeping.

Embedding enrichment
--------------------
LangChain embeds a document's ``page_content``. To give the vector its section
context we set ``page_content = "{breadcrumb}\\n\\n{raw_text}"``. The breadcrumb
prefix is deterministic, so a caller wanting a clean excerpt can strip it using
the ``breadcrumb`` metadata field.

Metadata
--------
Chroma metadata values must be scalars (str/int/float/bool), so the chunk's
``pages`` tuple is flattened to ``page_start``/``page_end``. See
:func:`chunk_to_metadata`.
"""

from __future__ import annotations

from pathlib import Path

import tiktoken
from langchain_chroma import Chroma
from langchain_core.documents import Document

from knowledge.embeddings import NebiusEmbeddings
from knowledge.pdf_loader import DEFAULT_ENCODING, Chunk

# Persistent store location. Regenerable from the source PDF via the build
# script, so it is gitignored (unlike the committed data/nutrition.db).
CHROMA_DIR = Path(__file__).resolve().parents[2] / "data" / "chroma"
COLLECTION_NAME = "dietary_guidelines"
DOC_TITLE = "Dietary Guidelines for Americans 2020-2025"

# Cosine distance suits normalized-embedding similarity search.
_COLLECTION_METADATA = {"hnsw:space": "cosine"}


def get_vectorstore(
    *,
    embedding=None,
    persist_dir: str | Path = CHROMA_DIR,
    name: str = COLLECTION_NAME,
    reset: bool = False,
) -> Chroma:
    """Open (or create) the persistent Chroma collection as a LangChain store.

    Parameters
    ----------
    embedding:
        The ``Embeddings`` to attach; defaults to :class:`NebiusEmbeddings`.
        Tests pass a fake embedding here to stay offline.
    reset:
        If ``True``, drop any existing collection of this name first. Use when
        chunk ids shift (e.g. chunk_size/overlap changed) so stale chunks don't
        linger.
    """
    path = Path(persist_dir)
    path.mkdir(parents=True, exist_ok=True)
    store = Chroma(
        collection_name=name,
        embedding_function=embedding or NebiusEmbeddings(),
        persist_directory=str(path),
        collection_metadata=_COLLECTION_METADATA,
    )
    if reset:
        store.reset_collection()
    return store


def _slug(source: str) -> str:
    """Filesystem-ish stem of a source path, used to namespace chunk ids."""
    return Path(source).stem


def chunk_id(chunk: Chunk) -> str:
    """Deterministic id for a chunk: ``{doc-slug}-{index:04d}``.

    Deterministic so re-running ingestion overwrites the same ids instead of
    duplicating. Note: ids are positional, so changing chunk_size/overlap shifts
    them — pass ``reset=True`` to :func:`get_vectorstore` in that case.
    """
    return f"{_slug(chunk.source)}-{chunk.index:04d}"


def chunk_to_metadata(
    chunk: Chunk, *, encoding_name: str = DEFAULT_ENCODING
) -> dict[str, str | int]:
    """Map a chunk to a Chroma-legal (scalar-only) metadata dict for lookup."""
    encoder = tiktoken.get_encoding(encoding_name)
    pages = chunk.pages or ()
    return {
        "source": Path(chunk.source).name,
        "doc_title": DOC_TITLE,
        "chunk_index": chunk.index,
        "page_start": pages[0] if pages else -1,
        "page_end": pages[-1] if pages else -1,
        "section_title": chunk.section_title,
        "breadcrumb": chunk.breadcrumb,
        "token_count": len(encoder.encode(chunk.text)),
    }


def chunk_to_document(
    chunk: Chunk, *, encoding_name: str = DEFAULT_ENCODING
) -> Document:
    """Convert a chunk to a LangChain ``Document`` with enriched content.

    ``page_content`` prepends the breadcrumb so the embedding captures section
    context; the breadcrumb also lives in metadata for citation/stripping.
    """
    content = f"{chunk.breadcrumb}\n\n{chunk.text}" if chunk.breadcrumb else chunk.text
    return Document(
        page_content=content,
        metadata=chunk_to_metadata(chunk, encoding_name=encoding_name),
    )


def add_chunks(
    vectorstore: Chroma,
    chunks: list[Chunk],
    *,
    encoding_name: str = DEFAULT_ENCODING,
) -> int:
    """Embed + add chunks to ``vectorstore``. Returns the count added.

    Uses deterministic ids so re-adding the same chunks overwrites rather than
    duplicating. Embedding happens inside ``add_documents`` via the store's
    attached ``Embeddings`` function.
    """
    if not chunks:
        return 0
    vectorstore.add_documents(
        documents=[chunk_to_document(c, encoding_name=encoding_name) for c in chunks],
        ids=[chunk_id(c) for c in chunks],
    )
    return len(chunks)
