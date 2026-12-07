from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.config import SESSIONS_DIR

DIR = SESSIONS_DIR


def new_id() -> str:
    return f"sess-{uuid.uuid4().hex[:8]}"


def _normalize_session_dict(raw: dict[str, Any], sid: str) -> dict[str, Any]:
    config = raw.get("config") or {}
    metadata = raw.get("metadata") or {}

    mode_raw = str(raw.get("mode") or config.get("mode") or "Simulator")
    mode_norm = mode_raw.capitalize()

    if mode_norm not in ("Simulator", "Manual", "Replay"):
        mode_norm = "Simulator"

    prod = raw.get("product")

    if not prod:
        prod_ctx = raw.get("product_context")

        if isinstance(prod_ctx, dict):
            prod = prod_ctx.get("product")
        elif prod_ctx:
            prod = str(prod_ctx)
        else:
            prod = config.get("product", "Acme Online Store")

    prod = str(prod or "Acme Online Store").strip()

    scenario = raw.get("scenario") or config.get("scenario") or ""

    if mode_norm == "Simulator":
        persona = (
            raw.get("persona")
            or raw.get("customer_persona")
            or metadata.get("persona")
            or "Calm"
        )
    else:
        persona = None

    if mode_norm == "Simulator":
        max_turns = (
            raw.get("max_turns")
            or metadata.get("max_turns")
            or 5
        )

        try:
            max_turns = int(max_turns)
        except (ValueError, TypeError):
            max_turns = 5
    else:
        max_turns = None

    if mode_norm == "Replay":
        replay_tx = (
            raw.get("replay_transcript")
            or metadata.get("replay_script")
            or []
        )
    else:
        replay_tx = None

    status = raw.get("status", "configured")

    # Convert legacy nested-format active sessions to the configured state.
    is_legacy_format = (
        "product" not in raw
        and isinstance(raw.get("product_context"), dict)
    )

    if is_legacy_format and str(status).lower() == "active":
        status = "configured"

    kb_docs = raw.get("kb_documents")

    if kb_docs is None:
        kb_docs = []

    created_at = raw.get("created_at") or raw.get("saved_at")

    if not created_at:
        created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    else:
        try:
            if isinstance(created_at, str) and "T" in created_at:
                dt = datetime.fromisoformat(created_at)
                created_at = dt.astimezone().isoformat(timespec="seconds")
        except (ValueError, TypeError):
            pass

    return {
        "session_id": sid,
        "mode": mode_norm,
        "product": prod,
        "scenario": scenario,
        "persona": persona,
        "max_turns": max_turns,
        "replay_transcript": replay_tx,
        "kb_documents": kb_docs,
        "status": status,
        "created_at": str(created_at),
        "started_at": raw.get("started_at"),
        "ended_at": raw.get("ended_at"),
        "duration_seconds": raw.get("duration_seconds"),
        "resolution_status": raw.get("resolution_status", "Unverified"),
        "resolution_evidence": raw.get("resolution_evidence", ""),
        "end_reason": raw.get("end_reason", ""),
        "final_report": raw.get("final_report"),
        "messages": raw.get("messages", []),
        "analyses": raw.get("analyses", []),
        "tone": raw.get("tone", []),
        "replay_idx": raw.get("replay_idx", 0),
        "customer_type": raw.get("customer_type"),
        "emotional_progression": raw.get("emotional_progression"),
        "num_messages": raw.get("num_messages"),
        "post_interaction_summary": raw.get("post_interaction_summary"),
        "supervisor_handover": raw.get("supervisor_handover"),
    }


def save(session_data: Any) -> str:
    DIR.mkdir(parents=True, exist_ok=True)

    if isinstance(session_data, dict):
        raw = session_data.copy()
    elif hasattr(session_data, "model_dump"):
        raw = session_data.model_dump()
    elif hasattr(session_data, "dict"):
        raw = session_data.dict()
    elif hasattr(session_data, "__dict__"):
        raw = vars(session_data).copy()
    else:
        raise TypeError("Unsupported session data type")

    sid = str(raw.get("session_id") or new_id())
    raw["session_id"] = sid

    normalized = _normalize_session_dict(raw, sid)

    path = DIR / f"{sid}.json"

    path.write_text(
        json.dumps(normalized, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return sid


def load(sid: str) -> dict[str, Any] | None:
    path = DIR / f"{sid}.json"

    if not path.exists():
        return None

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))

        if not isinstance(raw, dict):
            return None

        return _normalize_session_dict(raw, sid)

    except (json.JSONDecodeError, OSError):
        return None


def count() -> int:
    if not DIR.exists():
        return 0

    return len(list(DIR.glob("sess-*.json")))


def list_sessions(limit: int | None = None) -> list[tuple]:
    if not DIR.exists():
        return []

    sessions = []

    for path in DIR.glob("sess-*.json"):
        session = load(path.stem)

        if not session:
            continue

        sessions.append(
            (
                session["session_id"],
                session["created_at"],
                session["mode"],
                session["product"],
                session["persona"],
                session["max_turns"],
            )
        )

    sessions.sort(key=lambda item: item[1], reverse=True)

    if limit is not None:
        sessions = sessions[:limit]

    return sessions


def delete_session(sid: str) -> bool:
    path = DIR / f"{sid}.json"

    if not path.exists():
        return False

    path.unlink()
    return True


def delete_all_sessions() -> int:
    if not DIR.exists():
        return 0

    files = list(DIR.glob("sess-*.json"))

    for path in files:
        path.unlink()

    return len(files)
