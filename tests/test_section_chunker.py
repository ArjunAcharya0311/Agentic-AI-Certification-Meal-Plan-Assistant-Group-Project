"""Tests for section/heading-aware chunking (`src/knowledge/section_chunker.py`).

Builds a small in-memory PDF *with an embedded outline* (via PyMuPDF
``set_toc``) so the section logic can be tested without the real 32 MB document.

Run with:  uv run pytest tests/test_section_chunker.py -v
"""

import sys
from pathlib import Path

import fitz  # PyMuPDF
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from knowledge.section_chunker import (  # noqa: E402
    FRONT_MATTER_TITLE,
    extract_toc,
    load_section_chunks,
)

# The outline we bake into the fixture: [level, title, start_page] (1-based).
TOC = [
    [1, "Chapter A", 2],
    [2, "Section A.1", 3],
    [1, "Chapter B", 5],
]

# 1-based page -> the breadcrumb we expect the chunker to assign it.
EXPECTED_PAGE_BREADCRUMB = {
    1: FRONT_MATTER_TITLE,  # before the first heading
    2: "Chapter A",
    3: "Chapter A › Section A.1",
    4: "Chapter A › Section A.1",  # Section A.1 stays active until Chapter B
    5: "Chapter B",
    6: "Chapter B",
}


@pytest.fixture(scope="module")
def outlined_pdf(tmp_path_factory) -> Path:
    """A 6-page PDF with an embedded outline and per-page distinct text."""
    path = tmp_path_factory.mktemp("pdf") / "outlined.pdf"
    doc = fitz.open()
    for i in range(6):
        page = doc.new_page()
        # Distinct per-page tokens so we can trace a chunk back to its page(s).
        body = f"PGMARK{i} " + " ".join(f"pg{i}tok{j}" for j in range(80))
        page.insert_text((72, 72), body, fontsize=10)
    doc.set_toc(TOC)
    doc.save(path)
    doc.close()
    return path


def test_extract_toc_cleans_and_returns_entries(outlined_pdf):
    toc = extract_toc(outlined_pdf)
    assert toc == [
        (1, "Chapter A", 2),
        (2, "Section A.1", 3),
        (1, "Chapter B", 5),
    ]


def test_extract_toc_empty_when_no_outline(tmp_path):
    path = tmp_path / "plain.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "no outline here")
    doc.save(path)
    doc.close()
    assert extract_toc(path) == []


def test_chunks_carry_section_metadata(outlined_pdf):
    chunks = load_section_chunks(outlined_pdf, chunk_size=60, chunk_overlap=10)
    assert chunks, "expected some chunks"
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert all(c.breadcrumb for c in chunks)
    assert all(c.section_title for c in chunks)
    # Front matter (page 1, before the first heading) is captured as a section.
    assert any(c.section_title == FRONT_MATTER_TITLE for c in chunks)


def test_breadcrumb_includes_ancestor_headings(outlined_pdf):
    chunks = load_section_chunks(outlined_pdf, chunk_size=60, chunk_overlap=10)
    # A chunk on page 3/4 should nest Section A.1 under Chapter A.
    nested = [c for c in chunks if c.section_title == "Section A.1"]
    assert nested, "expected chunks in Section A.1"
    assert all(c.breadcrumb == "Chapter A › Section A.1" for c in nested)


def test_chunks_never_cross_section_boundaries(outlined_pdf):
    """Every page a chunk spans must belong to that chunk's own section."""
    chunks = load_section_chunks(outlined_pdf, chunk_size=60, chunk_overlap=10)
    for c in chunks:
        assert c.pages, f"chunk {c.index} lost its page attribution"
        for page in c.pages:
            assert EXPECTED_PAGE_BREADCRUMB[page] == c.breadcrumb, (
                f"chunk {c.index} spans page {page} "
                f"({EXPECTED_PAGE_BREADCRUMB[page]}) but is tagged {c.breadcrumb}"
            )


def test_no_outline_falls_back_to_single_section(tmp_path):
    """A PDF without an outline still chunks, all under Front Matter."""
    path = tmp_path / "plain.pdf"
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page()
        page.insert_text((72, 72), " ".join(f"w{i}_{j}" for j in range(80)))
    doc.save(path)
    doc.close()

    chunks = load_section_chunks(path, chunk_size=60, chunk_overlap=10)
    assert chunks
    assert all(c.section_title == FRONT_MATTER_TITLE for c in chunks)
