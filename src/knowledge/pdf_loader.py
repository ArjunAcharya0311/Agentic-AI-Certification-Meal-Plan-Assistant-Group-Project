"""Load a PDF and split its text into overlapping chunks for retrieval (RAG).

This is the ingestion side of the knowledge layer: turn a source document (e.g.
``data/Dietary Guidelines for Americans/…pdf``) into a list of text chunks that
can be embedded and stored in a vector index. Each chunk carries light metadata
(source file, page range, position) so retrieved passages can be cited back to
the original document.

Two responsibilities, kept as separate public functions so either can be used
alone:

* :func:`extract_pages` — read raw text out of the PDF (via **PyMuPDF**),
  one string per page.
* :func:`chunk_text` — split text into overlapping chunks (via LangChain's
  ``RecursiveCharacterTextSplitter``), with sizes measured in **tokens** using
  the ``tiktoken`` encoder so a chunk maps predictably onto an embedding/LLM
  context budget.

:func:`load_pdf_chunks` wires the two together and is the function most callers
want.

Chunk size and overlap are **caller-controlled** (`chunk_size`, `chunk_overlap`)
so the ingestion pipeline can be tuned per model without editing this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Default token budget per chunk and the overlap carried between neighbours.
# These are sensible starting points for retrieval, not hard limits — every
# public function exposes them as arguments.
DEFAULT_CHUNK_SIZE = 512
DEFAULT_CHUNK_OVERLAP = 64

# tiktoken encoding used purely to *count* tokens when sizing chunks. cl100k_base
# is a good general-purpose approximation; the exact encoder need not match the
# serving model for chunk-sizing to be reasonable.
DEFAULT_ENCODING = "cl100k_base"


@dataclass(frozen=True)
class Chunk:
    """A single retrievable text chunk plus provenance for citation."""

    text: str
    index: int
    """0-based position of this chunk within the document."""
    source: str
    """Path (as given) of the PDF this chunk came from."""
    pages: tuple[int, ...] = field(default_factory=tuple)
    """1-based page numbers this chunk's text spans (best-effort)."""
    section_title: str = ""
    """Leaf section/heading this chunk belongs to (set by the section chunker)."""
    breadcrumb: str = ""
    """Full heading path, e.g. 'Chapter 1: … › Terms to Know' (section chunker)."""


def extract_pages(pdf_path: str | Path) -> list[str]:
    """Extract text from ``pdf_path``, returning one string per page.

    Uses PyMuPDF (``fitz``). Pages are returned in document order; a page with
    no extractable text (e.g. a scanned image) yields an empty string rather
    than being dropped, so page indices stay aligned with the source document.

    Raises
    ------
    FileNotFoundError
        If ``pdf_path`` does not exist.
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")

    with fitz.open(path) as doc:
        return [page.get_text() for page in doc]


def extract_text(pdf_path: str | Path, *, page_separator: str = "\n\n") -> str:
    """Extract the full text of a PDF as one string (pages joined).

    Convenience wrapper over :func:`extract_pages` for callers that just want
    the whole document and don't need per-page boundaries.
    """
    return page_separator.join(extract_pages(pdf_path))


def chunk_text(
    text: str,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    encoding_name: str = DEFAULT_ENCODING,
) -> list[str]:
    """Split ``text`` into overlapping chunks, sized in tokens.

    Backed by LangChain's ``RecursiveCharacterTextSplitter`` configured with a
    ``tiktoken`` length function, so ``chunk_size`` and ``chunk_overlap`` are
    counted in **tokens** (not characters). The splitter tries to break on
    natural boundaries (paragraphs → lines → words) before resorting to a hard
    cut, which keeps chunks readable.

    Parameters
    ----------
    chunk_size:
        Maximum tokens per chunk.
    chunk_overlap:
        Tokens shared between consecutive chunks, preserving context across
        boundaries. Must be smaller than ``chunk_size``.
    encoding_name:
        ``tiktoken`` encoding used to count tokens.

    Returns
    -------
    list[str]
        Chunks in document order. Empty/whitespace-only input yields ``[]``.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap must be non-negative.")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size.")
    if not text or not text.strip():
        return []

    splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        encoding_name=encoding_name,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    return splitter.split_text(text)


def load_pdf_chunks(
    pdf_path: str | Path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    encoding_name: str = DEFAULT_ENCODING,
) -> list[Chunk]:
    """Load a PDF and return token-sized, overlapping :class:`Chunk` objects.

    This is the one-call entry point for ingestion: extract the document text,
    split it into overlapping chunks, and attach provenance (source path, chunk
    index, and the 1-based page numbers each chunk spans).

    Page attribution is best-effort: the full document text is chunked as one
    stream, then each chunk is mapped back to the page(s) whose text contains
    it. A chunk straddling a page break is tagged with both pages.

    Parameters mirror :func:`chunk_text`; see it for the token-sizing details.
    """
    pages = extract_pages(pdf_path)

    # Character offset where each page's text begins in the joined document,
    # so we can map a chunk's location back to page numbers.
    separator = "\n\n"
    full_text = separator.join(pages)
    page_starts: list[int] = []
    cursor = 0
    for page in pages:
        page_starts.append(cursor)
        cursor += len(page) + len(separator)

    chunks = chunk_text(
        full_text,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        encoding_name=encoding_name,
    )

    source = str(pdf_path)
    results: list[Chunk] = []
    search_from = 0
    for i, chunk in enumerate(chunks):
        start = full_text.find(chunk, search_from)
        if start == -1:  # splitter normalised whitespace; fall back to a fresh scan
            start = full_text.find(chunk)
        if start == -1:
            pages_spanned: tuple[int, ...] = ()
        else:
            end = start + len(chunk)
            pages_spanned = tuple(
                p + 1
                for p, page_start in enumerate(page_starts)
                if page_start < end and page_start + len(pages[p]) > start
            )
            search_from = start + 1
        results.append(
            Chunk(text=chunk, index=i, source=source, pages=pages_spanned)
        )

    return results
