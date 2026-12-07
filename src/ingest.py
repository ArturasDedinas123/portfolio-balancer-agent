"""Build the in-memory vector store from the knowledge base.

Phase 0 keeps this in-memory (no disk persistence): load -> split -> embed ->
`InMemoryVectorStore`. Phase 1 swaps in persistent Chroma behind the same call.

CLI smoke test:  python -m src.ingest
"""

from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.config import KNOWLEDGE_DIR, get_embeddings

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
_SUPPORTED_SUFFIXES = {".md", ".txt"}


def _load_documents() -> list[Document]:
    """Load every supported text file in the knowledge dir, with source metadata."""
    from langchain_community.document_loaders import TextLoader

    docs: list[Document] = []
    for path in sorted(KNOWLEDGE_DIR.glob("**/*")):
        if path.is_file() and path.suffix.lower() in _SUPPORTED_SUFFIXES:
            docs.extend(TextLoader(str(path), encoding="utf-8").load())
    return docs


def build_vectorstore(verbose: bool = False) -> InMemoryVectorStore:
    """Load -> split -> embed the knowledge base into an in-memory vector store."""
    docs = _load_documents()
    if not docs:
        raise RuntimeError(
            f"No documents found in {KNOWLEDGE_DIR} (expected .md/.txt files)."
        )

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    )
    chunks = splitter.split_documents(docs)
    store = InMemoryVectorStore.from_documents(chunks, embedding=get_embeddings())

    if verbose:
        sources = sorted({Path(d.metadata.get("source", "?")).name for d in docs})
        print(f"Loaded {len(docs)} document section(s) from {KNOWLEDGE_DIR}:")
        for s in sources:
            print(f"  - {s}")
        print(
            f"Split into {len(chunks)} chunk(s) "
            f"(size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})."
        )
        print("In-memory vector store built and ready.")
    return store


if __name__ == "__main__":
    build_vectorstore(verbose=True)
