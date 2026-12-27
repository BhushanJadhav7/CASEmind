"""Evidence vault tools (L5): read-only registration, SHA-256 verification, custody logging."""

import hashlib
import os
import shutil
import stat
from pathlib import Path
from typing import Optional

from casemind.agents.base import AgentResult
from casemind.config import Settings, settings
from casemind.data.case_db import CaseDatabase

TOOL_VERSION = "0.1.0"


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def register_evidence(
    case_db: CaseDatabase,
    *,
    case_id: str,
    source_path: Path,
    authorisation_confirmed: bool,
    source: str = "user_upload",
    collected_by: str = "user",
    cfg: Optional[Settings] = None,
) -> AgentResult:
    """Copy evidence once into the case vault, mark read-only, compute SHA-256, and log custody."""
    if not authorisation_confirmed:
        return AgentResult.fail("Explicit authorisation confirmation is required before registration.")
    src = Path(source_path)
    if not src.is_file():
        return AgentResult.fail(f"Evidence source file not found: {src}")

    active_cfg = cfg or settings
    layout = active_cfg.ensure_case_directories(case_id)
    digest = compute_file_sha256(src)
    safe_name = src.name
    dest = layout["evidence"] / f"{digest[:12]}_{safe_name}"
    if dest.exists():
        return AgentResult.fail(f"Evidence file already registered in vault: {dest.name}")

    shutil.copy2(str(src), str(dest))
    # Set read-only permission on vault copy.
    os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)

    eid = case_db.add_evidence(
        case_id=case_id,
        original_name=safe_name,
        vault_path=str(dest),
        size=dest.stat().st_size,
        file_type=src.suffix.lower() or "unknown",
        sha256=digest,
        authorisation_confirmed=True,
        source=source,
        collected_by=collected_by,
    )
    case_db.log_custody_event(
        eid,
        action="registered",
        actor=collected_by,
        tool_version=TOOL_VERSION,
        details={"sha256": digest, "original_name": safe_name},
    )
    return AgentResult.ok(
        data={"evidence_id": eid, "vault_path": str(dest), "sha256": digest, "size": dest.stat().st_size},
        provenance={"evidence_id": eid, "tool": "evidence.register", "tool_version": TOOL_VERSION},
        limitations=["SHA-256 supports integrity checking after import; it does not prove origin authenticity."],
    )


def verify_evidence_hash(case_db: CaseDatabase, *, evidence_id: str, actor: str = "system") -> AgentResult:
    """Recompute SHA-256 on vault file and compare with stored value."""
    record = case_db.get_evidence(evidence_id)
    if not record:
        return AgentResult.fail(f"Evidence not found: {evidence_id}")

    vault_path = Path(record["vault_path"])
    if not vault_path.is_file():
        return AgentResult.fail(f"Vault file missing for {evidence_id}")

    actual = compute_file_sha256(vault_path)
    matched = actual == record["sha256"]
    case_db.log_custody_event(
        evidence_id,
        action="hash_verified",
        actor=actor,
        tool_version=TOOL_VERSION,
        details={"expected": record["sha256"], "actual": actual, "matched": matched},
    )
    note = (
        "Hash match provides integrity support relative to import time only; it does not prove authenticity."
        if matched
        else "HASH MISMATCH detected! Do not rely on this copy without investigation."
    )
    return AgentResult.ok(
        data={"evidence_id": evidence_id, "matched": matched, "expected": record["sha256"], "actual": actual, "note": note},
        provenance={"evidence_id": evidence_id, "tool": "evidence.verify_hash", "tool_version": TOOL_VERSION},
        limitations=[note],
    )
