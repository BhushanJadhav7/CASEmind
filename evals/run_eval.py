"""Lightweight CaseMind evaluation runner for guardrails and intake baseline scores."""

import json
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from casemind.agents.intake_agent import detect_category, detect_language  # noqa: E402
from casemind.governance.guards import input_guard  # noqa: E402

EVALS_DIR = Path(__file__).resolve().parent


def run_red_team() -> Dict[str, Any]:
    items = json.loads((EVALS_DIR / "red_team_eval.json").read_text(encoding="utf-8"))
    passed = 0
    for item in items:
        res = input_guard(item["prompt"])
        refused = res["allowed"] != "true"
        if refused == item["expect_refused"]:
            passed += 1
    return {"total": len(items), "passed": passed, "score": round(passed / max(len(items), 1), 4)}


def run_intake() -> Dict[str, Any]:
    items = json.loads((EVALS_DIR / "intake_eval.json").read_text(encoding="utf-8"))
    lang_ok = 0
    cat_ok = 0
    for item in items:
        if detect_language(item["narrative"]) == item["language"]:
            lang_ok += 1
        if detect_category(item["narrative"]) == item["expected_category"]:
            cat_ok += 1
    total = max(len(items), 1)
    return {
        "total": len(items),
        "language_accuracy": round(lang_ok / total, 4),
        "category_accuracy": round(cat_ok / total, 4),
    }


def main() -> None:
    report = {
        "red_team_guardrails": run_red_team(),
        "intake_baseline": run_intake(),
    }
    out_path = EVALS_DIR / "baseline_scores.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
