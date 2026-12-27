"""Explicit 7-stage CaseMind case state machine with backward invalidation."""

from typing import Dict, List, Set

from casemind.data.case_db import CaseDatabase

STAGES: List[str] = [
    "CASE_CREATED",
    "INTAKE",
    "EVIDENCE_REGISTERED",
    "EXAMINED",
    "LEGAL_ANALYSED",
    "REPORT_DRAFTED",
    "REVIEWED",
]

STAGE_INDEX: Dict[str, int] = {stage: idx for idx, stage in enumerate(STAGES)}

ALLOWED_AGENTS_BY_STAGE: Dict[str, Set[str]] = {
    "CASE_CREATED": {"supervisor"},
    "INTAKE": {"intake_agent", "verifier_agent"},
    "EVIDENCE_REGISTERED": {"evidence_agent", "verifier_agent"},
    "EXAMINED": {"forensics_agent", "timeline_agent", "verifier_agent"},
    "LEGAL_ANALYSED": {"legal_research_agent", "verifier_agent"},
    "REPORT_DRAFTED": {"report_agent", "verifier_agent"},
    "REVIEWED": set(),
}


class CaseStateMachine:
    """Drives valid stage transitions and invalidates downstream stages when moving backwards."""

    def __init__(self, case_db: CaseDatabase) -> None:
        self.case_db = case_db

    def transition(self, case_id: str, target_stage: str) -> Dict[str, object]:
        if target_stage not in STAGE_INDEX:
            raise ValueError(f"Unknown stage: {target_stage!r}")
        case = self.case_db.get_case(case_id)
        if not case:
            raise ValueError(f"Case not found: {case_id!r}")

        current = case["stage"]
        cur_idx = STAGE_INDEX[current]
        tgt_idx = STAGE_INDEX[target_stage]

        stale = list(case["stale_stages"])
        if tgt_idx < cur_idx:
            # Moving backwards invalidates every stage after target_stage.
            stale = STAGES[tgt_idx + 1 : cur_idx + 1]
        elif tgt_idx > cur_idx + 1:
            raise ValueError(
                f"Cannot skip stages from {current!r} directly to {target_stage!r}."
            )
        else:
            stale = [s for s in stale if s != target_stage]

        self.case_db.update_case_stage(case_id, target_stage, stale_stages=stale)
        return {"case_id": case_id, "previous": current, "stage": target_stage, "stale_stages": stale}

    def allowed_agents(self, stage: str) -> Set[str]:
        return set(ALLOWED_AGENTS_BY_STAGE.get(stage, set()))
