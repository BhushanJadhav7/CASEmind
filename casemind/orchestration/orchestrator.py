"""Orchestrator coordinating Data, Ingestion, Retrieval, Memory, and Generation."""

import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Union

from casemind.agents.base import AgentResult, BaseAgent
from casemind.agents.generation_agent import GenerationAgent
from casemind.agents.ingestion_agent import IngestionAgent
from casemind.agents.memory_agent import MemoryAgent
from casemind.agents.retrieval_agent import RetrievalAgent
from casemind.config import settings
from casemind.data.vector_store import VectorStore

logger = logging.getLogger(__name__)

_SUMMARY_RE = re.compile(
    r"\b(summari[sz]e|summary|overview|tl;?dr|brief\s+of)\b.*\b(pdf|doc|document|paper|file|all|entire|whole|knowledge\s*base)\b"
    r"|^\s*(summari[sz]e|summary|give\s+a?\s*summary)\s*$",
    re.IGNORECASE,
)


def is_summary_request(question: str) -> bool:
    """Detect broad whole-document summary requests that top-k retrieval cannot cover."""
    return bool(_SUMMARY_RE.search((question or "").strip()))


class OrchestratorAgent(BaseAgent):
    """Top-level coordinator binding all CaseMind layers together."""

    name = "orchestrator_agent"

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        ingestion_agent: Optional[IngestionAgent] = None,
        retrieval_agent: Optional[RetrievalAgent] = None,
        memory_agent: Optional[MemoryAgent] = None,
        generation_agent: Optional[GenerationAgent] = None,
    ) -> None:
        settings.ensure_directories()
        self.vector_store = vector_store or VectorStore()
        self.ingestion_agent = ingestion_agent or IngestionAgent(self.vector_store)
        self.retrieval_agent = retrieval_agent or RetrievalAgent(self.vector_store)
        self.memory_agent = memory_agent or MemoryAgent()
        self.generation_agent = generation_agent or GenerationAgent()

    def ask(
        self,
        question: str,
        k: int = settings.retrieval_top_k,
        persist_memory: bool = True,
    ) -> AgentResult:
        """Run Retrieval (or Summary mode) -> Generation -> Memory update for a user question."""
        cleaned = (question or "").strip()
        if not cleaned:
            return AgentResult.fail("Question cannot be empty.")

        answer_parts: List[str] = []
        sources: List[str] = []
        source_details: List[Dict[str, Any]] = []
        timings: Dict[str, Any] = {}
        error_msg: Optional[str] = None
        limitations: List[str] = []

        for evt in self.ask_stream(cleaned, k=k, persist_memory=persist_memory):
            name = evt["event"]
            if name == "token":
                answer_parts.append(evt["data"]["text"])
            elif name == "sources":
                sources = evt["data"].get("sources", [])
                source_details = evt["data"].get("source_details", [])
            elif name == "done":
                timings = evt["data"].get("timings", {})
            elif name == "error":
                error_msg = evt["data"].get("detail", "Chat generation failed.")

        if error_msg:
            return AgentResult.fail(error_msg)

        answer = "".join(answer_parts).strip()
        return AgentResult.ok(
            data={
                "answer": answer,
                "sources": sources,
                "source_details": source_details,
                "timings": timings,
            },
            provenance={"sources": sources, "model": self.generation_agent.model_name},
            limitations=limitations,
            model=self.generation_agent.model_name,
            timings=timings,
        )

    def _build_summary_context(self, max_chars: int = 8000) -> tuple[str, List[str], List[Dict[str, Any]]]:
        """Collect representative chunks evenly spread across the entire indexed document(s)."""
        docstore_dict = getattr(self.vector_store.vector_store.docstore, "_dict", {})
        all_docs = list(docstore_dict.values())
        if not all_docs:
            return "", [], []

        # Stride evenly across all chunks so beginning, middle, and end are represented.
        target_chunks = min(len(all_docs), 12)
        step = max(1, len(all_docs) // target_chunks)
        selected = all_docs[::step][:target_chunks]

        parts: List[str] = []
        source_details: List[Dict[str, Any]] = []
        sources_set = set()
        used = 0
        for doc in selected:
            meta = doc.metadata or {}
            src = str(meta.get("source", "unknown"))
            raw_page = meta.get("page")
            page = int(raw_page) + 1 if isinstance(raw_page, int) else raw_page
            snippet = doc.page_content.strip()
            if used + len(snippet) > max_chars:
                snippet = snippet[: max(0, max_chars - used)]
            if not snippet:
                break
            used += len(snippet)
            sources_set.add(src)
            source_details.append({"source": src, "page": page, "snippet": snippet, "score": 1.0})
            page_lbl = f" p.{page}" if page is not None else ""
            parts.append(f"[Source: {src}{page_lbl}]\n{snippet}")

        return "\n\n---\n\n".join(parts), sorted(sources_set), source_details

    def ask_stream(
        self,
        question: str,
        k: int = settings.retrieval_top_k,
        persist_memory: bool = True,
    ) -> Iterator[Dict[str, Any]]:
        """Yield SSE-ready events: stage, sources, token, done, error."""
        t_start = time.perf_counter()
        cleaned = (question or "").strip()
        if not cleaned:
            yield {"event": "error", "data": {"detail": "Question cannot be empty."}}
            return

        summary_mode = is_summary_request(cleaned) and self.vector_store.count() > 0
        mode = "summary" if summary_mode else "rag"

        if summary_mode:
            yield {"event": "stage", "data": {"stage": "summarising", "label": "Summarising whole document"}}
            t_s0 = time.perf_counter()
            context, sources, source_details = self._build_summary_context(
                max_chars=getattr(settings, "summary_context_chars", 8000)
            )
            embed_ms = 0.0
            search_ms = (time.perf_counter() - t_s0) * 1000.0
            cache_hit = False
            prompt_q = (
                f"{cleaned}\n\n"
                "Provide a structured summary covering the entire document: "
                "1) Overview, 2) Key Points / Findings, 3) Methodology or Evidence, "
                "4) Limitations or Open Questions."
            )
        else:
            yield {"event": "stage", "data": {"stage": "retrieving", "label": "Searching documents"}}
            retrieval_res = self.retrieval_agent.retrieve(cleaned, k=k)
            if not retrieval_res.success:
                yield {"event": "error", "data": {"detail": retrieval_res.error or "Retrieval failed."}}
                return
            context = retrieval_res.data["context"]
            sources = retrieval_res.data["sources"]
            source_details = retrieval_res.data.get("source_details", [])
            embed_ms = float(retrieval_res.metadata.get("embed_ms", 0.0))
            search_ms = float(retrieval_res.metadata.get("search_ms", 0.0))
            cache_hit = bool(retrieval_res.metadata.get("embed_cache_hit", False))
            prompt_q = cleaned

        max_ctx_chars = getattr(settings, "max_context_chars", 6000)
        if not summary_mode and len(context) > max_ctx_chars:
            context = context[:max_ctx_chars]

        yield {
            "event": "sources",
            "data": {"sources": sources, "source_details": source_details},
        }
        yield {"event": "stage", "data": {"stage": "generating", "label": "Writing answer"}}

        max_turns = getattr(settings, "max_history_turns", 6)
        max_hist_chars = getattr(settings, "max_history_chars", 2400)
        chat_history = self.memory_agent.format_recent(max_turns=max_turns)
        if len(chat_history) > max_hist_chars:
            chat_history = chat_history[-max_hist_chars:]

        answer = ""
        gen_stats: Dict[str, Any] = {}
        for item in self.generation_agent.stream_tokens(
            {
                "question": prompt_q,
                "context": context,
                "chat_history": chat_history,
                "system_prompt": self.memory_agent.system_prompt,
            }
        ):
            if item["type"] == "token":
                yield {"event": "token", "data": {"text": item["text"]}}
            elif item["type"] == "error":
                yield {"event": "error", "data": {"detail": item["error"]}}
                return
            elif item["type"] == "stats":
                answer = item["answer"]
                gen_stats = {k2: v2 for k2, v2 in item.items() if k2 not in ("type", "answer")}

        if persist_memory and answer:
            self.memory_agent.add_turn(cleaned, answer)

        total_ms = round((time.perf_counter() - t_start) * 1000.0, 1)
        timings = {
            "mode": mode,
            "embed_cache_hit": cache_hit,
            "embed_ms": round(embed_ms, 1),
            "search_ms": round(search_ms, 1),
            "prompt_build_ms": gen_stats.get("prompt_build_ms", 0.0),
            "ttft_ms": gen_stats.get("ttft_ms", 0.0),
            "generation_ms": gen_stats.get("generation_ms", 0.0),
            "total_ms": total_ms,
            "approx_tokens": gen_stats.get("approx_tokens", 0),
            "tokens_per_sec": gen_stats.get("tokens_per_sec", 0.0),
        }
        logger.info("chat_timings=%s", timings)
        yield {
            "event": "done",
            "data": {
                "answer": answer,
                "sources": sources,
                "source_details": source_details,
                "model": self.generation_agent.model_name,
                "timings": timings,
            },
        }

    def ingest_pdf(self, pdf_path: Union[str, Path]) -> AgentResult:
        """Delegate PDF ingestion to IngestionAgent."""
        return self.ingestion_agent.ingest_pdf(pdf_path)

    def ingest_urls(self, urls: List[str]) -> AgentResult:
        """Delegate URL ingestion to IngestionAgent."""
        return self.ingestion_agent.ingest_urls(urls)

    def get_history(self) -> List[Dict[str, str]]:
        """Return serialized conversation history."""
        return self.memory_agent.to_dicts()

    def list_sources(self) -> List[str]:
        """Return list of indexed document sources."""
        return self.vector_store.list_sources()

    def delete_source(self, source_name: str) -> int:
        """Delete a source from the vector store."""
        return self.vector_store.delete_source(source_name)

    def reset_conversation(self) -> None:
        """Clear saved conversation history."""
        self.memory_agent.clear()

    def run(self, payload: Dict[str, Any]) -> AgentResult:
        """Dispatch an orchestrator action ('ask', 'ingest_pdf', 'ingest_urls', 'history', 'reset')."""
        action = payload.get("action")
        if action == "ask":
            return self.ask(
                payload.get("question", ""),
                k=int(payload.get("k", settings.retrieval_top_k)),
            )
        if action == "ingest_pdf":
            return self.ingest_pdf(payload["path"])
        if action == "ingest_urls":
            return self.ingest_urls(payload.get("urls", []))
        if action == "history":
            return AgentResult.ok(data=self.get_history())
        if action == "reset":
            self.reset_conversation()
            return AgentResult.ok(data={"reset": True})
        return AgentResult.fail(f"Unsupported orchestrator action: {action!r}")
