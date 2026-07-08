"""Section/heading-aware chunking of a PDF for retrieval (RAG).

Plain fixed-window chunking (see :func:`knowledge.pdf_loader.load_pdf_chunks`)
ignores document structure, so a chunk can straddle two unrelated sections and a
retrieved passage arrives with no idea of *where* in the document it came from.
For a structured government document like the Dietary Guidelines, we can do
better: split **within** sections and tag every chunk with its heading path.

Strategy
--------
1. Read the PDF's table of contents (``doc.get_toc``) → the list of headings with
   their nesting level and start page. A level-stack turns each heading into a
   **breadcrumb** (e.g. ``Chapter 1: … › The Guidelines › Guideline 1``).
2. Assign every page to the *deepest heading active at that page* (the last TOC
   entry whose start page ≤ the page). Consecutive pages sharing a heading form a
   **segment**. Pages before the first heading become a ``Front Matter`` segment.
3. Run the existing token-window splitter (:func:`knowledge.pdf_loader.chunk_text`)
   **inside each segment**, so a chunk never crosses a section boundary.
4. Each resulting :class:`~knowledge.pdf_loader.Chunk` carries ``section_title``
   and ``breadcrumb`` plus the usual ``pages``/``index``/``source``.

The caller that embeds chunks should prepend the breadcrumb to the text so the
vector captures section context (see ``scripts/build_knowledge_base.py``); the
raw chunk text is what we keep for display.

Limitations (acceptable for v1)
-------------------------------
* Section boundaries are **page-granular**: when several headings share one page,
  only the last (deepest/most-recent) owns that page's text.
* If the PDF has no usable outline, :func:`load_section_chunks` falls back to a
  single ``Front Matter`` segment covering the whole document — i.e. plain
  chunking. A font-size heading heuristic could replace this later.
"""

from __future__ import annotations

import re

import fitz  # PyMuPDF

from knowledge.pdf_loader import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_ENCODING,
    Chunk,
    chunk_text,
    extract_pages,
)

FRONT_MATTER_TITLE = "Front Matter"
BREADCRUMB_SEPARATOR = " › "
_PAGE_SEPARATOR = "\n\n"


def _clean_title(raw: str) -> str:
    """Normalise a TOC title: collapse embedded newlines/runs of whitespace."""
    return re.sub(r"\s+", " ", raw).strip()


def extract_toc(pdf_path) -> list[tuple[int, str, int]]:
    """Return the PDF outline as ``(level, cleaned_title, start_page)`` tuples.

    ``level`` is 1-based nesting depth and ``start_page`` is 1-based. Returns an
    empty list if the PDF has no embedded outline.
    """
    with fitz.open(pdf_path) as doc:
        toc = doc.get_toc(simple=True)
    return [(level, _clean_title(title), page) for level, title, page in toc]


def _breadcrumbs_by_entry(
    toc: list[tuple[int, str, int]],
) -> list[tuple[str, str, int]]:
    """Turn TOC entries into ``(section_title, breadcrumb, start_page)``.

    Uses a level-stack so each entry's breadcrumb includes its ancestor headings.
    """
    stack: dict[int, str] = {}
    out: list[tuple[str, str, int]] = []
    for level, title, page in toc:
        stack[level] = title
        # Drop any deeper levels left over from a previous, more-nested entry.
        for deeper in [lvl for lvl in stack if lvl > level]:
            del stack[deeper]
        breadcrumb = BREADCRUMB_SEPARATOR.join(
            stack[lvl] for lvl in sorted(stack) if lvl <= level
        )
        out.append((title, breadcrumb, page))
    return out


def _segment_pages(
    entries: list[tuple[str, str, int]], page_count: int
) -> list[tuple[str, str, list[int]]]:
    """Group pages into ``(section_title, breadcrumb, [page_numbers])`` segments.

    Each 1-based page is assigned to the deepest heading active at it (the last
    entry with ``start_page ≤ page``); pages before the first heading form a
    ``Front Matter`` segment. Consecutive pages with the same breadcrumb merge.
    """
    segments: list[tuple[str, str, list[int]]] = []
    for page in range(1, page_count + 1):
        # The active heading is the last entry that starts on or before this page.
        active = None
        for title, breadcrumb, start_page in entries:
            if start_page <= page:
                active = (title, breadcrumb)
            else:
                break  # entries are in document order
        title, breadcrumb = active or (FRONT_MATTER_TITLE, FRONT_MATTER_TITLE)

        if segments and segments[-1][1] == breadcrumb:
            segments[-1][2].append(page)
        else:
            segments.append((title, breadcrumb, [page]))
    return segments


def _map_chunk_to_pages(
    chunk: str, segment_text: str, page_numbers: list[int], page_texts: list[str]
) -> tuple[int, ...]:
    """Best-effort: which 1-based pages of a segment a chunk's text spans."""
    start = segment_text.find(chunk)
    if start == -1:
        return ()
    end = start + len(chunk)
    spanned: list[int] = []
    cursor = 0
    for page_no, text in zip(page_numbers, page_texts):
        page_start, page_end = cursor, cursor + len(text)
        if page_start < end and page_end > start:
            spanned.append(page_no)
        cursor = page_end + len(_PAGE_SEPARATOR)
    return tuple(spanned)


def load_section_chunks(
    pdf_path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    encoding_name: str = DEFAULT_ENCODING,
) -> list[Chunk]:
    """Load a PDF into section-aware, token-sized, overlapping :class:`Chunk`s.

    Chunks are produced section by section (so none crosses a heading boundary)
    and each is tagged with ``section_title`` and ``breadcrumb``. ``chunk_size``
    and ``chunk_overlap`` are token counts, passed straight through to
    :func:`knowledge.pdf_loader.chunk_text`.
    """
    pages = extract_pages(pdf_path)  # 1-based via list index + 1
    entries = _breadcrumbs_by_entry(extract_toc(pdf_path))
    segments = _segment_pages(entries, len(pages))

    source = str(pdf_path)
    chunks: list[Chunk] = []
    index = 0
    for section_title, breadcrumb, page_numbers in segments:
        page_texts = [pages[p - 1] for p in page_numbers]
        segment_text = _PAGE_SEPARATOR.join(page_texts)
        for piece in chunk_text(
            segment_text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            encoding_name=encoding_name,
        ):
            chunks.append(
                Chunk(
                    text=piece,
                    index=index,
                    source=source,
                    pages=_map_chunk_to_pages(
                        piece, segment_text, page_numbers, page_texts
                    ),
                    section_title=section_title,
                    breadcrumb=breadcrumb,
                )
            )
            index += 1

    return chunks
