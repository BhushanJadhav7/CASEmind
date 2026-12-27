"""Tests for SSE streaming, abort handling, summary-mode routing, LRU cache, and source deletion."""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from langchain_core.documents import Document

from casemind.agents.base import AgentResult
from casemind.data.vector_store import VectorStore
from casemind.gateway.main import app as api_app
from casemind.gateway.main import get_orchestrator
from casemind.orchestration.orchestrator import OrchestratorAgent, is_summary_request


def _parse_sse(raw: str) -> list[str]:
    events = []
    for block in raw.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("event:"):
                events.append(line.split(":", 1)[1].strip())
    return events


def test_summary_mode_detection() -> None:
    assert is_summary_request("Summarize the PDF")
    assert is_summary_request("summarise the whole document")
    assert is_summary_request("Give a summary")
    assert not is_summary_request("What is Section 66 of the IT Act?")


def test_sse_stream_event_order_and_headers() -> None:
    fake_orch = MagicMock()
    fake_orch.ask_stream.return_value = iter(
        [
            {"event": "stage", "data": {"stage": "retrieving", "label": "Searching documents"}},
            {"event": "sources", "data": {"sources": ["a.pdf"], "source_details": []}},
            {"event": "stage", "data": {"stage": "generating", "label": "Writing answer"}},
            {"event": "token", "data": {"text": "Hello "}},
            {"event": "token", "data": {"text": "world"}},
            {"event": "done", "data": {"answer": "Hello world", "sources": ["a.pdf"], "timings": {}}},
        ]
    )

    api_app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    try:
        client = TestClient(api_app)
        resp = client.post("/chat/stream", json={"question": "Hi"})
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        assert resp.headers.get("x-accel-buffering") == "no"
        assert resp.headers.get("cache-control") == "no-cache"
        assert _parse_sse(resp.text) == ["stage", "sources", "stage", "token", "token", "done"]
    finally:
        api_app.dependency_overrides.clear()


def test_stream_abort_early_exit() -> None:
    fake_orch = MagicMock()

    def infinite_stream(_q: str, k: int = 4):
        yield {"event": "stage", "data": {"stage": "generating", "label": "Writing answer"}}
        for i in range(100):
            yield {"event": "token", "data": {"text": f"t{i} "}}

    fake_orch.ask_stream.side_effect = infinite_stream
    api_app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    try:
        client = TestClient(api_app)
        with client.stream("POST", "/chat/stream", json={"question": "Hi"}) as resp:
            assert resp.status_code == 200
            it = resp.iter_lines()
            first_line = next(it)
            assert first_line.startswith("event: stage")
    finally:
        api_app.dependency_overrides.clear()


def test_summary_mode_routes_without_embedding() -> None:
    fake_store = MagicMock()
    fake_store.count.return_value = 2
    fake_store.vector_store = SimpleNamespace(
        docstore=SimpleNamespace(
            _dict={
                "1": Document(page_content="Intro content", metadata={"source": "doc.pdf", "page": 0}),
                "2": Document(page_content="Conclusion content", metadata={"source": "doc.pdf", "page": 4}),
            }
        )
    )
    fake_retrieval = MagicMock()
    fake_memory = MagicMock()
    fake_memory.format_recent.return_value = "None"
    fake_memory.system_prompt = "sys"
    fake_gen = MagicMock()
    fake_gen.model_name = "qwen2.5:7b"
    fake_gen.stream_tokens.return_value = iter(
        [
            {"type": "token", "text": "Summary"},
            {"type": "stats", "answer": "Summary", "prompt_build_ms": 0.1, "ttft_ms": 5.0, "generation_ms": 10.0, "approx_tokens": 2, "tokens_per_sec": 200.0},
        ]
    )

    orch = OrchestratorAgent(
        vector_store=fake_store,
        ingestion_agent=MagicMock(),
        retrieval_agent=fake_retrieval,
        memory_agent=fake_memory,
        generation_agent=fake_gen,
    )
    events = list(orch.ask_stream("Summarize the PDF", persist_memory=False))
    assert events[0]["event"] == "stage"
    assert events[0]["data"]["stage"] == "summarising"
    fake_retrieval.retrieve.assert_not_called()
    assert events[-1]["event"] == "done"
    assert events[-1]["data"]["timings"]["mode"] == "summary"


def test_embedding_lru_cache_hit() -> None:
    store = VectorStore.__new__(VectorStore)
    store.cache_size = 4
    store._embed_cache = __import__("collections").OrderedDict()
    store._lock = __import__("threading").RLock()
    store.embeddings = MagicMock()
    store.embeddings.embed_query.return_value = [0.1, 0.2, 0.3]

    vec1, _, hit1 = store.embed_query_timed("What is SAFER?")
    vec2, _, hit2 = store.embed_query_timed("what is safer?  ")
    assert vec1 == vec2 == [0.1, 0.2, 0.3]
    assert hit1 is False
    assert hit2 is True
    assert store.embeddings.embed_query.call_count == 1


def test_delete_source_endpoint() -> None:
    fake_orch = MagicMock()
    fake_orch.delete_source.side_effect = lambda name: 5 if name == "doc.pdf" else 0
    fake_orch.vector_store.count.return_value = 0

    api_app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    try:
        client = TestClient(api_app)
        ok = client.delete("/sources/doc.pdf")
        assert ok.status_code == 200
        assert ok.json()["chunks_removed"] == 5

        missing = client.delete("/sources/missing.pdf")
        assert missing.status_code == 404
    finally:
        api_app.dependency_overrides.clear()


def test_background_ingest_status_endpoint() -> None:
    fake_orch = MagicMock()
    fake_orch.ingest_pdf.return_value = AgentResult.ok(
        data={"source": "sample.pdf", "chunks_added": 4, "pages": 1}
    )

    api_app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    try:
        client = TestClient(api_app)
        resp = client.post(
            "/ingest/pdf/async",
            files=[("files", ("sample.pdf", b"%PDF-1.4 fake", "application/pdf"))],
        )
        assert resp.status_code == 200
        job_id = resp.json()["job_id"]

        status = {}
        for _ in range(20):
            sr = client.get(f"/ingest/status/{job_id}")
            assert sr.status_code == 200
            status = sr.json()
            if status["status"] == "done":
                break
            time.sleep(0.05)
        assert status["status"] == "done"
        assert status["chunks_added"] == 4
    finally:
        api_app.dependency_overrides.clear()
