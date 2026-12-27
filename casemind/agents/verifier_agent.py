"""Verifier Agent: independent governance check returning pass, revise, or block."""

from typing import Any, Dict, List, Set

from casemind.agents.base import AgentResult, BaseAgent
from casemind.agents.prompts import load_prompt
from casemind.governance.guards import (
    check_citations,
    check_forbidden_claims,
    sanitize_deletion_status,
)


class VerifierAgent(BaseAgent):
    """Checks draft answers for citation validity, forbidden claims, and approved status labels."""

    name = "verifier_agent"

    def __init__(self) -> None:
        self.system_prompt = load_prompt("verifier")

    def verify(
        self,
        *,
        draft: str,
        valid_labels: Set[str],
        deletion_statuses: List[str] | None = None,
    ) -> AgentResult:
        citation_issues = check_citations(draft, valid_labels)
        claim_issues = check_forbidden_claims(draft)
        issues = citation_issues + claim_issues

        sanitized_statuses = [
            sanitize_deletion_status(s) for s in (deletion_statuses or [])
        ]

        if citation_issues:
            decision = "block"
        elif claim_issues:
            decision = "revise"
        else:
            decision = "pass"

        return AgentResult.ok(
            data={
                "decision": decision,
                "issues": issues,
                "sanitized_statuses": sanitized_statuses,
            },
            provenance={"agent": self.name},
        )

    def run(self, payload: Dict[str, Any]) -> AgentResult:
        draft = payload.get("draft", "")
        valid_labels = set(payload.get("valid_labels") or [])
        deletion_statuses = payload.get("deletion_statuses") or []
        return self.verify(
            draft=draft,
            valid_labels=valid_labels,
            deletion_statuses=deletion_statuses,
        )
