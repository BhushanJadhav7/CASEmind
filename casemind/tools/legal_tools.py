"""Deterministic Legal RAG tools (L5): hybrid search, exact fetch, date applicability."""

from datetime import date
from typing import Any, Dict, List, Optional

from casemind.agents.base import AgentResult
from casemind.data.legal_db import LegalDatabase

BNS_COMMENCEMENT = date(2024, 7, 1)
NO_SOURCE_MESSAGE = (
    "No reliable source found in the local legal library for this query. "
    "Please consult a qualified lawyer and do not rely on unverified memory."
)


def reciprocal_rank_fusion(ranked_lists: List[List[str]], k: int = 60) -> Dict[str, float]:
    """Merge multiple ranked chunk_id lists using Reciprocal Rank Fusion (RRF)."""
    scores: Dict[str, float] = {}
    for ranking in ranked_lists:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return scores


def check_applicability_date(
    legal_db: LegalDatabase,
    *,
    incident_date: Optional[str],
    act: Optional[str] = None,
    section_no: Optional[str] = None,
) -> AgentResult:
    """Compare incident date against BNS/BNSS/BSA commencement (1 July 2024)."""
    if not incident_date:
        return AgentResult.ok(
            data={
                "regime": "needs_review",
                "incident_date": None,
                "commencement_date": BNS_COMMENCEMENT.isoformat(),
                "cross_references": [],
            },
            limitations=["Incident date is unknown; transitional applicability must be reviewed."],
        )

    try:
        inc = date.fromisoformat(incident_date)
    except ValueError:
        return AgentResult.fail(f"Invalid ISO incident_date: {incident_date!r}")

    if inc < BNS_COMMENCEMENT:
        regime = "pre_2024_legacy_codes"
        note = (
            "Incident predates 2024-07-01; older statutes (IPC/CrPC/IEA) generally apply "
            "subject to savings clauses and official confirmation."
        )
    else:
        regime = "post_2024_new_codes"
        note = (
            "Incident is on or after 2024-07-01; BNS/BNSS/BSA generally apply "
            "subject to official India Code commencement verification."
        )

    xrefs = (
        legal_db.get_cross_references(act, section_no)
        if act and section_no
        else []
    )
    return AgentResult.ok(
        data={
            "regime": regime,
            "incident_date": inc.isoformat(),
            "commencement_date": BNS_COMMENCEMENT.isoformat(),
            "note": note,
            "cross_references": xrefs,
        },
        provenance={"rule": "BNS_COMMENCEMENT_2024_07_01"},
        limitations=[
            "Verify transitional provisions and exact commencement dates against India Code."
        ],
    )


def legal_get_section(
    legal_db: LegalDatabase,
    *,
    act: str,
    section_no: str,
    language: str = "en",
) -> AgentResult:
    """Fetch exact statutory section text from the stored official legal library."""
    row = legal_db.get_section(act=act, section_no=section_no, language=language)
    if not row:
        return AgentResult.ok(
            data={"found": False, "message": NO_SOURCE_MESSAGE},
            limitations=[NO_SOURCE_MESSAGE],
        )
    return AgentResult.ok(
        data={"found": True, "section": row},
        provenance={
            "chunk_id": row["chunk_id"],
            "act": row["act"],
            "section_no": row["section_no"],
            "source_url": row["source_url"],
            "retrieval_date": row["retrieval_date"],
            "doc_hash": row["doc_hash"],
        },
    )


def legal_search(
    legal_db: LegalDatabase,
    *,
    query: str,
    top_k: int = 5,
    act: Optional[str] = None,
    language: Optional[str] = None,
    dense_chunk_ids: Optional[List[str]] = None,
    incident_date: Optional[str] = None,
    min_rrf_score: float = 0.01,
) -> AgentResult:
    """Hybrid legal search combining SQLite FTS5 keyword hits and optional dense hits via RRF."""
    cleaned = (query or "").strip()
    if not cleaned:
        return AgentResult.fail("Search query cannot be empty.")

    fts_rows = legal_db.fts_search(cleaned, limit=max(top_k * 2, 10), act=act, language=language)
    by_id: Dict[str, Dict[str, Any]] = {r["chunk_id"]: r for r in fts_rows}
    ranked_lists: List[List[str]] = [[r["chunk_id"] for r in fts_rows]]
    if dense_chunk_ids:
        ranked_lists.append(dense_chunk_ids)

    rrf_scores = reciprocal_rank_fusion(ranked_lists)
    ordered = sorted(rrf_scores.items(), key=lambda kv: kv[1], reverse=True)

    chunks: List[Dict[str, Any]] = []
    for idx, (chunk_id, score) in enumerate(ordered[:top_k], start=1):
        if score < min_rrf_score:
            continue
        row = by_id.get(chunk_id)
        if not row:
            continue
        item = dict(row)
        item["label"] = f"S{idx}"
        item["rrf_score"] = round(score, 6)
        chunks.append(item)

    if not chunks:
        return AgentResult.ok(
            data={"chunks": [], "message": NO_SOURCE_MESSAGE},
            limitations=[NO_SOURCE_MESSAGE],
            provenance={"query": cleaned, "act": act, "incident_date": incident_date},
        )

    date_info = None
    if incident_date:
        date_res = check_applicability_date(legal_db, incident_date=incident_date)
        date_info = date_res.data

    return AgentResult.ok(
        data={"chunks": chunks, "date_check": date_info},
        provenance={
            "query": cleaned,
            "labels": [c["label"] for c in chunks],
            "sources": [f"{c['act']} s.{c['section_no']}" for c in chunks],
        },
        limitations=[
            "Retrieved chunks are for possible applicability analysis only, not legal advice."
        ],
    )
