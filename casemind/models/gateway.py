"""Layer 7: Local-only Ollama ModelGateway with JSON validation and retry."""

from typing import Any, Callable, Optional, Type, TypeVar
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

from casemind.config import settings

T = TypeVar("T", bound=BaseModel)

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


def assert_local_url(base_url: str) -> None:
    """Enforce local-only egress by rejecting non-loopback Ollama endpoints."""
    parsed = urlparse(base_url)
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            f"External model endpoint blocked by local-only policy: {base_url!r}"
        )


class ModelGateway:
    """Single gateway through which agents call local Ollama models."""

    def __init__(
        self,
        base_url: str = settings.ollama_base_url,
        chat_model: str = settings.ollama_chat_model,
        embed_model: str = settings.ollama_embed_model,
        temperature: float = 0.2,
    ) -> None:
        assert_local_url(base_url)
        self.base_url = base_url
        self.chat_model = chat_model
        self.embed_model = embed_model
        self.temperature = temperature

    def generate_json(
        self,
        prompt: str,
        schema: Type[T],
        *,
        invoke_fn: Optional[Callable[[str], str]] = None,
    ) -> T:
        """Call the model and validate JSON output against a Pydantic schema (1 retry)."""
        if invoke_fn is None:
            from langchain_ollama.chat_models import ChatOllama

            llm_kwargs: dict[str, Any] = {
                "model": self.chat_model,
                "base_url": self.base_url,
                "temperature": self.temperature,
                "format": "json",
            }
            if settings.ollama_num_gpu >= 0:
                llm_kwargs["num_gpu"] = settings.ollama_num_gpu
            llm = ChatOllama(**llm_kwargs)

            def _default_invoke(p: str) -> str:
                return str(llm.invoke(p).content)

            invoke_fn = _default_invoke

        raw = invoke_fn(prompt)
        try:
            return schema.model_validate_json(raw)
        except ValidationError as first_err:
            retry_prompt = (
                f"{prompt}\n\nPrevious output failed schema validation:\n{first_err}\n"
                "Return ONLY valid JSON matching the schema."
            )
            raw_retry = invoke_fn(retry_prompt)
            return schema.model_validate_json(raw_retry)
