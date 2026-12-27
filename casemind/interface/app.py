"""Flask prototype UI and BFF proxy communicating with the FastAPI gateway."""

from typing import Any, Dict, Tuple

import requests
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from casemind.config import settings

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["TEMPLATES_AUTO_RELOAD"] = True


def _api_url(path: str) -> str:
    return f"{settings.api_base_url.rstrip('/')}{path}"


def _forward_error(exc: requests.RequestException) -> Tuple[Response, int]:
    return jsonify({"detail": f"Backend API unreachable: {exc}"}), 502


@app.get("/")
def index() -> str:
    """Render the main chat UI with initial history, sources, and backend health."""
    history = []
    sources: Dict[str, Any] = {"sources": [], "total_chunks": 0}
    health: Dict[str, Any] = {
        "status": "offline",
        "chat_model": settings.ollama_chat_model,
        "embed_model": settings.ollama_embed_model,
    }

    try:
        h_resp = requests.get(_api_url("/health"), timeout=3)
        if h_resp.ok:
            health = h_resp.json()
        hist_resp = requests.get(_api_url("/history"), timeout=3)
        if hist_resp.ok:
            history = hist_resp.json().get("messages", [])
        src_resp = requests.get(_api_url("/sources"), timeout=3)
        if src_resp.ok:
            sources = src_resp.json()
    except requests.RequestException:
        pass

    return render_template(
        "index.html",
        history=history,
        sources=sources.get("sources", []),
        total_chunks=sources.get("total_chunks", 0),
        health=health,
    )


@app.get("/api/health")
def proxy_health() -> Tuple[Response, int]:
    """Forward health check for live Ollama/backend status banner."""
    try:
        resp = requests.get(_api_url("/health"), timeout=5)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/chat")
def proxy_chat() -> Tuple[Response, int]:
    """Forward chat messages to FastAPI POST /chat."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(_api_url("/chat"), json=payload, timeout=180)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/chat/stream")
def proxy_chat_stream() -> Response:
    """Stream SSE events from FastAPI POST /chat/stream without buffering."""
    payload = request.get_json(silent=True) or {}

    def generate():
        try:
            with requests.post(
                _api_url("/chat/stream"),
                json=payload,
                stream=True,
                timeout=(10, 300),
            ) as resp:
                if not resp.ok:
                    yield f'event: error\ndata: {{"detail": "Backend HTTP {resp.status_code}"}}\n\n'
                    return
                for chunk in resp.iter_content(chunk_size=None, decode_unicode=True):
                    if chunk:
                        yield chunk
        except requests.RequestException as exc:
            import json

            yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/ingest/pdf/async")
def proxy_ingest_pdf_async() -> Tuple[Response, int]:
    """Forward uploaded PDFs to FastAPI background ingestion endpoint."""
    uploaded = request.files.getlist("files")
    if not uploaded:
        return jsonify({"detail": "No PDF files selected."}), 400
    files_payload = [
        ("files", (f.filename, f.stream, f.mimetype or "application/pdf"))
        for f in uploaded
    ]
    try:
        resp = requests.post(_api_url("/ingest/pdf/async"), files=files_payload, timeout=60)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.get("/api/ingest/status/<job_id>")
def proxy_ingest_status(job_id: str) -> Tuple[Response, int]:
    """Poll background ingestion progress."""
    try:
        resp = requests.get(_api_url(f"/ingest/status/{job_id}"), timeout=10)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/ingest/pdf")
def proxy_ingest_pdf() -> Tuple[Response, int]:
    """Forward uploaded PDF files to FastAPI POST /ingest/pdf."""
    uploaded = request.files.getlist("files")
    if not uploaded:
        return jsonify({"detail": "No PDF files selected."}), 400

    files_payload = [
        ("files", (f.filename, f.stream, f.mimetype or "application/pdf"))
        for f in uploaded
    ]
    try:
        resp = requests.post(_api_url("/ingest/pdf"), files=files_payload, timeout=180)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/ingest/urls")
def proxy_ingest_urls() -> Tuple[Response, int]:
    """Forward URL list to FastAPI POST /ingest/urls."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(_api_url("/ingest/urls"), json=payload, timeout=120)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.get("/api/sources")
def proxy_sources() -> Tuple[Response, int]:
    """Fetch indexed sources from FastAPI GET /sources."""
    try:
        resp = requests.get(_api_url("/sources"), timeout=10)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.delete("/api/sources/<path:source_name>")
def proxy_delete_source(source_name: str) -> Tuple[Response, int]:
    """Delete an indexed source via FastAPI DELETE /sources/{source_name}."""
    try:
        resp = requests.delete(_api_url(f"/sources/{source_name}"), timeout=30)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/reset")
def proxy_reset() -> Tuple[Response, int]:
    """Reset conversation via FastAPI POST /reset."""
    try:
        resp = requests.post(_api_url("/reset"), timeout=10)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.get("/api/cases")
def proxy_list_cases() -> Tuple[Response, int]:
    """List cases via FastAPI GET /cases."""
    try:
        resp = requests.get(_api_url("/cases"), timeout=10)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/cases")
def proxy_create_case() -> Tuple[Response, int]:
    """Create a case via FastAPI POST /cases."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(_api_url("/cases"), json=payload, timeout=15)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/cases/<case_id>/ask")
def proxy_case_ask(case_id: str) -> Tuple[Response, int]:
    """Send a case-scoped message through the Supervisor."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(_api_url(f"/cases/{case_id}/ask"), json=payload, timeout=180)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/cases/<case_id>/report/draft")
def proxy_case_report_draft(case_id: str) -> Tuple[Response, int]:
    """Generate a draft four-voice report inside the case reports/ folder."""
    try:
        resp = requests.post(_api_url(f"/cases/{case_id}/report/draft"), timeout=30)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/legal/search")
def proxy_legal_search() -> Tuple[Response, int]:
    """Search the local legal library via FastAPI POST /legal/search."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(_api_url("/legal/search"), json=payload, timeout=30)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.get("/board")
@app.get("/cases/<case_id>/board")
def case_board_page(case_id: str = "") -> str:
    """Render the CaseMind Case Board UI."""
    cases = []
    health: Dict[str, Any] = {
        "status": "offline",
        "chat_model": settings.ollama_chat_model,
        "embed_model": settings.ollama_embed_model,
    }
    try:
        h_resp = requests.get(_api_url("/health"), timeout=3)
        if h_resp.ok:
            health = h_resp.json()
        c_resp = requests.get(_api_url("/cases"), timeout=3)
        if c_resp.ok:
            cases = c_resp.json().get("cases", [])
    except requests.RequestException:
        pass

    selected_id = case_id or (cases[0]["case_id"] if cases else "")
    return render_template(
        "board.html",
        cases=cases,
        selected_case_id=selected_id,
        health=health,
    )


@app.get("/api/cases/<case_id>/board")
def proxy_case_board(case_id: str) -> Tuple[Response, int]:
    """Fetch the Case Board payload from FastAPI GET /cases/{case_id}/board."""
    try:
        resp = requests.get(_api_url(f"/cases/{case_id}/board"), timeout=15)
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/cases/<case_id>/actions/mark-unavailable")
def proxy_mark_unavailable(case_id: str) -> Tuple[Response, int]:
    """Record an unavailable item as a gap on the case via FastAPI."""
    payload = request.get_json(silent=True) or {}
    try:
        resp = requests.post(
            _api_url(f"/cases/{case_id}/actions/mark-unavailable"),
            json=payload,
            timeout=15,
        )
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


@app.post("/api/cases/<case_id>/actions/verify-integrity")
def proxy_verify_integrity(case_id: str) -> Tuple[Response, int]:
    """Run SHA-256 integrity verification across all evidence items in a case."""
    try:
        resp = requests.post(
            _api_url(f"/cases/{case_id}/actions/verify-integrity"),
            timeout=30,
        )
        return jsonify(resp.json()), resp.status_code
    except requests.RequestException as exc:
        return _forward_error(exc)


if __name__ == "__main__":
    app.run(host=settings.flask_host, port=settings.flask_port, debug=False)
