"""Central typed ToolRegistry enforcing allow-lists, Pydantic validation, and audit logging."""

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Set, Type

from pydantic import BaseModel, ValidationError

from casemind.agents.base import AgentResult
from casemind.data.case_db import CaseDatabase


def _stable_hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    input_model: Type[BaseModel]
    func: Callable[[BaseModel], AgentResult]
    allowed_agents: Set[str]
    description: str = ""


class ToolRegistry:
    """Executes only registered, schema-validated tools permitted for the calling agent."""

    def __init__(self, case_db: Optional[CaseDatabase] = None) -> None:
        self._tools: Dict[str, ToolSpec] = {}
        self.case_db = case_db

    def register(
        self,
        *,
        name: str,
        input_model: Type[BaseModel],
        func: Callable[[BaseModel], AgentResult],
        allowed_agents: Set[str],
        description: str = "",
    ) -> None:
        if "shell" in name.lower():
            raise ValueError("Shell execution tools are forbidden in CaseMind.")
        self._tools[name] = ToolSpec(
            name=name,
            input_model=input_model,
            func=func,
            allowed_agents=set(allowed_agents),
            description=description,
        )

    def list_tools(self) -> Dict[str, Dict[str, Any]]:
        return {
            name: {
                "description": spec.description,
                "allowed_agents": sorted(spec.allowed_agents),
            }
            for name, spec in sorted(self._tools.items())
        }

    def execute(
        self,
        *,
        agent: str,
        tool_name: str,
        args: Dict[str, Any],
        request_id: str = "req",
        case_id: Optional[str] = None,
    ) -> AgentResult:
        args_hash = _stable_hash(args)
        spec = self._tools.get(tool_name)
        if spec is None:
            result = AgentResult.fail(f"Unknown or unregistered tool: {tool_name!r}")
            self._audit(request_id, case_id, agent, tool_name, args_hash, result, "blocked")
            return result

        if agent not in spec.allowed_agents:
            result = AgentResult.fail(
                f"Agent {agent!r} is not allowed to call tool {tool_name!r}."
            )
            self._audit(request_id, case_id, agent, tool_name, args_hash, result, "denied")
            return result

        try:
            validated = spec.input_model.model_validate(args)
        except ValidationError as exc:
            result = AgentResult.fail(f"Invalid arguments for {tool_name!r}: {exc}")
            self._audit(request_id, case_id, agent, tool_name, args_hash, result, "invalid_args")
            return result

        result = spec.func(validated)
        self._audit(request_id, case_id, agent, tool_name, args_hash, result, None)
        return result

    def _audit(
        self,
        request_id: str,
        case_id: Optional[str],
        agent: str,
        tool_name: str,
        args_hash: str,
        result: AgentResult,
        verifier_decision: Optional[str],
    ) -> None:
        if self.case_db is None:
            return
        res_hash = _stable_hash({"status": result.status, "data": result.data, "error": result.error})
        self.case_db.append_audit(
            request_id=request_id,
            case_id=case_id,
            agent=agent,
            tool=tool_name,
            args_hash=args_hash,
            result_hash=res_hash,
            verifier_decision=verifier_decision,
        )
