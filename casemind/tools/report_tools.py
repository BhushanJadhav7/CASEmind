"""Report tools (L5): assemble four-voice draft reports exclusively from stored records."""

from typing import Any, Dict, List, Optional

from casemind.agents.base import AgentResult
from casemind.config import Settings, settings
from casemind.data.case_db import CaseDatabase


def collect_report_data(case_db: CaseDatabase, *, case_id: str) -> AgentResult:
    """Collect stored records with the four voices kept strictly separate."""
    state = case_db.build_case_state(case_id)
    if not state:
        return AgentResult.fail(f"Case not found: {case_id}")

    timeline = case_db.list_timeline_events(case_id)
    sections = {
        "allegations": state["facts"]["allegations"],
        "technical_observations": state["findings"],
        "ai_interpretation": state["facts"]["assumptions"],
        "legal_explanation": state["legal_analyses"],
        "unknowns_and_gaps": state["facts"]["unknowns"],
        "evidence_register": state["evidence"],
        "timeline": timeline,
        "pending_review": state["pending_review"],
    }
    return AgentResult.ok(
        data={"case_id": case_id, "stage": state["stage"], "sections": sections},
        provenance={"case_id": case_id, "tool": "report.collect"},
        limitations=["DRAFT — requires qualified human/professional review before external use."],
    )


def _render_markdown(case_title: str, case_id: str, stage: str, sections: Dict[str, Any]) -> str:
    lines: List[str] = [
        f"# CaseMind Combined Report Draft — {case_title} (`{case_id}`)",
        "",
        "> **Status:** DRAFT — Pending human and professional review.",
        f"> **Case stage:** `{stage}`",
        "",
        "## 1. User Allegations (Unverified Claims)",
    ]
    if sections["allegations"]:
        lines.extend(f"- {a['text']} *(source: {a['source']})*" for a in sections["allegations"])
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 2. Technical Observations (Deterministic Tool Output)"])
    if sections["technical_observations"]:
        for f in sections["technical_observations"]:
            lines.append(
                f"- **{f['evidence_id']}** | `{f['tool']}` v{f['tool_version']} | "
                f"status: `{f['result_status']}` | limitation: {f['limitations']}"
            )
    else:
        lines.append("- No forensic findings recorded.")

    lines.extend(["", "## 3. AI Interpretation / Assumptions"])
    if sections["ai_interpretation"]:
        lines.extend(f"- {a['text']}" for a in sections["ai_interpretation"])
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 4. Legal Explanation (Possible Applicability Only)"])
    if sections["legal_explanation"]:
        for leg in sections["legal_explanation"]:
            flag = "verified" if leg["verified"] else "pending_review"
            lines.append(f"- **{leg['section_ref']}** (`{flag}`): {leg['explanation']}")
    else:
        lines.append("- No verified legal analyses recorded.")

    lines.extend(["", "## 5. Unknowns & Evidence Gaps"])
    if sections["unknowns_and_gaps"]:
        lines.extend(f"- {u['text']}" for u in sections["unknowns_and_gaps"])
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## 6. Timeline"])
    if sections["timeline"]:
        for ev in sections["timeline"]:
            tz = "tz_known" if ev["timezone_known"] else "tz_unknown"
            lines.append(f"- `{ev['timestamp_original']}` ({tz}) — {ev['description']} [{ev['source_ref']}]")
    else:
        lines.append("- No timeline events recorded.")

    return "\n".join(lines) + "\n"


def save_report_draft(
    case_db: CaseDatabase,
    *,
    case_id: str,
    report_type: str = "combined",
    cfg: Optional[Settings] = None,
) -> AgentResult:
    """Write a Markdown draft report strictly inside the case's reports/ directory."""
    case = case_db.get_case(case_id)
    if not case:
        return AgentResult.fail(f"Case not found: {case_id}")

    collected = collect_report_data(case_db, case_id=case_id)
    if not collected.success:
        return collected

    active_cfg = cfg or settings
    layout = active_cfg.ensure_case_directories(case_id)
    existing = case_db.list_reports(case_id)
    version = len(existing) + 1
    out_path = (layout["reports"] / f"{report_type}_v{version}.md").resolve()
    if out_path.parent != layout["reports"].resolve():
        return AgentResult.fail("Invalid report output path.")

    md = _render_markdown(
        case["title"],
        case_id,
        collected.data["stage"],
        collected.data["sections"],
    )
    out_path.write_text(md, encoding="utf-8")
    report_id = case_db.add_report(
        case_id=case_id,
        report_type=report_type,
        file_path=str(out_path),
        version=version,
        status="draft",
    )
    return AgentResult.ok(
        data={"report_id": report_id, "file_path": str(out_path), "version": version, "status": "draft"},
        provenance={"case_id": case_id, "tool": "report.save_draft"},
        limitations=["DRAFT — requires human review before external sharing."],
    )
