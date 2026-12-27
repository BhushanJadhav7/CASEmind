"""Phase 0 smoke tests for the CaseMind package."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from casemind.agents.base import AgentResult
from casemind.agents.memory_agent import MemoryAgent
from casemind.agents.prompts import load_prompt
from casemind.config import Settings
from casemind.gateway.main import app as api_app
from casemind.gateway.main import get_orchestrator
from casemind.interface.app import app as web_app


def test_prompts_load_from_files() -> None:
    system_prompt = load_prompt("system_rag")
    answer_template = load_prompt("rag_answer")
    assert "CaseMind" in system_prompt
    assert "{question}" in answer_template
    assert "{context}" in answer_template


def test_load_prompt_rejects_traversal() -> None:
    with pytest.raises(ValueError):
        load_prompt("../base")


def test_agent_result_envelope_fields() -> None:
    ok = AgentResult.ok(
        data={"answer": "hi"},
        provenance={"sources": ["doc.pdf"]},
        limitations=["Draft only"],
        model="qwen2.5:7b",
    )
    assert ok.success is True
    assert ok.status == "ok"
    assert ok.provenance == {"sources": ["doc.pdf"]}
    assert ok.limitations == ["Draft only"]
    assert ok.metadata["model"] == "qwen2.5:7b"

    fail = AgentResult.fail("boom")
    assert fail.success is False
    assert fail.status == "error"
    assert fail.error == "boom"


def test_ensure_case_directories_isolated(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path, cases_dir=tmp_path / "cases")
    layout = cfg.ensure_case_directories("CM-2026-0001")
    for key in ("root", "evidence", "working", "reports"):
        assert layout[key].is_dir()

    with pytest.raises(ValueError):
        cfg.ensure_case_directories("../escape")


def test_memory_agent_uses_file_prompt(tmp_path: Path) -> None:
    agent = MemoryAgent(state_file=tmp_path / "conversation.json")
    assert "CaseMind" in agent.system_prompt
    agent.add_turn("Hello", "Hi there")
    assert len(agent.to_dicts()) == 2
    agent.clear()
    assert agent.to_dicts() == []


def test_gateway_health_with_mocked_orchestrator() -> None:
    fake_orch = MagicMock()
    fake_orch.generation_agent.model_name = "qwen2.5:7b"
    fake_orch.vector_store.embedding_model = "bge-m3"
    fake_orch.vector_store.count.return_value = 3

    api_app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    try:
        client = TestClient(api_app)
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {
            "status": "ok",
            "chat_model": "qwen2.5:7b",
            "embed_model": "bge-m3",
            "indexed_chunks": 3,
        }
    finally:
        api_app.dependency_overrides.clear()


def test_interface_renders_index() -> None:
    client = web_app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"RAG Studio" in resp.data
