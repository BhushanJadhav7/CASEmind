"""Retrieval agent for semantic search and context preparation."""

import time
from typing import Any, Dict, List, Tuple

from langchain_core.documents import Document

from casemind.agents.base import AgentResult, BaseAgent
from casemind.config import settings
from casemind.data.vector_store import VectorStore


class RetrievalAgent(BaseAgent):
    """Retrieves relevant document chunks and source citations from the vector store."""

    name = "retrieval_agent"

    def __init__(
        self,
        vector_store: VectorStore,
        top_k: int = settings.retrieval_top_k,
    ) -> None:
        self.vector_store = vector_store
        self.top_k = top_k

    def run(self, payload: Dict[str, Any]) -> AgentResult:
        """Retrieve relevant chunks for a query."""
        query = (payload.get("query") or "").strip()
        if not query:
            return AgentResult.fail("Query cannot be empty.")

        k = int(payload.get("k") or self.top_k)
        return self.retrieve(query, k=k)

    def retrieve(self, query: str, k: int = settings.retrieval_top_k) -> AgentResult:
        """Perform similarity search and return formatted context + source list + timings."""
        if self.vector_store.count() == 0:
            return AgentResult.ok(
                data={"documents": [], "context": "", "sources": [], "source_details": []},
                limitations=["Knowledge base is empty; no sources retrieved."],
                empty_index=True,
                embed_ms=0.0,
                search_ms=0.0,
                embed_cache_hit=False,
            )

        try:
            t_embed0 = time.perf_counter()
            if hasattr(self.vector_store, "embed_query_timed"):
                results, embed_ms, search_ms, cache_hit = self.vector_store.search_with_timings(query, k=k)
            else:
                results: List[Tuple[Document, float]] = self.vector_store.similarity_search_with_scores(
                    query, k=k
                )
                embed_ms = 0.0
                search_ms = (time.perf_counter() - t_embed0) * 1000.0
                cache_hit = False

            docs = [doc for doc, _ in results]
            sources = sorted(
                {doc.metadata.get("source", "unknown") for doc in docs if doc.metadata}
            )
            source_details = []
            for doc, score in results:
                meta = doc.metadata or {}
                raw_page = meta.get("page")
                page_num = int(raw_page) + 1 if isinstance(raw_page, int) else raw_page
                source_details.append(
                    {
                        "source": str(meta.get("source", "unknown")),
                        "page": page_num,
                        "snippet": doc.page_content.strip(),
                        "score": round(float(score), 4),
                    }
                )
            context_parts = []
            for d in source_details:
                page_suffix = f" p.{d['page']}" if d["page"] is not None else ""
                context_parts.append(f"[Source: {d['source']}{page_suffix}]\n{d['snippet']}")
            context = "\n\n---\n\n".join(context_parts)
            return AgentResult.ok(
                data={
                    "documents": docs,
                    "context": context,
                    "sources": sources,
                    "source_details": source_details,
                },
                provenance={"sources": sources, "top_k": k},
                scores=[float(score) for _, score in results],
                embed_ms=round(embed_ms, 1),
                search_ms=round(search_ms, 1),
                embed_cache_hit=cache_hit,
            )
        except Exception as exc:
            return AgentResult.fail(f"Retrieval failed: {exc}")
