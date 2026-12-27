"""Loader for versioned agent prompt files."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    """Load a prompt template by stem or filename from the prompts directory."""
    filename = name if name.endswith(".md") else f"{name}.md"
    path = (PROMPTS_DIR / filename).resolve()
    if path.parent != PROMPTS_DIR:
        raise ValueError(f"Invalid prompt name: {name!r}")
    if not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8").strip()
