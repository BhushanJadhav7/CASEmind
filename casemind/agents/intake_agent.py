"""Intake Agent: structures Hindi/English incident narratives with strict voice separation."""

import re
from typing import Any, Dict, List, Optional

from casemind.agents.base import AgentResult, BaseAgent
from casemind.agents.prompts import load_prompt
from casemind.data.case_db import CaseDatabase

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")

_CATEGORY_KEYWORDS = {
    "cyber_intrusion": ("laptop", "hack", "access", "account", "password", "computer", "लैपटॉप", "हैक", "खाता"),
    "harassment_threat": ("threat", "blackmail", "intimidat", "abuse", "धमकी", "ब्लैकमेल"),
    "financial_fraud": ("scam", "fraud", "upi", "bank", "money", "otp", "धोखाधड़ी", "पैसे"),
}


def detect_language(text: str) -> str:
    """Detect English ('en'), Hindi ('hi'), or mixed ('hi-en') input."""
    has_hi = bool(_DEVANAGARI_RE.search(text))
    has_en = bool(re.search(r"[A-Za-z]", text))
    if has_hi and has_en:
        return "hi-en"
    if has_hi:
        return "hi"
    return "en"


def detect_category(text: str) -> str:
    lower = text.lower()
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in lower for kw in keywords):
            return category
    return "general"


class IntakeAgent(BaseAgent):
    """Converts a user narrative into separated allegations, facts, assumptions, and unknowns."""

    name = "intake_agent"

    def __init__(self, case_db: CaseDatabase) -> None:
        self.case_db = case_db
        self.system_prompt = load_prompt("intake")

    def extract_structured_intake(self, narrative: str, incident_date: Optional[str] = None) -> Dict[str, Any]:
        """Deterministic baseline extraction keeping unverified claims strictly as allegations."""
        cleaned = narrative.strip()
        lang = detect_language(cleaned)
        category = detect_category(cleaned)
        found_date = incident_date
        if not found_date:
            m = _ISO_DATE_RE.search(cleaned)
            if m:
                found_date = m.group(1)

        allegations: List[str] = [cleaned] if cleaned else []
        unknowns: List[str] = []
        follow_ups: List[str] = []

        if not found_date:
            unknowns.append("Exact incident date and timezone are not yet provided.")
            follow_ups.append(
                "घटना की सटीक तारीख और समय क्या था?" if lang == "hi" else "What was the exact date and time (with timezone) of the incident?"
            )
        if category == "cyber_intrusion":
            unknowns.append("Affected device/account owner and list of people with physical or credential access.")
            follow_ups.append(
                "किस डिवाइस या अकाउंट पर असर पड़ा और उसकी पहुंच किसके पास थी?"
                if lang == "hi"
                else "Which specific device or account was affected, and who had access to it?"
            )
        follow_ups.append(
            "क्या आपके पास कोई अधिकृत स्क्रीनशॉट, चैट एक्सपोर्ट या लॉग फाइल है?"
            if lang == "hi"
            else "Do you have authorised screenshots, exported chats, or log files to register as evidence?"
        )

        return {
            "language": lang,
            "category": category,
            "incident_date": found_date,
            "allegations": allegations,
            "facts": [],
            "assumptions": [],
            "unknowns": unknowns,
            "follow_up_questions": follow_ups,
        }

    def run(self, payload: Dict[str, Any]) -> AgentResult:
        """Persist structured intake records for a case and return CaseSummary + FollowUpQuestions."""
        case_id = payload.get("case_id")
        narrative = (payload.get("narrative") or "").strip()
        request_id = payload.get("request_id", "intake")
        if not case_id or not narrative:
            return AgentResult.fail("Both 'case_id' and 'narrative' are required.")
        if not self.case_db.get_case(case_id):
            return AgentResult.fail(f"Case not found: {case_id}")

        structured = self.extract_structured_intake(narrative, incident_date=payload.get("incident_date"))
        for item in structured["allegations"]:
            self.case_db.add_fact(case_id, "allegation", item, source=request_id, confidence=0.5)
        for item in structured["unknowns"]:
            self.case_db.add_fact(case_id, "unknown", item, source=request_id, confidence=1.0)

        self.case_db.update_case_metadata(
            case_id,
            category=structured["category"],
            incident_date=structured["incident_date"],
            language=structured["language"],
        )

        return AgentResult.ok(
            data=structured,
            provenance={"case_id": case_id, "source": request_id, "agent": self.name},
            limitations=["User narrative is recorded as allegation only, not established fact."],
        )
