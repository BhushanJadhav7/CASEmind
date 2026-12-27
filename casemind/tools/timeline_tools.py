"""Timeline tools (L5): store and order case events while preserving original timestamps."""

from datetime import datetime, timezone
from typing import Optional

from casemind.agents.base import AgentResult
from casemind.data.case_db import CaseDatabase


def _try_normalize_iso(raw_ts: str) -> tuple[Optional[str], bool]:
    try:
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).isoformat(), True
        return dt.isoformat(), False
    except ValueError:
        return None, False


def add_timeline_event(
    case_db: CaseDatabase,
    *,
    case_id: str,
    timestamp_original: str,
    source_type: str,
    source_ref: str,
    description: str,
) -> AgentResult:
    """Record a timeline event keeping both original and normalized timestamps."""
    if not case_db.get_case(case_id):
        return AgentResult.fail(f"Case not found: {case_id}")
    norm, tz_known = _try_normalize_iso(timestamp_original)
    event_id = case_db.add_timeline_event(
        case_id=case_id,
        timestamp_original=timestamp_original,
        timestamp_normalised=norm,
        timezone_known=tz_known,
        source_type=source_type,
        source_ref=source_ref,
        description=description,
    )
    return AgentResult.ok(
        data={
            "event_id": event_id,
            "timestamp_original": timestamp_original,
            "timestamp_normalised": norm,
            "timezone_known": tz_known,
        },
        limitations=(
            [] if tz_known else ["Original timezone is unknown; relative ordering requires review."]
        ),
    )


def build_timeline(case_db: CaseDatabase, *, case_id: str) -> AgentResult:
    """Return ordered timeline events for a case."""
    if not case_db.get_case(case_id):
        return AgentResult.fail(f"Case not found: {case_id}")
    events = case_db.list_timeline_events(case_id)
    return AgentResult.ok(
        data={"case_id": case_id, "events": events, "count": len(events)},
        provenance={"case_id": case_id, "tool": "timeline.build"},
    )
