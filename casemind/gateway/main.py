"""FastAPI REST gateway exposing the CaseMind OrchestratorAgent with SSE streaming."""

import json
import logging
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from casemind.config import settings
from casemind.data.case_db import CaseDatabase
from casemind.data.legal_db import LegalDatabase
from casemind.gateway.schemas import (
    CaseMessageRequest,
    ChatRequest,
    ChatResponse,
    CreateCaseRequest,
    HealthResponse,
    HistoryResponse,
    IngestItemResult,
    IngestResponse,
    LegalSearchRequest,
    MarkUnavailableRequest,
    ResetResponse,
    SourcesResponse,
    TimelineEventRequest,
    UrlIngestRequest,
)
from casemind.orchestration import OrchestratorAgent
from casemind.orchestration.supervisor import Supervisor
from casemind.tools.board_tools import (
    build_case_board,
    mark_item_unavailable,
    verify_case_integrity,
)
from casemind.tools.legal_tools import legal_get_section, legal_search
from casemind.tools.report_tools import collect_report_data, save_report_draft
from casemind.tools.timeline_tools import add_timeline_event, build_timeline

logger = logging.getLogger(__name__)
_ingest_jobs: Dict[str, Dict[str, Any]] = {}
_ingest_lock = threading.Lock()


def _format_sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _warmup_models() -> None:
    """Load chat and embedding models in the background so Q1 is not a cold start."""
    try:
        orch = get_orchestrator()
        orch.vector_store.embed_query_timed("warmup")
        next(
            orch.generation_agent.stream_tokens(
                {"question": "ok", "context": "warmup", "chat_history": "None", "system_prompt": "Reply with ok."}
            ),
            None,
        )
        logger.info("Ollama warm-up complete.")
    except Exception as exc:
        logger.warning("Ollama warm-up skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.warmup_on_startup:
        threading.Thread(target=_warmup_models, name="ollama-warmup", daemon=True).start()
    yield


app = FastAPI(
    title="CaseMind API",
    description="Local-first layered AI agent API powered by FastAPI, LangChain, FAISS, and Ollama.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_orchestrator: Optional[OrchestratorAgent] = None
_case_db: Optional[CaseDatabase] = None
_legal_db: Optional[LegalDatabase] = None


def get_case_db() -> CaseDatabase:
    global _case_db
    if _case_db is None:
        _case_db = CaseDatabase()
    return _case_db


def get_legal_db() -> LegalDatabase:
    global _legal_db
    if _legal_db is None:
        _legal_db = LegalDatabase()
    return _legal_db


def get_orchestrator() -> OrchestratorAgent:
    """Return a lazily initialized OrchestratorAgent singleton."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = OrchestratorAgent()
    return _orchestrator


@app.get("/health", response_model=HealthResponse)
def health(orch: OrchestratorAgent = Depends(get_orchestrator)) -> HealthResponse:
    """Health and readiness check."""
    return HealthResponse(
        status="ok",
        chat_model=orch.generation_agent.model_name,
        embed_model=orch.vector_store.embedding_model,
        indexed_chunks=orch.vector_store.count(),
    )


@app.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    orch: OrchestratorAgent = Depends(get_orchestrator),
) -> ChatResponse:
    """Run a question through Retrieval (or Summary mode) -> Generation -> Memory."""
    k = request.k or settings.retrieval_top_k
    result = orch.ask(request.question, k=k)
    if not result.success:
        raise HTTPException(status_code=500, detail=result.error or "Chat generation failed.")
    return ChatResponse(
        answer=result.data["answer"],
        sources=result.data["sources"],
        model=result.metadata.get("model", settings.ollama_chat_model),
        source_details=result.data.get("source_details"),
        timings=result.data.get("timings"),
    )


@app.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    orch: OrchestratorAgent = Depends(get_orchestrator),
) -> StreamingResponse:
    """Stream SSE events: stage, sources, token, done, error."""
    k = request.k or settings.retrieval_top_k

    async def event_gen() -> AsyncIterator[str]:
        import queue

        q: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()
        stop_flag = threading.Event()

        def worker() -> None:
            try:
                for evt in orch.ask_stream(request.question, k=k):
                    if stop_flag.is_set():
                        break
                    q.put(evt)
            except Exception as exc:
                q.put({"event": "error", "data": {"detail": str(exc)}})
            finally:
                q.put(None)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        try:
            import anyio

            while True:
                item = await anyio.to_thread.run_sync(q.get)
                if item is None:
                    break
                yield _format_sse(item["event"], item["data"])
        finally:
            stop_flag.set()

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/ingest/pdf/async")
async def ingest_pdf_async(
    files: List[UploadFile] = File(...),
    orch: OrchestratorAgent = Depends(get_orchestrator),
):
    """Queue PDF ingestion in the background and return a job_id for polling."""
    if not files:
        raise HTTPException(status_code=400, detail="No PDF files uploaded.")

    settings.ensure_directories()
    saved_paths: List[Path] = []
    for upload in files:
        filename = Path(upload.filename or "").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {filename}")
        dest = settings.upload_dir / filename
        dest.write_bytes(await upload.read())
        saved_paths.append(dest)

    job_id = f"ING-{uuid.uuid4().hex[:8].upper()}"
    with _ingest_lock:
        _ingest_jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "files_total": len(saved_paths),
            "files_done": 0,
            "chunks_added": 0,
            "items": [],
            "error": None,
        }

    def run_job() -> None:
        with _ingest_lock:
            _ingest_jobs[job_id]["status"] = "running"
        try:
            for path in saved_paths:
                res = orch.ingest_pdf(path)
                if not res.success:
                    with _ingest_lock:
                        _ingest_jobs[job_id]["status"] = "error"
                        _ingest_jobs[job_id]["error"] = res.error
                    return
                with _ingest_lock:
                    job = _ingest_jobs[job_id]
                    job["files_done"] += 1
                    job["chunks_added"] += res.data["chunks_added"]
                    job["items"].append(
                        {
                            "source": res.data["source"],
                            "chunks_added": res.data["chunks_added"],
                            "pages": res.data["pages"],
                        }
                    )
            with _ingest_lock:
                _ingest_jobs[job_id]["status"] = "done"
        except Exception as exc:
            with _ingest_lock:
                _ingest_jobs[job_id]["status"] = "error"
                _ingest_jobs[job_id]["error"] = str(exc)

    threading.Thread(target=run_job, daemon=True).start()
    return {"job_id": job_id, "status": "queued", "files_total": len(saved_paths)}


@app.get("/ingest/status/{job_id}")
def get_ingest_status(job_id: str):
    """Return progress for a background ingestion job."""
    with _ingest_lock:
        job = _ingest_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Ingestion job not found: {job_id}")
    return dict(job)


@app.post("/ingest/pdf", response_model=IngestResponse)
async def ingest_pdf(
    files: List[UploadFile] = File(...),
    orch: OrchestratorAgent = Depends(get_orchestrator),
) -> IngestResponse:
    """Upload one or more PDF files and index them into FAISS."""
    if not files:
        raise HTTPException(status_code=400, detail="No PDF files uploaded.")

    settings.ensure_directories()
    items: List[IngestItemResult] = []

    for upload in files:
        filename = Path(upload.filename or "").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {filename}")

        dest = settings.upload_dir / filename
        content = await upload.read()
        dest.write_bytes(content)

        res = orch.ingest_pdf(dest)
        if not res.success:
            raise HTTPException(status_code=500, detail=res.error or f"Failed to index {filename}")

        items.append(
            IngestItemResult(
                source=res.data["source"],
                chunks_added=res.data["chunks_added"],
                pages=res.data["pages"],
            )
        )

    return IngestResponse(status="ok", items=items)


@app.post("/ingest/urls", response_model=IngestResponse)
def ingest_urls(
    request: UrlIngestRequest,
    orch: OrchestratorAgent = Depends(get_orchestrator),
) -> IngestResponse:
    """Fetch and index one or more website URLs into FAISS."""
    res = orch.ingest_urls(request.urls)
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "URL ingestion failed.")

    return IngestResponse(
        status="ok",
        items=[
            IngestItemResult(
                source=", ".join(res.data["urls"]),
                chunks_added=res.data["chunks_added"],
                pages=res.data["pages"],
            )
        ],
    )


@app.get("/sources", response_model=SourcesResponse)
def list_sources(orch: OrchestratorAgent = Depends(get_orchestrator)) -> SourcesResponse:
    """List all indexed document sources and total chunk count."""
    return SourcesResponse(
        sources=orch.list_sources(),
        total_chunks=orch.vector_store.count(),
    )


@app.delete("/sources/{source_name:path}")
def delete_source(source_name: str, orch: OrchestratorAgent = Depends(get_orchestrator)):
    """Remove all indexed chunks for a specific source."""
    removed = orch.delete_source(source_name)
    if removed == 0:
        raise HTTPException(status_code=404, detail=f"Source not found: {source_name}")
    return {"source": source_name, "chunks_removed": removed, "total_chunks": orch.vector_store.count()}


@app.get("/history", response_model=HistoryResponse)
def get_history(orch: OrchestratorAgent = Depends(get_orchestrator)) -> HistoryResponse:
    """Return saved conversation history."""
    return HistoryResponse(messages=orch.get_history())


@app.post("/reset", response_model=ResetResponse)
def reset_history(orch: OrchestratorAgent = Depends(get_orchestrator)) -> ResetResponse:
    """Clear conversation history."""
    orch.reset_conversation()
    return ResetResponse(reset=True)


# --- CaseMind Case-Aware & Legal Endpoints ---
@app.post("/cases")
def create_case(
    req: CreateCaseRequest,
    case_db: CaseDatabase = Depends(get_case_db),
):
    """Create a new isolated case with its own folder layout."""
    case = case_db.create_case(
        req.title,
        category=req.category,
        incident_date=req.incident_date,
        location=req.location,
        language=req.language,
    )
    settings.ensure_case_directories(case["case_id"])
    return case


@app.get("/cases")
def list_cases(case_db: CaseDatabase = Depends(get_case_db)):
    return {"cases": case_db.list_cases()}


@app.get("/cases/{case_id}")
def get_case_state(case_id: str, case_db: CaseDatabase = Depends(get_case_db)):
    state = case_db.build_case_state(case_id)
    if not state:
        raise HTTPException(status_code=404, detail=f"Case not found: {case_id}")
    return state


@app.post("/cases/{case_id}/ask")
def case_ask(
    case_id: str,
    req: CaseMessageRequest,
    case_db: CaseDatabase = Depends(get_case_db),
    legal_db: LegalDatabase = Depends(get_legal_db),
):
    """Route a message through Supervisor -> Input Guard -> Agent -> Verifier."""
    supervisor = Supervisor(case_db, legal_db)
    res = supervisor.handle_message(case_id, req.message)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.post("/cases/{case_id}/timeline")
def add_case_timeline_event(
    case_id: str,
    req: TimelineEventRequest,
    case_db: CaseDatabase = Depends(get_case_db),
):
    res = add_timeline_event(
        case_db,
        case_id=case_id,
        timestamp_original=req.timestamp_original,
        source_type=req.source_type,
        source_ref=req.source_ref,
        description=req.description,
    )
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.get("/cases/{case_id}/timeline")
def get_case_timeline(case_id: str, case_db: CaseDatabase = Depends(get_case_db)):
    res = build_timeline(case_db, case_id=case_id)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.get("/cases/{case_id}/report")
def get_case_report(case_id: str, case_db: CaseDatabase = Depends(get_case_db)):
    res = collect_report_data(case_db, case_id=case_id)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.post("/cases/{case_id}/report/draft")
def create_case_report_draft(case_id: str, case_db: CaseDatabase = Depends(get_case_db)):
    res = save_report_draft(case_db, case_id=case_id)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.get("/cases/{case_id}/board")
def get_case_board(
    case_id: str,
    case_db: CaseDatabase = Depends(get_case_db),
    legal_db: LegalDatabase = Depends(get_legal_db),
):
    """Single read-model call feeding the CaseMind Case Board UI."""
    res = build_case_board(case_db, legal_db, case_id)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.post("/cases/{case_id}/actions/mark-unavailable")
def action_mark_unavailable(
    case_id: str,
    req: MarkUnavailableRequest,
    case_db: CaseDatabase = Depends(get_case_db),
):
    """Record an unavailable log/item as a gap on the case and write to audit_log."""
    res = mark_item_unavailable(
        case_db,
        case_id=case_id,
        item_label=req.item_label,
        reason=req.reason,
    )
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.post("/cases/{case_id}/actions/verify-integrity")
def action_verify_integrity(
    case_id: str,
    case_db: CaseDatabase = Depends(get_case_db),
):
    """Recompute SHA-256 hashes for all registered evidence in the case and audit the check."""
    res = verify_case_integrity(case_db, case_id=case_id)
    if not res.success:
        raise HTTPException(status_code=404, detail=res.error)
    return res.data


@app.post("/legal/search")
def search_legal_library(
    req: LegalSearchRequest,
    legal_db: LegalDatabase = Depends(get_legal_db),
):
    res = legal_search(
        legal_db,
        query=req.query,
        top_k=req.top_k,
        act=req.act,
        incident_date=req.incident_date,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error)
    return res.data


@app.get("/legal/sections/{act}/{section_no}")
def get_legal_section(
    act: str,
    section_no: str,
    legal_db: LegalDatabase = Depends(get_legal_db),
):
    res = legal_get_section(legal_db, act=act, section_no=section_no)
    return res.data
