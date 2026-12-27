"""Tests for CaseMind Case Board API contract, actions, guardrails, and UI strings."""

from pathlib import Path

from fastapi.testclient import TestClient

from casemind.config import Settings
from casemind.data.case_db import CaseDatabase
from casemind.data.legal_db import LegalDatabase
from casemind.data.legal_ingestion import ingest_act_text
from casemind.gateway.main import app as api_app
from casemind.gateway.main import get_case_db, get_legal_db
from casemind.governance.guards import PERMITTED_DELETION_STATUSES
from casemind.interface.app import app as web_app
from casemind.tools.board_tools import (
    VAULT_STATUS_HONEST,
    build_case_board,
    mark_item_unavailable,
    verify_case_integrity,
)
from casemind.tools.evidence_tools import register_evidence

SAMPLE_ACT = """
Section 66. Computer related offences.
If any person dishonestly or fraudulently does any act referred to in section 43, he shall be punishable under this provision.
"""


def test_board_contract_and_honest_defaults(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path, cases_dir=tmp_path / "cases")
    case_db = CaseDatabase(tmp_path / "cm.db")
    legal_db = LegalDatabase(tmp_path / "cm.db")
    case = case_db.create_case("Board Contract Test")
    cid = case["case_id"]

    res = build_case_board(case_db, legal_db, cid, cfg=cfg)
    assert res.success
    board = res.data

    for key in ("stage", "next_step", "ingredients", "gaps", "findings", "result_status", "limitations", "source"):
        assert key in board
    assert board["result_status"] in PERMITTED_DELETION_STATUSES
    assert board["vault_status"] == VAULT_STATUS_HONEST
    assert "0 B outbound" not in board["vault_status"]
    assert board["source"] is None


def test_board_resolves_stored_official_source(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path, cases_dir=tmp_path / "cases")
    case_db = CaseDatabase(tmp_path / "cm.db")
    legal_db = LegalDatabase(tmp_path / "cm.db")
    ingest_act_text(
        legal_db,
        act="IT Act 2000",
        raw_text=SAMPLE_ACT,
        source_url="https://www.indiacode.nic.in/",
        retrieval_date="2026-12-20",
    )
    case = case_db.create_case("Source Resolution Test")
    cid = case["case_id"]
    case_db.add_legal_analysis(
        case_id=cid,
        section_ref="IT Act 2000 s.66",
        explanation="May be relevant to unauthorised access.",
        ingredients=["Dishonest or fraudulent act"],
        missing_facts=["Intent indicator"],
        citations=["S1"],
        verified=False,
    )

    board = build_case_board(case_db, legal_db, cid, cfg=cfg).data
    assert board["source"] is not None
    assert board["source"]["act"] == "IT Act 2000"
    assert board["source"]["section"] == "66"
    assert board["source"]["retrieved_at"] == "2026-12-20"
    assert "dishonestly" in board["source"]["text"]
    assert any(i["status"] == "unknown" for i in board["ingredients"])


def test_mark_unavailable_and_verify_integrity_audit(tmp_path: Path) -> None:
    cfg = Settings(data_dir=tmp_path, cases_dir=tmp_path / "cases")
    case_db = CaseDatabase(tmp_path / "cm.db")
    case = case_db.create_case("Actions Test")
    cid = case["case_id"]

    gap = mark_item_unavailable(case_db, case_id=cid, item_label="Security Log", reason="Device reset")
    assert gap.success
    assert len(case_db.get_facts_by_voice(cid)["unknowns"]) == 1

    ev_file = tmp_path / "sample.txt"
    ev_file.write_text("log line", encoding="utf-8")
    reg = register_evidence(case_db, case_id=cid, source_path=ev_file, authorisation_confirmed=True, cfg=cfg)
    assert reg.success

    ver = verify_case_integrity(case_db, case_id=cid)
    assert ver.success and ver.data["all_ok"] is True and ver.data["checked"] == 1
    tools_audited = [row["tool"] for row in case_db.list_audit(cid)]
    assert "case.mark_unavailable" in tools_audited
    assert "evidence.verify_case_integrity" in tools_audited


def test_board_gateway_endpoint_and_ui_forbidden_phrases(tmp_path: Path) -> None:
    case_db = CaseDatabase(tmp_path / "cm.db")
    legal_db = LegalDatabase(tmp_path / "cm.db")
    case = case_db.create_case("API Board Test")
    cid = case["case_id"]

    api_app.dependency_overrides[get_case_db] = lambda: case_db
    api_app.dependency_overrides[get_legal_db] = lambda: legal_db
    try:
        client = TestClient(api_app)
        resp = client.get(f"/cases/{cid}/board")
        assert resp.status_code == 200
        assert resp.json()["case_id"] == cid

        unavail = client.post(
            f"/cases/{cid}/actions/mark-unavailable",
            json={"item_label": "Router Log", "reason": "Not retained"},
        )
        assert unavail.status_code == 200
    finally:
        api_app.dependency_overrides.clear()

    web_client = web_app.test_client()
    html_resp = web_client.get("/board")
    assert html_resp.status_code == 200
    html_text = html_resp.data.decode("utf-8").lower()
    assert "guilty" not in html_text
    assert "deleted by" not in html_text
    assert "0 b outbound" not in html_text

    board_js = Path("casemind/interface/static/board.js").read_text(encoding="utf-8").lower()
    assert "guilty" not in board_js
    assert "deleted by" not in board_js
    assert "0 b outbound" not in board_js
