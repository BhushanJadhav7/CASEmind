"""Read-only deterministic forensics tools (L5). No deleted-file recovery exists."""

import mimetypes
import os
import shutil
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from casemind.agents.base import AgentResult
from casemind.config import Settings, settings
from casemind.data.case_db import CaseDatabase
from casemind.governance.guards import sanitize_deletion_status

TOOL_VERSION = "0.1.0"


def _copy_to_working(vault_path: Path, working_dir: Path) -> Path:
    working_dir.mkdir(parents=True, exist_ok=True)
    work_copy = working_dir / f"work_{vault_path.name}"
    shutil.copy2(str(vault_path), str(work_copy))
    return work_copy


def _cleanup_working(work_copy: Path) -> None:
    if work_copy.exists():
        # Working copy inherits read-only bit from vault copy on Windows; clear only on temp copy.
        os.chmod(work_copy, stat.S_IRUSR | stat.S_IWUSR)
        work_copy.unlink()


def inspect_file_metadata(
    case_db: CaseDatabase,
    *,
    evidence_id: str,
    cfg: Optional[Settings] = None,
) -> AgentResult:
    """Extract basic file info & timestamps from a working copy (never modifying vault)."""
    record = case_db.get_evidence(evidence_id)
    if not record:
        return AgentResult.fail(f"Evidence not found: {evidence_id}")

    vault_path = Path(record["vault_path"])
    if not vault_path.is_file():
        return AgentResult.fail(f"Vault file missing: {evidence_id}")

    active_cfg = cfg or settings
    layout = active_cfg.ensure_case_directories(record["case_id"])
    work_copy = _copy_to_working(vault_path, layout["working"])
    try:
        st = work_copy.stat()
        mime_type, _ = mimetypes.guess_type(record["original_name"])
        data = {
            "original_name": record["original_name"],
            "size_bytes": st.st_size,
            "mime_type": mime_type or "application/octet-stream",
            "modified_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
            "created_utc": datetime.fromtimestamp(st.st_ctime, tz=timezone.utc).isoformat(),
            "timezone_status": "converted_from_filesystem_epoch_original_tz_unknown",
        }
    finally:
        _cleanup_working(work_copy)

    finding_id = case_db.add_finding(
        case_id=record["case_id"],
        evidence_id=evidence_id,
        tool="forensics.metadata",
        tool_version=TOOL_VERSION,
        method="working_copy_os_stat",
        result_status="Examined",
        data=data,
        limitations="Filesystem timestamps can be altered or timezone-shifted; original timezone is unknown.",
    )
    case_db.log_custody_event(evidence_id, "examined", "forensics.metadata", TOOL_VERSION, {"finding_id": finding_id})
    return AgentResult.ok(
        data={"finding_id": finding_id, "evidence_id": evidence_id, **data},
        provenance={"evidence_id": evidence_id, "tool": "forensics.metadata", "tool_version": TOOL_VERSION},
        limitations=["Filesystem timestamps alone do not prove user action or authorship."],
    )


def parse_chromium_history(
    case_db: CaseDatabase,
    *,
    evidence_id: str,
    limit: int = 50,
    cfg: Optional[Settings] = None,
) -> AgentResult:
    """Copy a Chromium SQLite History DB to working/ and read URL rows safely."""
    record = case_db.get_evidence(evidence_id)
    if not record:
        return AgentResult.fail(f"Evidence not found: {evidence_id}")

    vault_path = Path(record["vault_path"])
    active_cfg = cfg or settings
    layout = active_cfg.ensure_case_directories(record["case_id"])
    work_copy = _copy_to_working(vault_path, layout["working"])
    rows_out: List[Dict[str, Any]] = []
    status = "No Indicator Found in Examined Sources"

    try:
        conn = sqlite3.connect(f"file:{work_copy}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT url, title, visit_count, last_visit_time FROM urls ORDER BY last_visit_time DESC LIMIT ?",
                (limit,),
            ).fetchall()
            rows_out = [dict(r) for r in rows]
            status = "Examined"
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        status = sanitize_deletion_status("Unsupported")
    finally:
        _cleanup_working(work_copy)

    finding_id = case_db.add_finding(
        case_id=record["case_id"],
        evidence_id=evidence_id,
        tool="forensics.browser_history",
        tool_version=TOOL_VERSION,
        method="working_copy_sqlite_readonly",
        result_status=status,
        data={"entries": rows_out, "count": len(rows_out)},
        limitations="Chromium timestamps use WebKit epoch (UTC); browser history alone does not identify who operated the device.",
    )
    return AgentResult.ok(
        data={"finding_id": finding_id, "status": status, "entries": rows_out},
        provenance={"evidence_id": evidence_id, "tool": "forensics.browser_history", "tool_version": TOOL_VERSION},
        limitations=["Read from working copy; original vault file was not opened for writing."],
    )


def check_deletion_indicators(
    case_db: CaseDatabase,
    *,
    evidence_id: str,
    indicator_status: str = "Not Examined",
    notes: str = "",
) -> AgentResult:
    """Record a deletion-indicator status using ONLY the six approved labels (no recovery)."""
    record = case_db.get_evidence(evidence_id)
    if not record:
        return AgentResult.fail(f"Evidence not found: {evidence_id}")

    safe_status = sanitize_deletion_status(indicator_status)
    data = {"status": safe_status, "notes": notes}
    finding_id = case_db.add_finding(
        case_id=record["case_id"],
        evidence_id=evidence_id,
        tool="forensics.deletion_indicators",
        tool_version=TOOL_VERSION,
        method="metadata_indicator_only",
        result_status=safe_status,
        data=data,
        limitations="No deleted-file recovery is performed. Missing files do not prove deletion or identify an actor.",
    )
    return AgentResult.ok(
        data={"finding_id": finding_id, **data},
        provenance={"evidence_id": evidence_id, "tool": "forensics.deletion_indicators", "tool_version": TOOL_VERSION},
        limitations=["Indicator status uses only the six permitted vocabulary labels."],
    )
