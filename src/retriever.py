"""Advanced RAG retrieval: similarity search + MultiQuery query translation.

`MultiQueryRetriever` uses the LLM to rewrite the question into several variants,
retrieves for each, and unions the results — the "query translation" step that
lifts this above plain similarity search.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from src.config import EMBEDDINGS_PROVIDER, get_llm
from src.ingest import build_vectorstore

BASE_K = 4

#: Minimum cosine similarity for a chunk to count as relevant.
#:
#: Without a threshold the retriever returns its k nearest chunks whatever the question, so an
#: off-topic query still gets four passages and grounding rests entirely on the model obeying
#: "say you don't have it". It also made `format_sources`'s "(no relevant context found)"
#: branch dead code — unreachable, because retrieval could never come back empty. Raised in
#: a review of v1.
#:
#: **Calibrated per embedding provider, because a similarity threshold is meaningless without
#: one.** Cosine scores are not comparable across models: the same corpus and the same
#: questions land in different ranges, so a single constant cannot serve two providers. It did,
#: and the mismatch was silent — `EMBEDDINGS_PROVIDER` is switchable by env while this number
#: was not, so running with `ollama` embeddings put the threshold *inside* the on-topic range
#: and retrieval returned nothing for legitimate questions. Nothing failed, because the
#: calibration test only ever exercised whichever provider happened to be reachable.
#:
#: Each value sits in the gap between the strongest off-topic hit and the weakest legitimate
#: one, measured over the ten evaluation questions plus four deliberately off-topic ones:
#:
#: | provider | top-ranked on-topic | weakest legitimate (4th) | strongest off-topic | chosen |
#: |---|---|---|---|---|
#: | `fastembed` (`bge-small`) | 0.770–0.887 | 0.673 | 0.515 | **0.60** |
#: | `ollama` (`qwen3-embedding:8b`) | 0.661–0.835 | 0.533 | 0.278 | **0.42** |
#:
#: Erring toward rejection is deliberate in both: dropping a marginal fourth passage costs
#: little, while answering from four irrelevant ones is the defect this exists to prevent.
#: Note the qwen3 window is the wider of the two (0.255 vs 0.158) — it pushes off-topic
#: content further away, so the lower number is a property of its scale, not weaker
#: discrimination.
RELEVANCE_THRESHOLDS = {"fastembed": 0.60, "ollama": 0.42}

try:
    RELEVANCE_THRESHOLD = RELEVANCE_THRESHOLDS[EMBEDDINGS_PROVIDER]
except KeyError:  # fail loudly rather than silently reusing another provider's calibration
    raise RuntimeError(
        f"No relevance threshold calibrated for EMBEDDINGS_PROVIDER={EMBEDDINGS_PROVIDER!r}. "
        f"Calibrated: {sorted(RELEVANCE_THRESHOLDS)}. Measure the gap between the weakest "
        "legitimate chunk and the strongest off-topic one before adding a value."
    ) from None


class ThresholdRetriever(BaseRetriever):
    """Similarity retrieval that is allowed to return nothing.

    LangChain's built-in `search_type="similarity_score_threshold"` cannot be used here:
    `InMemoryVectorStore` does not implement `_select_relevance_score_fn`, so it raises
    `NotImplementedError`. `similarity_search_with_score` works and already returns cosine
    similarity in 0..1, so the filter is applied directly.
    """

    vectorstore: Any
    k: int = BASE_K
    threshold: float = RELEVANCE_THRESHOLD

    def _get_relevant_documents(self, query: str, *, run_manager=None) -> list[Document]:
        hits = self.vectorstore.similarity_search_with_score(query, k=self.k)
        return [doc for doc, score in hits if score >= self.threshold]


def build_retriever():
    """Score-thresholded similarity retriever wrapped in a MultiQueryRetriever.

    The threshold lets retrieval return NOTHING, which is what makes abstention real rather
    than a prompt instruction the model may or may not follow.

    NOTE: in LangChain 1.x the legacy retrievers moved to `langchain_classic`.
    """
    from langchain_classic.retrievers.multi_query import MultiQueryRetriever

    base = ThresholdRetriever(vectorstore=build_vectorstore())
    return MultiQueryRetriever.from_llm(retriever=base, llm=get_llm())


def format_sources(docs: list[Document]) -> str:
    """Render retrieved chunks with a numbered source label for grounding."""
    if not docs:
        return "(no relevant context found)"
    blocks = []
    for i, doc in enumerate(docs, 1):
        source = Path(doc.metadata.get("source", "?")).name
        blocks.append(f"[Source {i}: {source}]\n{doc.page_content}")
    return "\n\n".join(blocks)


def retrieve(question: str, retriever) -> tuple[str, list[Document]]:
    """Retrieve context for `question`; returns (formatted_context, source_docs)."""
    docs: list[Document] = retriever.invoke(question)
    return format_sources(docs), docs
