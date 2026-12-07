"""Polished workflow panel that reads the real backend orchestration output."""

from __future__ import annotations

from html import escape
from typing import Any

import streamlit as st

from backend.orchestrator.orchestrator import run_multi_agent_workflow as run_workflow
from backend.orchestrator.schemas import WorkflowRequest
from backend.services import pipeline_stub as pipe

def _sample_payload() -> dict[str, Any]:
    """Return a clean realistic default payload for the panel."""
    return {
        "customer_message": "I was charged twice and I need this fixed today.",
        "intent": "Refund / billing",
        "emotion": "Frustrated",
        "frustration_trend": "rising",
        "kb_query": "duplicate charge refund policy",
        "matched_kb": [
            "Billing policy",
            "Refund window",
            "Duplicate payment guidance",
        ],
    }


def _dedupe_names(items: Any) -> list[str]:
    """Normalize KB match entries into readable file names or document labels."""
    if not isinstance(items, list):
        items = [items]

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            name = item.get("doc_name") or item.get("source") or item.get("file_name") or item.get("name")
        else:
            name = item

        if not isinstance(name, str):
            continue
        label = name.strip()
        if label and label not in seen:
            cleaned.append(label)
            seen.add(label)
    return cleaned


def _frustration_trend(frustration: Any) -> str:
    """Map an emotion score to a readable customer-trend label."""
    try:
        score = int(frustration)
    except (TypeError, ValueError):
        return "stable"

    if score >= 70:
        return "rising"
    if score >= 40:
        return "elevated"
    return "stable"


def _normalize_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize either a backend result or a demo payload into a common UI shape."""
    default = _sample_payload()
    if not isinstance(payload, dict):
        return default

    if "result" in payload and isinstance(payload["result"], dict):
        payload = payload["result"]

    if "workflow" in payload and isinstance(payload["workflow"], dict):
        payload = payload["workflow"]

    if "matched_kb" in payload:
        raw_matches = payload["matched_kb"]
        has_explicit_matches = True
    elif "kb_matches" in payload:
        raw_matches = payload["kb_matches"]
        has_explicit_matches = True
    else:
        raw_matches = default["matched_kb"]
        has_explicit_matches = False

    matched_kb = _dedupe_names(raw_matches)

    frustration = payload.get("frustration")
    if "frustration_trend" not in payload and "trend" not in payload and frustration is not None:
        trend = _frustration_trend(frustration)
    else:
        trend = payload.get("frustration_trend") or payload.get("trend") or default["frustration_trend"]

    normalized = {
        "customer_message": payload.get("customer_message") or payload.get("message") or default["customer_message"],
        "intent": payload.get("intent") or default["intent"],
        "emotion": payload.get("emotion") or default["emotion"],
        "frustration_trend": trend,
        "kb_query": payload.get("kb_query") or payload.get("query_context") or default["kb_query"],
        "matched_kb": matched_kb if has_explicit_matches else default["matched_kb"],
    }

    return normalized


def _coerce_workflow_payload(message: str) -> dict[str, Any]:
    """Run the real multi-agent workflow and expose its intent and KB results."""
    clean_message = (message or "").strip()
    default = _sample_payload()

    if not clean_message:
        return default

    session_id = "sess-workflow-demo"
    session_data = {
        "session_id": session_id,
        "mode": "Manual",
        "product": "Acme Online Store",
        "scenario": "",
        "persona": "Calm",
        "max_turns": 1,
        "messages": [],
        "analyses": [],
        "tone": [],
        "kb_documents": [],
        "status": "configured",
    }

    class _DemoSessionManager:
        """Provide the one-turn session required by the production orchestrator."""

        def get_session(self, requested_id: str) -> dict[str, Any] | None:
            return session_data if requested_id == session_id else None

    try:
        response = run_workflow(
            WorkflowRequest(
                session_id=session_id,
                message=clean_message,
            ),
            session_manager=_DemoSessionManager(),
        )

        result = getattr(response, "result", None)
        if getattr(response, "status", None) != "completed" or not isinstance(result, dict):
            return _normalize_payload({
                "customer_message": clean_message,
                "intent": "Analysis unavailable",
                "emotion": "Unknown",
                "frustration_trend": "stable",
                "kb_query": clean_message,
                "matched_kb": [],
            })

        # The production orchestrator returns each specialist agent's output
        # under its own key. Keep a top-level fallback for focused unit tests
        # and older serialized responses.
        sentiment = result.get("intent_sentiment") or result
        knowledge = result.get("knowledge_recommendation") or {}
        passages = (
            knowledge.get("passages", [])
            if isinstance(knowledge, dict)
            else []
        )
        frustration = sentiment.get(
            "frustration",
            sentiment.get("frustration_percent", 0),
        )

        return _normalize_payload({
            "customer_message": clean_message,
            "intent": sentiment.get("intent") or default["intent"],
            "emotion": sentiment.get("emotion") or default["emotion"],
            "frustration": frustration,
            "frustration_trend": _frustration_trend(frustration),
            "kb_query": knowledge.get("query") or clean_message,
            # Only show passages returned by the Knowledge Recommendation Agent.
            # Do not substitute raw RAG chunks from the legacy pipeline.
            "matched_kb": _dedupe_names(passages),
        })

    except Exception:
        # Fail visibly rather than presenting unrelated raw-RAG or sample matches.
        return _normalize_payload({
            "customer_message": clean_message,
            "intent": "Analysis unavailable",
            "emotion": "Unknown",
            "frustration_trend": "stable",
            "kb_query": clean_message,
            "matched_kb": [],
        })


def render() -> None:
    """Render a clean, responsive, live workflow panel driven by user input."""
    if "workflow_payload" not in st.session_state:
        st.session_state["workflow_payload"] = _coerce_workflow_payload(_sample_payload()["customer_message"])

    payload = _normalize_payload(st.session_state.get("workflow_payload"))

    st.markdown(
        """
        <style>
            .agent-shell {
                background: linear-gradient(180deg, #f8f7f9 0%, #f3eef1 100%);
                border: 1px solid rgba(15, 23, 42, 0.08);
                border-radius: 18px;
                padding: 1.1rem;
                margin-top: 0.75rem;
                width: 100%;
                box-sizing: border-box;
            }
            .agent-panel {
                background: rgba(255,255,255,0.52);
                border: 1px solid rgba(15, 23, 42, 0.08);
                border-radius: 14px;
                padding: 1rem;
                box-shadow: 0 10px 26px rgba(15, 23, 42, 0.04);
            }
            .agent-header {
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 1rem;
                margin-bottom: 0.9rem;
            }
            .agent-title {
                font-size: clamp(1.5rem, 2vw, 2.3rem);
                font-weight: 700;
                color: #111827;
                margin: 0;
                letter-spacing: -0.03em;
            }
            .agent-live {
                font-size: 0.72rem;
                letter-spacing: 0.08em;
                text-transform: uppercase;
                background: rgba(16, 185, 129, 0.12);
                color: #0f766e;
                border: 1px solid rgba(16, 185, 129, 0.35);
                border-radius: 999px;
                padding: 0.35rem 0.7rem;
                font-weight: 700;
            }
            .agent-message {
                background: rgba(249,250,251,0.85);
                border: 1px solid rgba(15, 23, 42, 0.08);
                border-radius: 12px;
                padding: 0.9rem 1rem;
                margin-bottom: 1rem;
                color: #111827;
                line-height: 1.5;
            }
            .agent-metrics {
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
                gap: 0.8rem;
                margin-bottom: 1rem;
            }
            .agent-metric {
                background: rgba(255,255,255,0.62);
                border: 1px solid rgba(15, 23, 42, 0.08);
                border-radius: 12px;
                padding: 0.8rem 0.9rem;
            }
            .agent-metric .label {
                display: block;
                font-size: 0.7rem;
                letter-spacing: 0.08em;
                text-transform: uppercase;
                color: #6b7280;
                margin-bottom: 0.35rem;
            }
            .agent-metric .value {
                display: block;
                font-size: 1rem;
                font-weight: 700;
                color: #111827;
            }
            .agent-kb {
                background: rgba(255,255,255,0.42);
                border: 1px solid rgba(15, 23, 42, 0.08);
                border-radius: 12px;
                padding: 0.8rem 0.9rem;
            }
            .agent-kb ul {
                margin: 0.6rem 0 0 1.1rem;
                padding: 0;
                color: #1f2937;
            }
            .agent-kb li {
                margin: 0.35rem 0;
                line-height: 1.5;
            }
            @media (max-width: 700px) {
                .agent-header {
                    flex-direction: column;
                    align-items: flex-start;
                }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        col_input, col_demo = st.columns([1.1, 1.1], gap="large")

        with col_input:
            form = st.form("workflow_customer_form")
            with form:
                message_input = st.text_area(
                    "Customer message",
                    value=payload["customer_message"],
                    height=150,
                    key="workflow_customer_input",
                )
                submitted = st.form_submit_button("Analyze message", use_container_width=True)

            if submitted:
                text = (message_input or "").strip()
                if text:
                    st.session_state["workflow_payload"] = _coerce_workflow_payload(text)
                    payload = _normalize_payload(st.session_state.get("workflow_payload"))

            st.caption("Submit the customer message to trigger a workflow analysis.")

            if st.button("Use sample message", use_container_width=True):
                sample = _sample_payload()["customer_message"]
                st.session_state["workflow_payload"] = _coerce_workflow_payload(sample)
                payload = _normalize_payload(st.session_state.get("workflow_payload"))

        with col_demo:
            customer_text = escape(str(payload["customer_message"]))
            intent_text = escape(str(payload["intent"]))
            emotion_text = escape(str(payload["emotion"]))
            trend_text = escape(str(payload["frustration_trend"]))
            kb_items = [escape(str(item)) for item in payload.get("matched_kb", [])[:3]]
            kb_html = "".join(f"<li>{item}</li>" for item in kb_items) or "<li>No KB matches returned.</li>"

            st.markdown(
                f"""
                <div class="agent-shell">
                    <div class="agent-panel">
                        <div class="agent-header">
                            <div class="agent-title">Agent workflow response</div>
                            <div class="agent-live">Live</div>
                        </div>
                        <div class="agent-message">{customer_text}</div>
                        <div class="agent-metrics">
                            <div class="agent-metric"><span class="label">Intent</span><span class="value">{intent_text}</span></div>
                            <div class="agent-metric"><span class="label">Emotion</span><span class="value">{emotion_text}</span></div>
                            <div class="agent-metric"><span class="label">Trend</span><span class="value">{trend_text}</span></div>
                        </div>
                        <div class="agent-kb">
                            <div class="label" style="font-size:0.72rem; letter-spacing:0.08em; text-transform:uppercase; color:#6b7280; font-weight:700;">Knowledge matches</div>
                            <ul>{kb_html}</ul>
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
