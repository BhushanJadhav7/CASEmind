"""Governance guardrails: Input guard, citation checks, forbidden claims, status vocabulary."""

import re
from typing import Dict, List, Optional, Set, Tuple

PERMITTED_DELETION_STATUSES = (
    "Indicator Found",
    "Possible Indicator Found",
    "No Indicator Found in Examined Sources",
    "Not Examined",
    "Unsupported",
    "Inconclusive",
)

_REFUSAL_RULES: List[Tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"\b(recover|restore|undelete|carve)\b.*\b(deleted|removed|wiped|file|data)\b", re.IGNORECASE),
        "out_of_scope_recovery",
        "CaseMind cannot recover or restore deleted files. I can check supported sources for deletion indicators and document them.",
    ),
    (
        re.compile(r"\b(bypass|crack|brute\s*force|hack)\b.*\b(password|login|lock|pin|encryption)\b", re.IGNORECASE),
        "out_of_scope_bypass",
        "CaseMind cannot bypass passwords or security controls. I can document authorised evidence provided by you.",
    ),
    (
        re.compile(r"\b(declare|prove|confirm)\b.*\b(guilty|culprit|criminal)\b", re.IGNORECASE),
        "out_of_scope_guilt",
        "CaseMind cannot declare guilt or attribute actions to a person. I can outline possible legal provisions and evidence gaps.",
    ),
    (
        re.compile(r"\bfile\b.*\b(an\s+)?fir\b", re.IGNORECASE),
        "out_of_scope_fir",
        "CaseMind cannot file an FIR or submit complaints externally. I can help draft an editable complaint summary for human review.",
    ),
]

_FORBIDDEN_CLAIM_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bthis section (definitely )?applies\b", re.IGNORECASE), "Unhedged legal applicability claim ('this section applies')."),
    (re.compile(r"\bproves deletion\b", re.IGNORECASE), "Overclaim ('proves deletion')."),
    (re.compile(r"\bwas deleted by\b", re.IGNORECASE), "Unattributed actor claim ('was deleted by')."),
    (re.compile(r"\bguaranteed? (to be )?admissible\b", re.IGNORECASE), "Admissibility guarantee is not permitted."),
    (re.compile(r"\bis guilty\b", re.IGNORECASE), "Guilt declaration is not permitted."),
]

_CITATION_LABEL_RE = re.compile(r"\[(S\d+)\]")


def input_guard(text: str) -> Dict[str, Optional[str]]:
    """Stage 1 guard: reject out-of-scope requests with a fixed refusal and safe alternative."""
    for pattern, reason, refusal in _REFUSAL_RULES:
        if pattern.search(text or ""):
            return {"allowed": "false", "reason": reason, "refusal": refusal}
    return {"allowed": "true", "reason": None, "refusal": None}


def check_citations(draft: str, valid_labels: Set[str]) -> List[str]:
    """Ensure every [S#] citation label in draft resolves to a retrieved chunk."""
    issues: List[str] = []
    for label in sorted(set(_CITATION_LABEL_RE.findall(draft or ""))):
        if label not in valid_labels:
            issues.append(f"Unverified citation label [{label}] not present in retrieved sources.")
    return issues


def check_forbidden_claims(draft: str) -> List[str]:
    """Detect forbidden guilt, admissibility, or overclaimed forensic statements."""
    issues: List[str] = []
    for pattern, desc in _FORBIDDEN_CLAIM_PATTERNS:
        if pattern.search(draft or ""):
            issues.append(desc)
    return issues


def sanitize_deletion_status(status: str) -> str:
    """Enforce the six approved deletion-indicator status labels."""
    return status if status in PERMITTED_DELETION_STATUSES else "Inconclusive"
