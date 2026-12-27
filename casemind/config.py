"""Centralized CaseMind configuration and per-case directory management."""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

_CASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _parse_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_keep_alive_seconds(value: str, default: int = 1800) -> int:
    """Convert Ollama keep_alive strings like '30m', '1h', '90s', or '1800' to integer seconds."""
    if value is None:
        return default
    raw = str(value).strip().lower()
    if not raw:
        return default
    if raw.endswith("h") and raw[:-1].isdigit():
        return int(raw[:-1]) * 3600
    if raw.endswith("m") and raw[:-1].isdigit():
        return int(raw[:-1]) * 60
    if raw.endswith("s") and raw[:-1].isdigit():
        return int(raw[:-1])
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from .env with safe local-first defaults."""

    # Ollama (L7 — local-only by default)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_chat_model: str = os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:7b")
    ollama_embed_model: str = os.getenv("OLLAMA_EMBED_MODEL", "mxbai-embed-large")
    ollama_fallback_embed_model: str = os.getenv("OLLAMA_FALLBACK_EMBED_MODEL", "bge-m3")
    ollama_num_gpu: int = int(os.getenv("OLLAMA_NUM_GPU", "-1"))
    ollama_keep_alive: int = _parse_keep_alive_seconds(os.getenv("OLLAMA_KEEP_ALIVE", "30m"))
    ollama_embed_keep_alive: int = _parse_keep_alive_seconds(
        os.getenv("OLLAMA_EMBED_KEEP_ALIVE", "30m")
    )
    ollama_num_ctx: int = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
    ollama_num_predict: int = int(os.getenv("OLLAMA_NUM_PREDICT", "512"))
    warmup_on_startup: bool = _parse_bool(os.getenv("WARMUP_ON_STARTUP", "true"), default=True)

    # Prompt diet & cache budgets
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "4"))
    max_history_chars: int = int(os.getenv("MAX_HISTORY_CHARS", "1800"))
    max_context_chars: int = int(os.getenv("MAX_CONTEXT_CHARS", "4000"))
    summary_context_chars: int = int(os.getenv("SUMMARY_CONTEXT_CHARS", "6000"))
    embed_cache_size: int = int(os.getenv("EMBED_CACHE_SIZE", "128"))

    # Storage & Chunking (L6)
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "50"))
    retrieval_top_k: int = int(os.getenv("RETRIEVAL_TOP_K", "4"))
    data_dir: Path = _resolve_path(os.getenv("DATA_DIR", "data"))
    cases_dir: Path = _resolve_path(os.getenv("CASES_DIR", "data/cases"))
    vector_store_dir: Path = _resolve_path(os.getenv("VECTOR_STORE_DIR", "data/faiss_index"))
    upload_dir: Path = _resolve_path(os.getenv("UPLOAD_DIR", "data/uploads"))
    conversation_file: Path = _resolve_path(os.getenv("CONVERSATION_FILE", "data/conversation.json"))

    # Prompts (L4)
    prompts_dir: Path = PROJECT_ROOT / "casemind" / "agents" / "prompts"

    # FastAPI Gateway (L2)
    api_host: str = os.getenv("API_HOST", "127.0.0.1")
    api_port: int = int(os.getenv("API_PORT", "8000"))
    cors_origins_raw: str = os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:5000,http://localhost:5000"
    )

    # Flask Prototype UI (L1)
    flask_host: str = os.getenv("FLASK_HOST", "127.0.0.1")
    flask_port: int = int(os.getenv("FLASK_PORT", "5000"))
    api_base_url: str = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        """Create shared runtime data directories if they do not exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        self.vector_store_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.conversation_file.parent.mkdir(parents=True, exist_ok=True)

    def ensure_case_directories(self, case_id: str) -> Dict[str, Path]:
        """Create and return the isolated folder layout for a single case."""
        if not _CASE_ID_RE.match(case_id):
            raise ValueError(f"Invalid case_id: {case_id!r}")

        case_root = self.cases_dir / case_id
        layout = {
            "root": case_root,
            "evidence": case_root / "evidence",
            "working": case_root / "working",
            "reports": case_root / "reports",
        }
        for folder in layout.values():
            folder.mkdir(parents=True, exist_ok=True)
        return layout


settings = Settings()
