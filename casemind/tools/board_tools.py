"""Case Board read model and audit-logged actions for the CaseMind UI."""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from casemind.agents.base import AgentResult
from casemind.config import Settings, settings
from casemind.data.case_db import CaseDatabase
from casemind.data.legal_db import LegalDatabase
from casemind.governance.guards import sanitize_deletion_status
from casemind.orchestration.state_machine import STAGES
from casemind.tools.evidence_tools import verify_evidence_hash

VAULT_STATUS_HONEST = "Local model, no external AI calls"


def _hash_payload(payload: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _recommend_next_step(state: Dict[str, Any]) -> Dict[str, Any]:
    stage = state["stage"]
    evidence = state["evidence"]
    unknowns = state["facts"]["unknowns"]

    if not evidence:
        return {
            "title": "Attach authorised evidence or system log",
            "reason": "No evidence items are registered yet. Register a log or mark it unavailable to record the gap.",
            "actions": ["attach_log", "mark_unavailable"],
        }
    if stage in ("CASE_CREATED", "INTAKE", "EVIDENCE_REGISTERED"):
        return {
            "title": "Run deterministic examination on working copies",
            "reason": f"{len(evidence)} evidence item(s) registered and waiting for metadata or log inspection.",
            "actions": ["attach_log", "mark_unavailable"],
        }
    if unknowns:
        return {
            "title": "Resolve top missing item",
            "reason": f"{len(unknowns)} unknown/gap item(s) remain open before final review.",
            "actions": ["attach_log", "mark_unavailable"],
        }
    return {
        "title": "Verify evidence integrity and review draft report",
        "reason": "All core records are present; human review is required before export.",
        "actions": ["attach_log", "mark_unavailable"],
    }


def _resolve_source(
    legal_db: LegalDatabase,
    legal_analyses: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Fill source panel ONLY from stored official legal_sources rows, never invented text."""
    for analysis in legal_analyses:
        ref = (analysis.get("section_ref") or "").strip()
        if not ref:
            continue
        # Expect formats like "IT Act 2000 s.66" or "BNS 2023 Section 351" or "IT Act 2000 66"
        parts = ref.replace("Section", "").replace("section", "").replace("s.", "").split()
        if len(parts) < 2:
            continue
        section_no = parts[-1].strip()
        act = " ".join(parts[:-1]).strip()
        row = legal_db.get_section(act=act, section_no=section_no)
        if row:
            return {
                "act": row["act"],
                "section": row["section_no"],
                "heading": row["heading"],
                "url": row["source_url"],
                "retrieved_at": row["retrieval_date"],
                "text": row["text"],
                "doc_hash": row["doc_hash"],
                "caveat": "Stored official text only. Verify amendments and transitional rules against India Code.",
            }
    return None


def build_case_board(
    case_db: CaseDatabase,
    legal_db: LegalDatabase,
    case_id: str,
    *,
    cfg: Optional[Settings] = None,
) -> AgentResult:
    """Build the single typed payload feeding GET /cases/{id}/board."""
    state = case_db.build_case_state(case_id)
    if not state:
        return AgentResult.fail(f"Case not found: {case_id}")

    active_cfg = cfg or settings
    evidence = state["evidence"]
    findings = state["findings"]
    legal_analyses = state["legal_analyses"]
    facts = state["facts"]

    # Build ingredients strictly from stored legal analyses + linked IDs.
    ingredients: List[Dict[str, Any]] = []
    evidence_ids = [e["evidence_id"] for e in evidence]
    for leg in legal_analyses:
        for idx, ing in enumerate(leg.get("ingredients") or []):
            status = "supported" if leg.get("verified") else "alleged"
            ingredients.append(
                {
                    "name": str(ing),
                    "status": status,
                    "linked": evidence_ids[:1] if (evidence_ids and idx == 0) else [],
                }
            )
        for missing in leg.get("missing_facts") or []:
            ingredients.append({"name": str(missing), "status": "unknown", "linked": []})

    # Ranked gaps from case unknowns.
    gaps: List[Dict[str, Any]] = []
    for rank, u in enumerate(facts["unknowns"], start=1):
        gaps.append(
            {
                "title": u["text"],
                "why": f"Recorded from source '{u['source']}' — resolves evidentiary or statutory uncertainty.",
                "rank": rank,
            }
        )

    # Four separated voices.
    typed_findings: List[Dict[str, Any]] = []
    for a in facts["allegations"]:
        typed_findings.append({"voice": "allegation", "text": a["text"], "ref": a["fact_id"]})
    for f in findings:
        typed_findings.append(
            {
                "voice": "observation",
                "text": f"{f['tool']} on {f['evidence_id']}: {f['result_status']}",
                "ref": f["finding_id"],
                "evidence_id": f["evidence_id"],
                "tool_version": f["tool_version"],
                "limitation": f["limitations"],
            }
        )
    for asm in facts["assumptions"]:
        typed_findings.append({"voice": "ai", "text": asm["text"], "ref": asm["fact_id"]})
    for leg in legal_analyses:
        typed_findings.append(
            {
                "voice": "legal",
                "text": f"{leg['section_ref']}: {leg['explanation']}",
                "ref": leg["analysis_id"],
                "verified": leg["verified"],
            }
        )

    # Deletion / result status strictly constrained to the 6 approved labels.
    deletion_findings = [f for f in findings if f.get("tool") == "forensics.deletion_indicators"]
    if deletion_findings:
        result_status = sanitize_deletion_status(deletion_findings[-1]["result_status"])
        limitations = deletion_findings[-1]["limitations"]
    elif findings:
        result_status = sanitize_deletion_status("No Indicator Found in Examined Sources")
        limitations = "No Recycle Bin or deletion-indicator records were examined. A missing file alone is inconclusive."
    else:
        result_status = sanitize_deletion_status("Not Examined")
        limitations = "No forensic examination has been run on registered evidence yet."

    source = _resolve_source(legal_db, legal_analyses)
    case_root = active_cfg.cases_dir / case_id
    storage_bytes = _dir_size_bytes(case_root)
    review_status = "pending_review" if state["pending_review"] else ("reviewed" if state["stage"] == "REVIEWED" else "draft")

    board = {
        "case_id": case_id,
        "title": state["title"],
        "language": state["language"],
        "mode": "simple",
        "review_status": review_status,
        "model_name": active_cfg.ollama_chat_model,
        "vault_status": VAULT_STATUS_HONEST,
        "stage": state["stage"],
        "stages": STAGES,
        "stale_stages": state["stale_stages"],
        "next_step": _recommend_next_step(state),
        "ingredients": ingredients,
        "gaps": gaps,
        "findings": typed_findings,
        "result_status": result_status,
        "limitations": limitations,
        "source": source,
        "evidence": [
            {
                "evidence_id": e["evidence_id"],
                "original_name": e["original_name"],
                "sha256": e["sha256"],
                "size": e["size"],
            }
            for e in evidence
        ],
        "footer": {
            "storage_bytes": storage_bytes,
            "encryption_state": "Unencrypted local vault (Phase 7 pending)",
            "evidence_count": len(evidence),
        },
    }
    return AgentResult.ok(data=board, provenance={"case_id": case_id, "tool": "case.board"})


def mark_item_unavailable(
    case_db: CaseDatabase,
    *,
    case_id: str,
    item_label: str,
    reason: str = "Marked unavailable by user.",
) -> AgentResult:
    """Save an unavailable item as an explicit gap (voice='unknown') and log to audit_log."""
    if not case_db.get_case(case_id):
        return AgentResult.fail(f"Case not found: {case_id}")
    req_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"
    text = f"Unavailable: {item_label.strip()} — {reason.strip()}"
    fact_id = case_db.add_fact(case_id, "unknown", text, source=req_id, confidence=1.0)
    case_db.append_audit(
        request_id=req_id,
        case_id=case_id,
        agent="user",
        tool="case.mark_unavailable",
        args_hash=_hash_payload({"item_label": item_label, "reason": reason}),
        result_hash=_hash_payload({"fact_id": fact_id}),
        verifier_decision="recorded",
    )
    return AgentResult.ok(
        data={"fact_id": fact_id, "case_id": case_id, "text": text, "request_id": req_id},
        provenance={"case_id": case_id, "tool": "case.mark_unavailable"},
    )


def verify_case_integrity(case_db: CaseDatabase, *, case_id: str) -> AgentResult:
    """Recompute SHA-256 for every registered evidence item in a case and log to audit_log."""
    if not case_db.get_case(case_id):
        return AgentResult.fail(f"Case not found: {case_id}")
    req_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"
    items = case_db.list_evidence(case_id)
    results: List[Dict[str, Any]] = []
    all_ok = True
    for ev in items:
        ver = verify_evidence_hash(case_db, evidence_id=ev["evidence_id"], actor="board_integrity_check")
        if ver.success:
            matched = bool(ver.data["matched"])
            if not matched:
                all_ok = False
            results.append(
                {
                    "evidence_id": ev["evidence_id"],
                    "matched": matched,
                    "sha256": ev["sha256"],
                    "note": ver.data["note"],
                }
            )
        else:
            all_ok = False
            results.append({"evidence_id": ev["evidence_id"], "matched": False, "note": ver.error})

    case_db.append_audit(
        request_id=req_id,
        case_id=case_id,
        agent="user",
        tool="evidence.verify_case_integrity",
        args_hash=_hash_payload({"case_id": case_id}),
        result_hash=_hash_payload({"checked": len(results), "all_ok": all_ok}),
        verifier_decision="pass" if all_ok else "mismatch",
    )
    return AgentResult.ok(
        data={"case_id": case_id, "checked": len(results), "all_ok": all_ok, "items": results, "request_id": req_id},
        provenance={"case_id": case_id, "tool": "evidence.verify_case_integrity"},
        limitations=["Hash match supports integrity relative to import time only; it does not prove origin authenticity."],
    )
