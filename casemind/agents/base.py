"""Base contract and uniform result envelope for CaseMind agents and tools."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class AgentResult:
    """Standardized response envelope returned by every layer agent/tool.

    Follows the architecture contract: status (via success), data,
    provenance, limitations, and optional error/metadata.
    """

    success: bool
    data: Any = None
    error: Optional[str] = None
    provenance: Dict[str, Any] = field(default_factory=dict)
    limitations: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        """Human-readable status derived from success flag."""
        return "ok" if self.success else "error"

    @classmethod
    def ok(
        cls,
        data: Any = None,
        *,
        provenance: Optional[Dict[str, Any]] = None,
        limitations: Optional[List[str]] = None,
        **metadata: Any,
    ) -> "AgentResult":
        """Create a successful AgentResult envelope."""
        return cls(
            success=True,
            data=data,
            error=None,
            provenance=provenance or {},
            limitations=limitations or [],
            metadata=metadata,
        )

    @classmethod
    def fail(
        cls,
        error: str,
        *,
        provenance: Optional[Dict[str, Any]] = None,
        limitations: Optional[List[str]] = None,
        **metadata: Any,
    ) -> "AgentResult":
        """Create a failed AgentResult envelope."""
        return cls(
            success=False,
            data=None,
            error=error,
            provenance=provenance or {},
            limitations=limitations or [],
            metadata=metadata,
        )


class BaseAgent(ABC):
    """Abstract base class that all specialized layer agents implement."""

    name: str = "base_agent"

    @abstractmethod
    def run(self, payload: Any) -> AgentResult:
        """Execute this agent's primary responsibility on the given payload."""
        raise NotImplementedError
