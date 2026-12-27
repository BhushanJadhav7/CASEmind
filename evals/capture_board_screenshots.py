"""Capture Playwright screenshots of the Case Board at 1440px and 1024px using sample board JSON."""

import sys
import threading
from pathlib import Path
from typing import Any, Dict

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from casemind.interface.app import app as web_app  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "screenshots"

SAMPLE_BOARD: Dict[str, Any] = {
    "case_id": "CM-2026-0001",
    "title": "Laptop Intrusion Inquiry (Sample Preview)",
    "language": "en",
    "mode": "simple",
    "review_status": "pending_review",
    "model_name": "qwen2.5:7b",
    "vault_status": "Local model, no external AI calls",
    "stage": "EXAMINED",
    "stages": [
        "CASE_CREATED",
        "INTAKE",
        "EVIDENCE_REGISTERED",
        "EXAMINED",
        "LEGAL_ANALYSED",
        "REPORT_DRAFTED",
        "REVIEWED",
    ],
    "stale_stages": ["LEGAL_ANALYSED"],
    "next_step": {
        "title": "Attach system event log or mark unavailable",
        "reason": "One evidence item is registered; event logs help establish timeline context.",
        "actions": ["attach_log", "mark_unavailable"],
    },
    "ingredients": [
        {"name": "Access to computer or computer system without permission", "status": "supported", "linked": ["CM-2026-0001-EV-0001"]},
        {"name": "Dishonest or fraudulent intent indicator", "status": "alleged", "linked": []},
        {"name": "Identity of the device operator at the time", "status": "unknown", "linked": []},
    ],
    "gaps": [
        {"rank": 1, "title": "Exact timezone of local system clock", "why": "Required to align exported chat and filesystem timestamps."},
        {"rank": 2, "title": "Recycle Bin metadata record", "why": "A missing directory entry alone is inconclusive."},
    ],
    "findings": [
        {"voice": "allegation", "text": "User reports someone accessed the laptop and removed files.", "ref": "FACT-A1B2C3"},
        {"voice": "observation", "text": "forensics.metadata on EV-0001: Examined", "ref": "FND-D4E5F6", "tool_version": "0.1.0"},
        {"voice": "ai", "text": "Unverified assumption: shared access credentials may explain login overlap.", "ref": "FACT-G7H8I9"},
        {"voice": "legal", "text": "IT Act 2000 s.66: May be relevant if unauthorised access is established.", "ref": "LEG-J1K2L3", "verified": False},
    ],
    "result_status": "Inconclusive",
    "limitations": "A missing file absent from a directory listing is not a deletion indicator. Recycle Bin metadata was not examined.",
    "source": {
        "act": "IT Act 2000",
        "section": "66",
        "heading": "Computer related offences",
        "url": "https://www.indiacode.nic.in/",
        "retrieved_at": "2026-12-20",
        "text": "Section 66. Computer related offences.\nSample placeholder text for layout preview — live board loads strictly from LegalDatabase.",
        "doc_hash": "abc123def4567890abc123def4567890",
        "caveat": "Stored official text only. Verify amendments and transitional rules against India Code.",
    },
    "evidence": [
        {"evidence_id": "CM-2026-0001-EV-0001", "original_name": "browser_history_fixture", "sha256": "deadbeef", "size": 4096}
    ],
    "footer": {
        "storage_bytes": 4096,
        "encryption_state": "Unencrypted local vault (Phase 7 pending)",
        "evidence_count": 1,
    },
}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    server = make_server("127.0.0.1", 0, web_app)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width, height in ((1440, 900), (1024, 768)):
                page = browser.new_page(viewport={"width": width, "height": height})
                page.route(
                    "**/api/cases/CM-2026-0001/board",
                    lambda route: route.fulfill(status=200, content_type="application/json", json=SAMPLE_BOARD),
                )
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(f"http://127.0.0.1:{port}/cases/CM-2026-0001/board", wait_until="networkidle")
                page.wait_for_selector("#cb-board-content:not([hidden])")
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                out_file = OUT_DIR / f"board_{width}.png"
                page.screenshot(path=str(out_file), full_page=False)
                print(f"{width}x{height} -> {out_file} | overflow={overflow} | errors={errors}")
                page.close()
            browser.close()
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
