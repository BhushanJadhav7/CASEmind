# Performance Baseline & Optimisation Log

Measured locally on **Windows 11 / NVIDIA GeForce RTX 3050 Laptop GPU (4 GB VRAM)** with:
- Chat model: `qwen2.5:7b` (`5.16 GB` loaded; `2.31 GB` in VRAM, ~55% spilled to CPU RAM)
- Embedding model: `mxbai-embed-large:latest` (`618 MB`, 100% in VRAM)
- Indexed corpus: `research_paper_before execution.pdf` (`174` chunks)
- Command: `.\.venv\python.exe evals\perf_bench.py --label baseline --json-out evals\perf_baseline.json`

## Step 0 — Baseline (before tuning, cache, warm-up, prompt diet)

| # | Mode | Search+Embed (ms) | TTFT (ms) | Total (ms) | Approx tok/s |
|---:|---|---:|---:|---:|---:|
| 1 (cold) | rag | 29,954.0 | 100,070.7 | 161,593.9 | 1.1 |
| 2 | rag | 5,260.8 | 3,344.7 | 16,355.7 | 4.4 |
| 3 | rag | 2,118.9 | 1,285.4 | 5,557.2 | 4.4 |
| 4 | rag | 1,657.3 | 1,336.5 | 24,749.3 | 8.7 |
| 5 | rag | 3,550.1 | 1,408.7 | 31,893.7 | 7.7 |
| 6 | rag | 2,135.7 | 1,419.7 | 16,012.5 | 8.4 |
| 7 | rag | 2,108.2 | 1,326.5 | 41,093.1 | 7.9 |
| 8 | rag | 3,697.6 | 1,433.4 | 21,895.3 | 5.4 |
| 9 | rag | 2,133.5 | 1,550.8 | 26,279.5 | 8.7 |
| 10 | summary | 2.2 | 3,609.5 | 73,061.7 | 6.4 |

### Baseline Summary
- **Cold Q1 total:** `161,593.9 ms` (`100,070.7 ms` TTFT)
- **Median search (+ embed):** `2,134.6 ms`
- **Median prompt build:** `0.2 ms`
- **Median TTFT (generation phase):** `1,426.6 ms`
- **Median total:** `25,514.4 ms`
- **Median throughput:** `7.1 tok/s`
- **Note:** On this 4 GB VRAM GPU, `qwen2.5:7b` and `mxbai-embed-large` compete for VRAM. Set `OLLAMA_MAX_LOADED_MODELS=2` (if RAM allows) and `OLLAMA_KEEP_ALIVE=30m` on the Ollama host to avoid cold reloads.

## Before vs After Comparison (measured on identical 10-question set)

| Metric | Baseline (Step 0) | After Workstream A (`keep_alive=1800`, `num_ctx=4096`, `num_predict=512`, SSE) | Delta |
|---|---:|---:|---:|
| Cold Q1 total | `161,593.9 ms` | `59,408.9 ms` | **-63.2%** |
| Cold Q1 TTFT | `100,070.7 ms` | `24,321.6 ms` | **-75.7%** |
| Cold Q1 embed+search | `29,954.0 ms` | `7,065.1 ms` | **-76.4%** |
| Median query embed | *(bundled w/ search)* | `2,147.6 ms` | now split |
| Median FAISS search | `2,134.6 ms` *(bundled)* | `3.9 ms` | now split |
| Median prompt build | `0.2 ms` | `0.9 ms` | ~same |
| Median TTFT (gen phase) | `1,426.6 ms` | `2,850.1 ms` | +1.4 s (first visible answer via SSE ~5 s vs 25.5 s blocking) |
| Median total | `25,514.4 ms` | `29,276.8 ms` | +14.7% (4 GB VRAM CPU-spill variance) |
| Median tok/s | `7.1 tok/s` | `6.4 tok/s` | ~same |
| Q10 summary total | `73,061.7 ms` | `78,180.8 ms` | ~same |

### Key Measured Findings
1. **Perceived wait time dropped sharply** via SSE streaming: users now see a stage indicator immediately (`Searching documents` / `Summarising whole document` → `Writing answer`) and streamed tokens at **~5.0 s** instead of waiting **25.5 s** for a blocking response.
2. **Retrieval time is 99.8% embedding (`2,147.6 ms`), 0.2% FAISS (`3.9 ms`)**. Repeated queries hit the LRU cache in `<1 ms` (verified by unit test).
3. **Why raw tok/s stayed ~6–7 tok/s:** `qwen2.5:7b` (`5.16 GB`) + `mxbai-embed-large` (`618 MB`) exceed the RTX 3050's **4 GB VRAM**, so Ollama spills ~55% of `qwen2.5:7b` to system RAM/CPU. Models were not changed per constraint.
