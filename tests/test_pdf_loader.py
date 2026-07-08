"""Tests for the knowledge-layer PDF loader/chunker (`src/knowledge/pdf_loader.py`).

Most tests build a tiny in-memory PDF with PyMuPDF so they run fast and need no
committed fixture file. One test exercises the real Dietary Guidelines PDF if it
happens to be present, and skips otherwise.

Run with:  uv run pytest tests/test_pdf_loader.py -v
"""

import sys
from pathlib import Path

import fitz  # PyMuPDF
import pytest
import tiktoken

# Make `src/` importable (same pattern as the other tests in this folder).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from knowledge.pdf_loader import (  # noqa: E402
    DEFAULT_ENCODING,
    Chunk,
    chunk_text,
    extract_pages,
    extract_text,
    load_pdf_chunks,
)

# The real corpus document — used only by the opt-in integration test.
REAL_PDF = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "Dietary Guidelines for Americans"
    / "Dietary_Guidelines_for_Americans_2020-2025.pdf"
)


@pytest.fixture(scope="module")
def sample_pdf(tmp_path_factory) -> Path:
    """A small 3-page PDF with known, distinct text per page.

    Each page carries many short words so the token-based splitter produces
    several chunks at small chunk sizes.
    """
    path = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    doc = fitz.open()
    for p in range(3):
        page = doc.new_page()
        # A page marker plus enough repeated words to force multiple chunks.
        body = f"PAGE{p}MARKER " + " ".join(f"p{p}word{i}" for i in range(120))
        page.insert_text((72, 72), body, fontsize=10)
    doc.save(path)
    doc.close()
    return path


# --------------------------------------------------------------------------- #
# chunk_text                                                                   #
# --------------------------------------------------------------------------- #
def test_chunk_text_empty_returns_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n\t  ") == []


def test_chunk_text_respects_token_budget():
    """No chunk should exceed chunk_size tokens (per the tiktoken encoder)."""
    enc = tiktoken.get_encoding(DEFAULT_ENCODING)
    text = " ".join(f"word{i}" for i in range(500))
    chunks = chunk_text(text, chunk_size=100, chunk_overlap=20)

    assert len(chunks) > 1, "Expected the text to split into multiple chunks"
    for c in chunks:
        assert len(enc.encode(c)) <= 100


def test_chunk_text_overlap_shares_content():
    """With overlap > 0, consecutive chunks share tokens; with 0 they don't."""
    text = " ".join(f"word{i}" for i in range(400))

    overlapped = chunk_text(text, chunk_size=100, chunk_overlap=20)
    shared = set(overlapped[0].split()) & set(overlapped[1].split())
    assert shared, "Expected overlapping chunks to share words"

    disjoint = chunk_text(text, chunk_size=100, chunk_overlap=0)
    assert not (set(disjoint[0].split()) & set(disjoint[1].split()))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"chunk_size": 0},
        {"chunk_size": -10},
        {"chunk_overlap": -1},
        {"chunk_size": 50, "chunk_overlap": 50},  # overlap must be < size
        {"chunk_size": 50, "chunk_overlap": 60},
    ],
)
def test_chunk_text_invalid_args_raise(kwargs):
    with pytest.raises(ValueError):
        chunk_text("some text to split", **kwargs)


# --------------------------------------------------------------------------- #
# extract_pages / extract_text                                                 #
# --------------------------------------------------------------------------- #
def test_extract_pages_one_string_per_page(sample_pdf):
    pages = extract_pages(sample_pdf)
    assert len(pages) == 3
    for p, page_text in enumerate(pages):
        assert f"PAGE{p}MARKER" in page_text


def test_extract_text_joins_pages(sample_pdf):
    full = extract_text(sample_pdf)
    for p in range(3):
        assert f"PAGE{p}MARKER" in full


def test_extract_pages_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_pages(tmp_path / "does_not_exist.pdf")


# --------------------------------------------------------------------------- #
# load_pdf_chunks                                                              #
# --------------------------------------------------------------------------- #
def test_load_pdf_chunks_metadata(sample_pdf):
    chunks = load_pdf_chunks(sample_pdf, chunk_size=60, chunk_overlap=10)

    assert chunks and all(isinstance(c, Chunk) for c in chunks)
    # index is sequential from 0.
    assert [c.index for c in chunks] == list(range(len(chunks)))
    # source is the path we passed in.
    assert all(c.source == str(sample_pdf) for c in chunks)
    # pages are 1-based and within the document's 3 pages.
    all_pages = {p for c in chunks for p in c.pages}
    assert all_pages, "Expected page attribution on chunks"
    assert min(all_pages) >= 1 and max(all_pages) <= 3


def test_load_pdf_chunks_size_is_tunable(sample_pdf):
    """Smaller chunk_size yields at least as many chunks as a larger one."""
    small = load_pdf_chunks(sample_pdf, chunk_size=40, chunk_overlap=0)
    large = load_pdf_chunks(sample_pdf, chunk_size=200, chunk_overlap=0)
    assert len(small) >= len(large)


# --------------------------------------------------------------------------- #
# Opt-in integration test against the real corpus document                     #
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(
    not REAL_PDF.is_file(),
    reason=f"Real guidelines PDF not present at {REAL_PDF}",
)
def test_load_real_guidelines_pdf():
    chunks = load_pdf_chunks(REAL_PDF, chunk_size=300, chunk_overlap=50)
    print(f"\n[real pdf] {len(chunks)} chunks from {REAL_PDF.name}")
    assert len(chunks) > 100, "Expected a large document to produce many chunks"
    assert all(c.text.strip() for c in chunks), "No chunk should be empty"
    # Every chunk should trace back to at least one real page.
    assert all(c.pages for c in chunks)
