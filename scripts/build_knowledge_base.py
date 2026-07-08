#!/usr/bin/env python3
"""
build_knowledge_base.py
=======================
Build the Dietary Guidelines knowledge base: chunk the source PDF with section
awareness, embed each chunk with a Nebius embedding model, and store the vectors
+ metadata in a persistent ChromaDB collection.

WHY THIS SCRIPT EXISTS
----------------------
The agent needs to retrieve authoritative dietary guidance. This script turns the
164-page "Dietary Guidelines for Americans 2020-2025" PDF into a searchable vector
store. It is the *ingestion* half of RAG; the query/retrieval half is a separate
task. The output (data/chroma/) is a regenerable build artifact — rerun this
script to rebuild it, which is why it is gitignored.

PIPELINE
--------
  PDF ─▶ section-aware chunks ─▶ Nebius embeddings ─▶ ChromaDB upsert

Each chunk is embedded as "{breadcrumb}\n\n{text}" so the vector captures its
section context, while the raw chunk text is stored as the retrievable document.

USAGE
-----
    uv run python scripts/build_knowledge_base.py                 # defaults
    uv run python scripts/build_knowledge_base.py --reset         # rebuild clean
    uv run python scripts/build_knowledge_base.py --chunk-size 384 --overlap 48

Requires NEBIUS_API_KEY in the repo-root .env (embeddings are a live API call).
"""

import argparse
import sys
from pathlib import Path

# Make src/ importable (this script lives in scripts/, one level below the root).
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from knowledge.embedder import default_model_id  # noqa: E402
from knowledge.embeddings import NebiusEmbeddings  # noqa: E402
from knowledge.section_chunker import load_section_chunks  # noqa: E402
from knowledge.vector_store import CHROMA_DIR, add_chunks, get_vectorstore  # noqa: E402

DEFAULT_PDF = (
    REPO_ROOT
    / "data"
    / "Dietary Guidelines for Americans"
    / "Dietary_Guidelines_for_Americans_2020-2025.pdf"
)


def build(pdf_path, *, chunk_size, chunk_overlap, model_id, batch_size, reset):
    print(f"Chunking (section-aware): {pdf_path}")
    chunks = load_section_chunks(
        pdf_path, chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    sections = {c.breadcrumb for c in chunks}
    print(f"  {len(chunks)} chunks across {len(sections)} sections")
    if not chunks:
        print("ERROR: no chunks produced — is the PDF empty or unreadable?", file=sys.stderr)
        sys.exit(1)

    # Embedding happens inside add_documents via the store's attached embedder.
    # page_content is breadcrumb-enriched (see vector_store.chunk_to_document).
    model = model_id or default_model_id()
    embedding = NebiusEmbeddings(model_id=model, batch_size=batch_size)
    print(f"Embedding {len(chunks)} chunks with {model} (batch size {batch_size})...")
    print(f"Storing in Chroma: {CHROMA_DIR} (collection reset={reset})")
    store = get_vectorstore(embedding=embedding, reset=reset)
    added = add_chunks(store, chunks)
    print(f"  added {added} chunks")
    print(f"\nDone. Collection now holds {store._collection.count()} chunks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build the Dietary Guidelines knowledge base in ChromaDB."
    )
    parser.add_argument("--pdf", default=str(DEFAULT_PDF), help="Source PDF path")
    parser.add_argument("--chunk-size", type=int, default=512, help="Tokens per chunk")
    parser.add_argument("--overlap", type=int, default=64, help="Token overlap between chunks")
    parser.add_argument("--model", default=None, help="Nebius embedding model id (env default otherwise)")
    parser.add_argument("--batch-size", type=int, default=64, help="Chunks per embedding API request")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete and recreate the collection first (use when chunk params change)",
    )
    args = parser.parse_args()

    if not Path(args.pdf).is_file():
        print(f"ERROR: PDF not found: {args.pdf}", file=sys.stderr)
        sys.exit(1)

    build(
        args.pdf,
        chunk_size=args.chunk_size,
        chunk_overlap=args.overlap,
        model_id=args.model,
        batch_size=args.batch_size,
        reset=args.reset,
    )
