# CaseMind — Local-First Legal Guidance & Forensic Agent Workspace

CaseMind evolves the original RAG chatbot into a layered, local-first AI agent system built around **Indian legal guidance** (IT Act 2000, BNS, BNSS, BSA) and **deterministic digital-forensic examination** under isolated per-case records.

## Layered Architecture (`casemind/`)

- **L1 — Interface** (`casemind/interface/`): Flask prototype web UI with dark/light themes, Markdown rendering, drag-and-drop PDF upload, URL ingestion modal, and BFF proxy routes.
- **L2 — Gateway** (`casemind/gateway/`): FastAPI REST API exposing both legacy RAG routes (`/health`, `/chat`, `/ingest/*`, `/sources`, `/history`, `/reset`) and case-aware endpoints (`/cases`, `/cases/{case_id}/ask`, `/cases/{case_id}/timeline`, `/cases/{case_id}/report`, `/legal/search`, `/legal/sections/{act}/{section_no}`).
- **L3 — Orchestration** (`casemind/orchestration/`): `OrchestratorAgent`, 7-stage `CaseStateMachine` (with backward invalidation), and bounded `Supervisor` loop.
- **L4 — Agents** (`casemind/agents/`): `IntakeAgent`, `VerifierAgent`, `IngestionAgent`, `RetrievalAgent`, `MemoryAgent`, `GenerationAgent`, plus versioned prompt files in `casemind/agents/prompts/`.
- **L5 — Tools** (`casemind/tools/`): Typed `ToolRegistry` (allow-lists, Pydantic validation, no shell execution, audit logging), `legal_tools`, `evidence_tools` (read-only vault + SHA-256), `forensics_tools` (working-copy metadata, Chromium SQLite reader, 6-label deletion indicators), `timeline_tools`, and `report_tools`.
- **L6 — Data** (`casemind/data/`): `LegalDatabase` (SQLite + FTS5 + cross-references), `CaseDatabase` (isolated per-case tables + append-only `audit_log`), `VectorStore` (FAISS), and `ingest_cli`.
- **L7 — Models** (`casemind/models/`): Local-only `ModelGateway` enforcing loopback Ollama endpoints.
- **Governance** (`casemind/governance/`): Stage 1 `input_guard`, citation `[S#]` resolver, forbidden-claim checks, and approved status vocabulary.

## Run Locally (Windows PowerShell)

```powershell
.\run_local.ps1
```
- **Web UI:** http://127.0.0.1:5000
- **API Docs (Swagger):** http://127.0.0.1:8000/docs

## Deploy with Docker

```powershell
docker compose up --build
```

## Legal Library Ingestion CLI

Seed starter IPC/BNS/IEA/BSA cross-references (`status='needs_review'`) or ingest an official Act PDF/text file:

```powershell
.\.venv\python.exe -m casemind.data.ingest_cli --seed-xrefs
.\.venv\python.exe -m casemind.data.ingest_cli --file path\to\it_act_2000.pdf --act "IT Act 2000" --url "https://www.indiacode.nic.in/" --commencement-date 2000-10-17
```

## Lint, Tests, and Evaluations

```powershell
.\.venv\python.exe -m ruff check casemind tests
.\.venv\python.exe -m pytest
.\.venv\python.exe evals\run_eval.py
```

Baseline evaluation outputs are written to `evals/baseline_scores.json`.
