
"""Performance Analytics Dashboard."""

from collections import Counter

import streamlit as st

from backend.services import storage


def collect_analytics():
    """Collect metrics from completed sessions."""
    all_sessions = [
        storage.load(item[0])
        for item in storage.list_sessions()
    ]

    all_sessions = [s for s in all_sessions if s]
    completed = [
        s for s in all_sessions
        if s.get("status") == "completed"
    ]

    scores = []
    risks = []
    intents = Counter()
    documents = Counter()
    risk_flags = Counter()
    resolution = Counter()

    for session in completed:
        resolution[session.get("resolution_status", "Unknown")] += 1

        for entry in session.get("tone", []):
            score = entry.get("score")
            if isinstance(score, (int, float)):
                scores.append(score)

        for analysis in session.get("analyses", []):
            risk = analysis.get("risk")
            if isinstance(risk, (int, float)):
                risks.append(risk)

            intent = analysis.get("intent")
            if intent:
                intents[intent] += 1

            for flag in analysis.get("warning_flags", []):
                risk_flags[flag] += 1

            for chunk in analysis.get("chunks", []):
                document = (
                    chunk.get("doc_name")
                    or chunk.get("source")
                )
                if document:
                    documents[document] += 1

    return {
        "total": len(all_sessions),
        "completed": len(completed),
        "scores": scores,
        "risks": risks,
        "intents": intents,
        "documents": documents,
        "risk_flags": risk_flags,
        "resolution": resolution,
    }


def render():
    st.title("📊 Performance Analytics")
    st.caption(
        "Cross-session insights from saved customer support interactions."
    )

    data = collect_analytics()

    total = data["total"]
    completed = data["completed"]
    scores = data["scores"]
    risks = data["risks"]

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total Sessions", total)
    col2.metric("Completed Sessions", completed)
    col3.metric(
        "Average Reply Score",
        f"{sum(scores) / len(scores):.1f}/100" if scores else "N/A",
    )
    col4.metric(
        "Average Escalation Risk",
        f"{sum(risks) / len(risks):.1f}/100" if risks else "N/A",
    )

    st.divider()

    if not completed:
        st.info("Complete some sessions to view performance analytics.")
        return

    st.subheader("Resolution Status")
    resolution = data["resolution"]

    if resolution:
        st.bar_chart(resolution)

    st.subheader("Escalation Risk Overview")

    if risks:
        risk_counts = {
            "Low (0–29)": sum(r < 30 for r in risks),
            "Medium (30–59)": sum(30 <= r < 60 for r in risks),
            "High (60–79)": sum(60 <= r < 80 for r in risks),
            "Critical (80–100)": sum(r >= 80 for r in risks),
        }
        st.bar_chart(risk_counts)

    st.divider()

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Frequent Customer Intents")
        if data["intents"]:
            st.bar_chart(data["intents"].most_common(10))
        else:
            st.info("No intent data available.")

    with col2:
        st.subheader("Frequently Retrieved Documents")
        if data["documents"]:
            st.bar_chart(data["documents"].most_common(10))
        else:
            st.info("No knowledge retrieval data available.")

    st.subheader("Escalation Warning Triggers")

    if data["risk_flags"]:
        st.bar_chart(data["risk_flags"])
    else:
        st.info("No escalation warning flags recorded.")

    st.subheader("Session Mode Distribution")

    mode_counts = Counter(s.get("mode", "Unknown") for s in [
        storage.load(item[0])
        for item in storage.list_sessions()
    ] if s)

    if mode_counts:
        st.bar_chart(mode_counts)

    st.caption(
        "Metrics are calculated from completed sessions only, "
        "except Total Sessions and Session Mode Distribution."
    )
