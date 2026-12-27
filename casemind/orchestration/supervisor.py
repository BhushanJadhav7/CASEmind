"""Supervisor orchestrating Input Guard -> Routing -> Agent -> Verifier -> Audit."""

import uuid
from typing import Any, Dict, List

from casemind.agents.base import AgentResult
from casemind.agents.intake_agent import IntakeAgent, detect_language
from casemind.agents.verifier_agent import VerifierAgent
from casemind.data.case_db import CaseDatabase
from casemind.data.legal_db import LegalDatabase
from casemind.governance.guards import input_guard
from casemind.tools.legal_tools import legal_search

MAX_STEPS_PER_REQUEST = 3
MAX_REVISE_CYCLES = 2


def classify_intent(message: str) -> str:
    lower = (message or "").lower()
    if any(w in lower for w in ("section", "bns", "bnss", "bsa", "ipc", "it act", "law", "धारा", "कानून")):
        return "legal_question"
    if any(w in lower for w in ("report", "summary", "draft", "रिपोर्ट")):
        return "report"
    if any(w in lower for w in ("evidence", "hash", "sha-256", "upload", "सबूत")):
        return "evidence"
    return "describe_incident"


class Supervisor:
    """Runs the bounded per-message CaseMind loop with governance checks."""

    def __init__(self, case_db: CaseDatabase, legal_db: LegalDatabase) -> None:
        self.case_db = case_db
        self.legal_db = legal_db
        self.intake_agent = IntakeAgent(case_db)
        self.verifier_agent = VerifierAgent()

    def handle_message(self, case_id: str, message: str) -> AgentResult:
        request_id = f"REQ-{uuid.uuid4().hex[:8].upper()}"
        case = self.case_db.get_case(case_id)
        if not case:
            return AgentResult.fail(f"Case not found: {case_id}")

        language = detect_language(message)
        self.case_db.add_chat_message(case_id, "user", message, request_id, language=language)

        # Stage 1: Input Guard
        guard = input_guard(message)
        if guard["allowed"] != "true":
            refusal = guard["refusal"] or "Request refused by CaseMind policy."
            self.case_db.add_chat_message(case_id, "assistant", refusal, request_id, language=language)
            self.case_db.append_audit(
                request_id=request_id,
                case_id=case_id,
                agent="supervisor",
                tool="input_guard",
                args_hash="refused",
                result_hash=guard["reason"] or "blocked",
                verifier_decision="block",
            )
            return AgentResult.ok(
                data={
                    "request_id": request_id,
                    "intent": "refused",
                    "language": language,
                    "answer": refusal,
                    "voices": {},
                    "verifier": {"decision": "block", "issues": [guard["reason"]]},
                },
                provenance={"guard": guard["reason"]},
            )

        intent = classify_intent(message)
        steps: List[str] = []
        valid_labels = set()
        voices: Dict[str, Any] = {}
        draft = ""

        if intent == "legal_question" and len(steps) < MAX_STEPS_PER_REQUEST:
            steps.append("legal_search")
            search_res = legal_search(
                self.legal_db,
                query=message,
                top_k=5,
                incident_date=case.get("incident_date"),
            )
            chunks = search_res.data.get("chunks", [])
            valid_labels = {c["label"] for c in chunks}
            if not chunks:
                draft = search_res.data.get("message", "No reliable source found.")
            else:
                lines = ["Possible relevant provisions (for review, not legal advice):"]
                for c in chunks:
                    lines.append(f"- [{c['label']}] {c['act']} Section {c['section_no']}: {c['heading']}")
                draft = "\n".join(lines)
                voices["legal_explanation"] = chunks
        else:
            steps.append("intake_agent")
            intake_res = self.intake_agent.run(
                {"case_id": case_id, "narrative": message, "request_id": request_id}
            )
            if not intake_res.success:
                return intake_res
            data = intake_res.data
            voices = {
                "allegations": data["allegations"],
                "facts": data["facts"],
                "assumptions": data["assumptions"],
                "unknowns": data["unknowns"],
            }
            draft = (
                "Recorded your statement under allegations (not as established fact). "
                "Follow-up questions:\n" + "\n".join(f"- {q}" for q in data["follow_up_questions"])
            )

        # Stage 3: Verifier gate
        ver_res = self.verifier_agent.verify(draft=draft, valid_labels=valid_labels)
        decision = ver_res.data["decision"]
        self.case_db.add_chat_message(case_id, "assistant", draft, request_id, language=language)
        self.case_db.append_audit(
            request_id=request_id,
            case_id=case_id,
            agent="supervisor",
            tool=",".join(steps),
            args_hash=intent,
            result_hash=decision,
            verifier_decision=decision,
        )

        return AgentResult.ok(
            data={
                "request_id": request_id,
                "intent": intent,
                "language": language,
                "answer": draft,
                "voices": voices,
                "verifier": ver_res.data,
            },
            provenance={"request_id": request_id, "steps": steps},
        )
