"""Benchmark runner for the fixed 10-question latency set against the local RAG pipeline."""

import argparse
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

QUESTIONS: List[str] = [
    "What is the main objective of the SAFER framework?",
    "How many records were identified in the literature search?",
    "How many unique records remained after removing duplicates?",
    "What methodology is described in the paper?",
    "What safety dimensions does SAFER consider?",
    "How does SAFER incorporate user surveys?",
    "What are the main limitations or ongoing steps mentioned?",
    "What data sources are used in the review?",
    "How is safety-aware route recommendation described?",
    "Summarize the PDF in concise bullet points.",
]


def _median(vals: List[float]) -> float:
    return round(statistics.median(vals), 1) if vals else 0.0


def run_benchmark(label: str, use_stream: bool = False) -> Dict[str, Any]:
    from casemind.orchestration import OrchestratorAgent

    orch = OrchestratorAgent()
    rows: List[Dict[str, Any]] = []

    for idx, q in enumerate(QUESTIONS, start=1):
        t0 = time.perf_counter()
        if use_stream:
            timings: Dict[str, Any] = {}
            answer_parts: List[str] = []
            first_token_ms = None
            for evt in orch.ask_stream(q):
                if evt["event"] == "token":
                    if first_token_ms is None:
                        first_token_ms = (time.perf_counter() - t0) * 1000.0
                    answer_parts.append(evt["data"]["text"])
                elif evt["event"] == "done":
                    timings = evt["data"].get("timings", {})
            if first_token_ms is not None and not timings.get("ttft_ms"):
                timings["ttft_ms"] = round(first_token_ms, 1)
            answer_len = len("".join(answer_parts))
        else:
            res = orch.ask(q, persist_memory=False)
            if not res.success:
                print(f"[{idx}/10] ERROR: {res.error}")
                continue
            timings = res.metadata.get("timings", {})
            answer_len = len(res.data["answer"])

        wall_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        row = {
            "i": idx,
            "question": q,
            "embed_ms": timings.get("embed_ms", 0.0),
            "search_ms": timings.get("search_ms", 0.0),
            "prompt_build_ms": timings.get("prompt_build_ms", 0.0),
            "ttft_ms": timings.get("ttft_ms", 0.0),
            "generation_ms": timings.get("generation_ms", 0.0),
            "total_ms": timings.get("total_ms", wall_ms),
            "tokens_per_sec": timings.get("tokens_per_sec", 0.0),
            "approx_tokens": timings.get("approx_tokens", 0),
            "answer_chars": answer_len,
            "mode": timings.get("mode", "rag"),
            "cache_hit": timings.get("embed_cache_hit", False),
        }
        rows.append(row)
        print(
            f"[{idx:02d}/10] mode={row['mode']:7s} cache={str(row['cache_hit']):5s} "
            f"embed={row['embed_ms']:7.1f}ms search={row['search_ms']:5.1f}ms "
            f"ttft={row['ttft_ms']:8.1f}ms total={row['total_ms']:8.1f}ms "
            f"tok/s={row['tokens_per_sec']:5.1f}"
        )

    summary = {
        "label": label,
        "count": len(rows),
        "median_embed_ms": _median([r["embed_ms"] for r in rows]),
        "median_search_ms": _median([r["search_ms"] for r in rows]),
        "median_prompt_build_ms": _median([r["prompt_build_ms"] for r in rows]),
        "median_ttft_ms": _median([r["ttft_ms"] for r in rows]),
        "median_generation_ms": _median([r["generation_ms"] for r in rows]),
        "median_total_ms": _median([r["total_ms"] for r in rows]),
        "median_tok_s": _median([r["tokens_per_sec"] for r in rows]),
        "cold_q1_total_ms": rows[0]["total_ms"] if rows else 0.0,
        "cold_q1_ttft_ms": rows[0]["ttft_ms"] if rows else 0.0,
        "rows": rows,
    }
    print("\nSUMMARY:", {k: v for k, v in summary.items() if k != "rows"})
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    import json

    summary = run_benchmark(args.label, use_stream=args.stream)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
