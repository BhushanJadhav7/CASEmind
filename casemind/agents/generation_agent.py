"""Generation agent for prompt formatting and local Ollama LLM inference."""

import time
from typing import Any, Dict, Iterator, Optional, Tuple

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama.chat_models import ChatOllama

from casemind.agents.base import AgentResult, BaseAgent
from casemind.agents.prompts import load_prompt
from casemind.config import settings


def _approx_tokens(text: str) -> int:
    """Rough token estimate (~4 chars/token) used when model metadata is absent."""
    return max(1, (len(text) + 3) // 4) if text else 0


class GenerationAgent(BaseAgent):
    """Generates grounded answers using the configured local Ollama chat model."""

    name = "generation_agent"

    def __init__(
        self,
        model: str = settings.ollama_chat_model,
        base_url: str = settings.ollama_base_url,
        num_gpu: int = settings.ollama_num_gpu,
        temperature: float = 0.2,
        template: Optional[str] = None,
        keep_alive: Optional[int] = settings.ollama_keep_alive,
        num_ctx: Optional[int] = settings.ollama_num_ctx,
        num_predict: Optional[int] = settings.ollama_num_predict,
    ) -> None:
        llm_kwargs: Dict[str, Any] = {
            "model": model,
            "base_url": base_url,
            "temperature": temperature,
        }
        if num_gpu >= 0:
            llm_kwargs["num_gpu"] = num_gpu
        if keep_alive is not None:
            llm_kwargs["keep_alive"] = keep_alive
        if num_ctx and num_ctx > 0:
            llm_kwargs["num_ctx"] = num_ctx
        if num_predict and num_predict > 0:
            llm_kwargs["num_predict"] = num_predict

        self.model_name = model
        self.template = template if template is not None else load_prompt("rag_answer")
        self.llm = ChatOllama(**llm_kwargs)
        self.prompt = ChatPromptTemplate.from_template(self.template)
        self.chain = self.prompt | self.llm | StrOutputParser()

    def build_messages(self, payload: Dict[str, Any]) -> Tuple[Any, float]:
        """Format prompt messages and return (messages, prompt_build_ms)."""
        t0 = time.perf_counter()
        msgs = self.prompt.format_messages(
            system_prompt=payload.get("system_prompt") or "",
            chat_history=payload.get("chat_history") or "None",
            context=payload.get("context") or "No relevant context retrieved.",
            question=(payload.get("question") or "").strip(),
        )
        return msgs, (time.perf_counter() - t0) * 1000.0

    def stream_tokens(self, payload: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
        """Yield token chunks and a final timing summary dict."""
        question = (payload.get("question") or "").strip()
        if not question:
            yield {"type": "error", "error": "Question cannot be empty."}
            return

        msgs, prompt_build_ms = self.build_messages(payload)
        t_gen0 = time.perf_counter()
        ttft_ms: Optional[float] = None
        chunks: list[str] = []
        try:
            for chunk in self.llm.stream(msgs):
                text = getattr(chunk, "content", "") or ""
                if not text:
                    continue
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t_gen0) * 1000.0
                chunks.append(text)
                yield {"type": "token", "text": text}
            gen_ms = (time.perf_counter() - t_gen0) * 1000.0
            full = "".join(chunks).strip()
            toks = _approx_tokens(full)
            tps = toks / (gen_ms / 1000.0) if gen_ms > 0 else 0.0
            yield {
                "type": "stats",
                "answer": full,
                "prompt_build_ms": round(prompt_build_ms, 1),
                "ttft_ms": round(ttft_ms if ttft_ms is not None else gen_ms, 1),
                "generation_ms": round(gen_ms, 1),
                "approx_tokens": toks,
                "tokens_per_sec": round(tps, 1),
            }
        except Exception as exc:
            yield {"type": "error", "error": f"Generation failed: {exc}"}

    def run(self, payload: Dict[str, Any]) -> AgentResult:
        """Generate an answer from question, retrieved context, and chat history."""
        question = (payload.get("question") or "").strip()
        if not question:
            return AgentResult.fail("Question cannot be empty.")

        answer = ""
        stats: Dict[str, Any] = {}
        for item in self.stream_tokens(payload):
            if item["type"] == "error":
                return AgentResult.fail(item["error"])
            if item["type"] == "stats":
                answer = item["answer"]
                stats = {k: v for k, v in item.items() if k not in ("type", "answer")}

        return AgentResult.ok(
            data=answer,
            provenance={"model": self.model_name},
            model=self.model_name,
            **stats,
        )
