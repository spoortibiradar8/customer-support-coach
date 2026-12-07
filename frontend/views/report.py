
"""Post-interaction report for completed coaching sessions."""

import re
import streamlit as st

from backend.services import storage


def format_duration(seconds):
    if seconds is None:
        return "Not available"

    try:
        seconds = max(0, int(seconds))
    except (ValueError, TypeError):
        return "Not available"

    minutes, remaining = divmod(seconds, 60)

    if minutes:
        return f"{minutes} min {remaining} sec"

    return f"{remaining} sec"


def get_messages(messages, roles):
    return [
        message for message in messages
        if str(message.get("role", "")).lower() in roles
    ]


def get_suggested_response(analysis):
    escalation_phrase = analysis.get("de_escalation_phrase")
    knowledge_suggestion = analysis.get("knowledge_suggestion")
    emotion = analysis.get("emotion", "Neutral")

    if isinstance(emotion, list):
        emotion = emotion[0] if emotion else "Neutral"

    if not isinstance(emotion, str):
        emotion = "Neutral"

    emotion = emotion.strip().lower()

    emotion_mapping = {
        "anger": "Angry",
        "angry": "Angry",
        "frustration": "Frustrated",
        "frustrated": "Frustrated",
        "neutral": "Neutral",
        "satisfaction": "Satisfied",
        "satisfied": "Satisfied",
        "happiness": "Satisfied",
        "happy": "Satisfied",
    }

    emotion = emotion_mapping.get(emotion, "Neutral")

    response_openers = {
        "Angry": (
            "I sincerely apologize for the frustration "
            "you have experienced. I'll take ownership "
            "of helping resolve this."
        ),
        "Frustrated": (
            "I'm sorry you're experiencing this issue. "
            "Let's work through this together."
        ),
        "Neutral": (
            "Thanks for sharing those details. "
            "I'll help you with this."
        ),
        "Satisfied": (
            "I'm glad to hear things are working well!"
        ),
    }

    response_opener = response_openers.get(
        emotion,
        response_openers["Neutral"],
    )

    if analysis.get("requires_supervisor") and escalation_phrase:
        suggested_response = escalation_phrase

        if knowledge_suggestion:
            suggested_response += (
                "\n\nIn parallel, please try these steps: "
                + knowledge_suggestion
            )

    elif knowledge_suggestion:
        suggested_response = (
            response_opener
            + "\n\n"
            + knowledge_suggestion
        )

    elif escalation_phrase:
        suggested_response = escalation_phrase

    else:
        suggested_response = analysis.get(
            "suggestion",
            "No suggested response recorded.",
        )

    return suggested_response


def build_conversation_summary(messages, analyses):
    """Build a structured summary from recorded conversation data."""

    customers = get_messages(messages, {"customer", "user"})
    agents = get_messages(messages, {"agent", "assistant"})

    concerns = [
        message.get("text", "")
        for message in customers
        if message.get("text")
    ]

    replies = [
        message.get("text", "")
        for message in agents
        if message.get("text")
    ]

    intents = list(dict.fromkeys(
        analysis.get("intent")
        for analysis in analyses
        if analysis.get("intent")
    ))

    return {
        "customer_issue": concerns[0] if concerns else "Not recorded",
        "customer_concerns": concerns,
        "agent_actions": replies,
        "identified_intents": intents,
        "customer_turns": len(customers),
        "agent_replies": len(agents),
    }


def calculate_resolution_quality(data, messages):
    """Assess resolution using recorded outcome and supporting evidence."""

    agents = get_messages(messages, {"agent", "assistant"})

    resolution_status = str(
        data.get("resolution_status", "Unverified")
    ).strip().lower()

    evidence = data.get("resolution_evidence")

    if resolution_status == "resolved" and evidence:
        status = "Resolved"
    elif resolution_status == "unresolved":
        status = "Unresolved"
    elif agents:
        status = "Partially addressed — outcome unverified"
    else:
        status = "Insufficient evidence"

    return {
        "status": status,
        "evidence": evidence,
        "agent_replies": len(agents),
    }


def build_coaching_feedback(tone):
    """Extract strengths and improvement areas from evaluation notes."""

    strengths = []
    improvements = []

    for evaluation in tone:
        if not isinstance(evaluation, dict):
            continue

        for note in evaluation.get("notes", []):
            clean_note = note.strip()

            match = re.search(
                r"(.+?)\s*\((\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)\)",
                clean_note,
            )

            if not match:
                continue

            earned = float(match.group(2))
            maximum = float(match.group(3))

            if maximum <= 0:
                continue

            if earned >= maximum:
                strengths.append(clean_note)
            else:
                improvements.append(clean_note)

    return {
        "strengths": list(dict.fromkeys(strengths)),
        "improvements": list(dict.fromkeys(improvements)),
    }


def get_frustration_trend(values):
    """Describe the change in customer frustration."""

    if not values:
        return "Not available"

    if len(values) == 1:
        return "Only one frustration observation is available."

    difference = values[-1] - values[0]

    if difference >= 5:
        return "Customer frustration increased during the interaction."
    elif difference <= -5:
        return "Customer frustration decreased during the interaction."

    return "Customer frustration remained relatively stable."


def render():
    st.markdown(
        "<h1>Post-Interaction Report</h1>"
        '<p class="page-subtitle">Review your session performance '
        "and coaching feedback below.</p>",
        unsafe_allow_html=True,
    )

    sid = st.session_state.get("report_session_id")

    if not sid:
        st.warning("No session selected for the report.")
        return

    data = storage.load(sid)

    if not data:
        st.error("The requested session could not be found.")
        return

    if data.get("status") != "completed":
        st.warning("This session has not been completed yet.")
        return

    messages = data.get("messages") or []
    analyses = data.get("analyses") or []
    tone = data.get("tone") or []

    customer_messages = get_messages(messages, {"customer", "user"})
    agent_messages = get_messages(messages, {"assistant", "agent"})

    st.caption(f"Session ID: {sid}")

    # --------------------------------------------------
    # Conversation Summary
    # --------------------------------------------------

    summary = build_conversation_summary(messages, analyses)

    st.subheader("Conversation Summary")

    st.markdown("**Main Customer Issue**")
    st.write(summary["customer_issue"])

    st.markdown("**Customer Concerns**")

    if summary["customer_concerns"]:
        for concern in summary["customer_concerns"]:
            st.write(f"- {concern}")
    else:
        st.info("No customer concerns were recorded.")

    st.markdown("**Agent Actions and Responses**")

    if summary["agent_actions"]:
        for reply in summary["agent_actions"]:
            st.write(f"- {reply}")
    else:
        st.info("No agent replies were recorded.")

    if summary["identified_intents"]:
        st.markdown("**Identified Intents**")
        st.write(", ".join(summary["identified_intents"]))

    st.caption(
        f"Customer turns: {summary['customer_turns']} | "
        f"Agent replies: {summary['agent_replies']}"
    )

    st.divider()

    # --------------------------------------------------
    # Session Overview
    # --------------------------------------------------

    with st.container(border=True):
        st.subheader("Session Overview")

        col1, col2, col3, col4 = st.columns(4)

        col1.metric("Mode", data.get("mode") or "Not available")
        col2.metric("Customer turns", len(customer_messages))
        col3.metric("Agent replies", len(agent_messages))
        col4.metric(
            "Duration",
            format_duration(data.get("duration_seconds")),
        )

        col1, col2, col3 = st.columns(3)

        col1.write("**Product**")
        col1.write(data.get("product") or "Not available")

        col2.write("**Resolution**")
        col2.write(data.get("resolution_status") or "Unverified")

        col3.write("**Session status**")
        col3.write("Completed")

        st.caption(
            f"Started: {data.get('created_at') or 'Not available'}"
        )
        st.caption(
            f"Ended: {data.get('ended_at') or 'Not available'}"
        )

    st.divider()

    # --------------------------------------------------
    # Customer Journey
    # --------------------------------------------------

    st.subheader("Customer Journey")

    if analyses:
        frustration = [
            item.get("frustration", 0)
            for item in analyses
        ]

        risk = [
            item.get("risk", 0)
            for item in analyses
        ]

        import pandas as pd

        journey = pd.DataFrame({
            "Turn": [f"Turn {i}" for i in range(1, len(frustration) + 1)],
            "Frustration (%)": frustration,
            "Escalation Risk (%)": risk,
        })

        journey = journey.set_index("Turn")

        st.line_chart(journey)
        col1, col2, col3 = st.columns(3)

        col1.metric("Starting frustration", f"{frustration[0]}%")
        col2.metric("Peak frustration", f"{max(frustration)}%")
        col3.metric("Final frustration", f"{frustration[-1]}%")

        col1, col2, col3 = st.columns(3)

        col1.metric("Peak escalation risk", f"{max(risk)}%")
        col2.metric("Final escalation risk", f"{risk[-1]}%")
        col3.metric(
            "Overall frustration trend",
            get_frustration_trend(frustration),
        )

        st.caption(
            "Each data point represents one analyzed customer turn."
        )
    else:
        st.info("Customer journey analysis is not available.")

    st.divider()

    # --------------------------------------------------
    # Resolution Outcome
    # --------------------------------------------------

    st.subheader("Resolution Outcome")

    quality = calculate_resolution_quality(data, messages)

    st.write("**Outcome Assessment**")
    st.info(quality["status"])

    st.write("**Evidence of Resolution**")

    if quality["evidence"]:
        st.write(quality["evidence"])
    else:
        st.caption(
            "No confirmation or supporting resolution evidence "
            "was recorded for this session."
        )

    st.write("**Agent Replies Recorded**")
    st.write(quality["agent_replies"])

    st.caption(
        "The outcome assessment is based on saved session status "
        "and supporting evidence. Reply quality is evaluated separately."
    )

    st.divider()

    # --------------------------------------------------
    # Escalation Summary
    # --------------------------------------------------

    st.subheader("Escalation Summary")

    if analyses:
        peak = max(
            analyses,
            key=lambda item: item.get("risk", 0),
        )
        final = analyses[-1]

        col1, col2, col3 = st.columns(3)

        col1.metric(
            "Final risk level",
            str(final.get("risk_level", "Not available")).upper(),
        )

        col2.metric(
            "Peak risk",
            f"{peak.get('risk', 0)}%",
        )

        col3.metric(
            "Frustration trend",
            str(
                final.get("frustration_trend", "Not available")
            ).title(),
        )

        st.write("**Reason for escalation assessment**")
        st.write(
            final.get("risk_reason")
            or "No escalation reason recorded."
        )

        flags = final.get("warning_flags") or []

        st.write("**Warning flags**")

        if flags:
            for flag in flags:
                st.warning(str(flag))
        else:
            st.success("No escalation warning flags recorded.")

        st.write("**Supervisor handover**")

        if final.get("requires_supervisor") is True:
            st.warning("Supervisor handover recommended.")
        elif final.get("requires_supervisor") is False:
            st.write("Supervisor handover not required.")
        else:
            st.write("Not available.")

        handover = data.get("supervisor_handover")

        if handover:
            st.write(
                f"**Assignment status:** "
                f"{handover.get('status', 'Not available')}"
            )
            st.write(
                f"**Handover risk score:** "
                f"{handover.get('risk_score', 'Not available')}%"
            )
            st.write(
                f"**Handover reason:** "
                f"{handover.get('reason') or 'Not available'}"
            )

            if handover.get("assigned_to"):
                st.write(
                    f"**Assigned supervisor:** {handover['assigned_to']}"
                )
                st.write(
                    f"**Assigned at:** "
                    f"{handover.get('assigned_at') or 'Not available'}"
                )

            if handover.get("completed_at"):
                st.write(
                    f"**Handover completed at:** {handover['completed_at']}"
                )
        else:
            st.info("No supervisor assignment has been recorded.")

        st.write("**Tier-2 eligibility**")
        st.write(
            "Eligible" if final.get("tier2_eligible") is True
            else "Not eligible" if final.get("tier2_eligible") is False
            else "Not available"
        )
    else:
        st.info("Escalation analysis is not available.")

    st.divider()

    # --------------------------------------------------
    # Knowledge Assistance
    # --------------------------------------------------

    st.subheader("Knowledge Assistance")

    knowledge_items = []

    for analysis in analyses:
        knowledge_items.extend(analysis.get("chunks") or [])

    unique_items = {}

    for item in knowledge_items:
        name = (
            item.get("doc_name")
            or item.get("source")
            or "Unknown document"
        )
        unique_items[name] = item

    if unique_items:
        for index, (name, item) in enumerate(
            unique_items.items(),
            start=1,
        ):
            with st.container(border=True):
                st.write(f"**{index}. {name}**")
                st.write(
                    f"Relevance score: "
                    f"{item.get('score', 'Not available')}"
                )
                st.write(
                    f"Page: {item.get('page', 'Not available')}"
                )
    else:
        st.info("No knowledge retrieval details were saved.")

    st.divider()

    # --------------------------------------------------
    # Agent Performance
    # --------------------------------------------------

    st.subheader("Agent Performance")

    if tone:
        scores = [
            item.get("score")
            for item in tone
            if isinstance(item, dict)
            and isinstance(item.get("score"), (int, float))
        ]

        if scores:
            st.metric(
                "Average reply evaluation",
                f"{sum(scores) / len(scores):.1f}/100",
            )
        else:
            st.info("Reply evaluation scores are not available.")
    else:
        st.info(
            "No agent reply evaluation was saved for this session. "
            "Agent performance cannot be scored without an evaluated reply."
        )

    st.divider()

    # --------------------------------------------------
    # Personalized Coaching Feedback
    # --------------------------------------------------

    st.subheader("Personalized Coaching Feedback")

    feedback = build_coaching_feedback(tone)

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Strengths**")

        if feedback["strengths"]:
            for strength in feedback["strengths"]:
                st.success(strength)
        else:
            st.info("No fully achieved evaluation criteria recorded.")

    with col2:
        st.markdown("**Areas for Improvement**")

        if feedback["improvements"]:
            for improvement in feedback["improvements"]:
                st.warning(improvement)
        else:
            st.info(
                "No improvement areas identified in the saved evaluations."
            )

    st.caption(
        "Feedback is extracted from the saved reply evaluation criteria."
    )

    st.divider()

    # --------------------------------------------------
    # Post-Interaction Summary Agent
    # --------------------------------------------------

    st.subheader("Post-Interaction Summary Agent")

    agent_summary = data.get("post_interaction_summary") or {}

    if agent_summary:
        summary_status = str(
            agent_summary.get("status", "unknown")
        ).replace("_", " ").title()

        st.caption(
            f"Agent: {agent_summary.get('agent_name', 'PostInteractionSummaryAgent')} "
            f"| Status: {summary_status}"
        )

        if agent_summary.get("status") == "success":
            st.markdown("**Sentiment Journey**")

            sentiment_journey = agent_summary.get("sentiment_journey") or []

            if sentiment_journey:
                journey_rows = []

                for item in sentiment_journey:
                    if not isinstance(item, dict):
                        continue

                    journey_rows.append({
                        "Turn": item.get("turn", "Not available"),
                        "Emotion": item.get("emotion", "Not available"),
                        "Sentiment": item.get("sentiment", "Not available"),
                        "Frustration (%)": item.get("frustration", 0),
                        "Escalation Risk (%)": item.get("risk", 0),
                        "Risk Level": item.get("risk_level", "Not available"),
                    })

                if journey_rows:
                    st.table(journey_rows)
                else:
                    st.info("No sentiment journey details were recorded.")
            else:
                st.info("No sentiment journey details were recorded.")

            frustration_values = []
            for item in sentiment_journey:
                if not isinstance(item, dict):
                    continue
                try:
                    frustration_values.append(float(item.get("frustration", 0)))
                except (TypeError, ValueError):
                    continue

            st.markdown("**Latest Turn Direction**")

            if len(frustration_values) >= 2:
                change = frustration_values[-1] - frustration_values[-2]

                if change >= 12:
                    st.write(
                        f"Rising ({frustration_values[-2]:g}% → "
                        f"{frustration_values[-1]:g}%)"
                    )
                elif change <= -12:
                    st.write(
                        f"Falling ({frustration_values[-2]:g}% → "
                        f"{frustration_values[-1]:g}%)"
                    )
                else:
                    st.write("Stable")
            else:
                st.write("Not enough observations")

            col1, col2 = st.columns(2)

            col1.write("**Overall Frustration Trend**")
            col1.write(
                agent_summary.get("frustration_trend")
                or "Not available"
            )

            col2.write("**Resolution Status**")
            col2.write(
                agent_summary.get("resolution_status")
                or "Not available"
            )

            st.markdown("**Resolution Evidence**")
            resolution_evidence = agent_summary.get("resolution_evidence")

            if resolution_evidence:
                st.write(resolution_evidence)
            else:
                st.caption("No resolution evidence was recorded by the Summary Agent.")

            col1, col2 = st.columns(2)

            with col1:
                st.markdown("**Summary Agent – Coaching Strengths**")
                strengths = agent_summary.get("coaching_strengths") or []

                if strengths:
                    for strength in strengths:
                        st.success(str(strength))
                else:
                    st.info("No coaching strengths identified.")

            with col2:
                st.markdown("**Summary Agent – Improvement Areas**")
                improvements = agent_summary.get("coaching_improvements") or []

                if improvements:
                    for improvement in improvements:
                        st.warning(str(improvement))
                else:
                    st.info("No coaching improvement areas identified.")

            st.markdown("**Summary Agent Recommendations**")
            agent_recommendations = agent_summary.get("recommendations") or []

            if agent_recommendations:
                for recommendation in agent_recommendations:
                    st.write(f"- {recommendation}")
            else:
                st.info("No additional recommendations generated by the Summary Agent.")

        elif agent_summary.get("status") == "no_data":
            st.info("The Summary Agent did not have enough session data to generate a summary.")
        else:
            error_message = agent_summary.get("error")
            st.warning(
                f"The Summary Agent did not complete successfully. "
                f"{error_message or ''}"
            )
    else:
        st.info(
            "No Post-Interaction Summary Agent result is saved for this session. "
            "Complete a new session after the Summary Agent integration to populate this section."
        )

    st.divider()

    # --------------------------------------------------
    # Moment That Mattered
    # --------------------------------------------------

    st.subheader("Moment That Mattered")

    if analyses and customer_messages:
        peak_index = max(
            range(len(analyses)),
            key=lambda index: analyses[index].get("risk", 0),
        )

        customer = (
            customer_messages[peak_index]
            if peak_index < len(customer_messages)
            else None
        )

        analysis = analyses[peak_index]

        if customer:
            st.write("**Customer message**")
            st.info(customer.get("text", ""))

        st.write("**Interaction signals**")
        st.write(
            f"Frustration: {analysis.get('frustration', 0)}% · "
            f"Escalation risk: {analysis.get('risk', 0)}%"
        )

        st.write("**Suggested response**")
        st.write(get_suggested_response(analysis))

        if peak_index < len(agent_messages):
            st.write("**Actual agent reply**")
            st.write(agent_messages[peak_index].get("text", ""))
        else:
            st.caption(
                "No actual agent reply was recorded for this moment."
            )
    else:
        st.info("Not enough interaction data to identify a key moment.")

    st.divider()

    # --------------------------------------------------
    # Coaching Recommendations
    # --------------------------------------------------

    st.subheader("Coaching Recommendations")

    recommendations = []

    if analyses:
        peak_frustration = max(
            item.get("frustration", 0)
            for item in analyses
        )

        peak_risk = max(
            item.get("risk", 0)
            for item in analyses
        )

        if peak_frustration >= 50:
            recommendations.append(
                "Acknowledge customer frustration and use empathetic language."
            )

        if peak_risk >= 50:
            recommendations.append(
                "Consider early supervisor involvement when escalation risk becomes high."
            )

        if peak_frustration < 50 and peak_risk < 50:
            recommendations.append(
                "Continue using clear explanations and actionable next steps."
            )

    if str(data.get("resolution_status", "")).lower() == "unverified":
        recommendations.append(
            "Confirm the customer's outcome before marking the issue as resolved."
        )

    if str(data.get("resolution_status", "")).lower() == "unresolved":
        recommendations.append(
            "Provide a clear next step and follow-up plan for the unresolved issue."
        )

    if not agent_messages:
        recommendations.append(
            "Record the agent's actual reply to make reply evaluation and coaching feedback available."
        )

    if recommendations:
        for recommendation in recommendations:
            st.write(f"- {recommendation}")
    else:
        st.info("No additional coaching recommendations were generated.")

    st.divider()

    # --------------------------------------------------
    # Full Conversation Transcript
    # --------------------------------------------------

    with st.expander("Full Conversation Transcript", expanded=True):
        if messages:
            for message in messages:
                role = str(
                    message.get("role", "unknown")
                ).title()

                st.markdown(f"**{role}:**")
                st.write(message.get("text", ""))
        else:
            st.info("No conversation messages were saved.")

    st.write("")

    if st.button("Back to Live Coaching Console"):
        st.session_state["active_view"] = None
        st.rerun()
