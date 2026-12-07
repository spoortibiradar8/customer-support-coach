
"""Post-Interaction Summary Agent implementation."""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.core.data_models import AgentResult, Session
from backend.orchestrator.summary_schemas import PostInteractionSummaryResponse

logger = logging.getLogger(__name__)


class PostInteractionSummaryAgent:
    AGENT_TYPE = "post-interaction-summary-agent"

    def __init__(self) -> None:
        pass

    @staticmethod
    def _get_messages(
        messages: list[dict[str, Any]],
        roles: set[str],
    ) -> list[dict[str, Any]]:
        return [
            message
            for message in messages
            if isinstance(message, dict)
            and str(message.get("role", "")).lower() in roles
            and message.get("text")
        ]

    @staticmethod
    def _get_frustration_trend(values: list[float]) -> str:
        if not values:
            return "Not available"

        if len(values) == 1:
            return "Only one frustration observation is available."

        difference = values[-1] - values[0]

        if difference >= 5:
            return "Customer frustration increased during the interaction."

        if difference <= -5:
            return "Customer frustration decreased during the interaction."

        return "Customer frustration remained relatively stable."

    @staticmethod
    def _get_coaching_feedback(
        tone: list[dict[str, Any]],
    ) -> tuple[list[str], list[str]]:
        strengths: list[str] = []
        improvements: list[str] = []

        for evaluation in tone:
            if not isinstance(evaluation, dict):
                continue

            notes = evaluation.get("notes", [])

            if not isinstance(notes, list):
                continue

            for note in notes:
                if not isinstance(note, str):
                    continue

                match = re.search(
                    r"(.+?)\s*\((\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)\)",
                    note.strip(),
                )

                if not match:
                    continue

                earned = float(match.group(2))
                maximum = float(match.group(3))

                if maximum <= 0:
                    continue

                if earned >= maximum:
                    strengths.append(note.strip())
                else:
                    improvements.append(note.strip())

        return list(dict.fromkeys(strengths)), list(dict.fromkeys(improvements))

    @staticmethod
    def _analysis_parts(
        item: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Normalize flat analysis records and combined workflow records."""

        sentiment = (
            item.get("intent_sentiment")
            or item.get("sentiment_analysis")
            or item.get("sentiment")
            or item
        )

        escalation = (
            item.get("escalation_monitor")
            or item.get("escalation")
            or {}
        )

        if not isinstance(sentiment, dict):
            sentiment = item

        if not isinstance(escalation, dict):
            escalation = {}

        return sentiment, escalation

    def summarize(
        self,
        session: dict[str, Any],
    ) -> PostInteractionSummaryResponse:
        """Generate a structured summary from completed session data."""

        session_id = session.get("session_id")
        messages = session.get("messages") or []
        analyses = session.get("analyses") or []
        tone = session.get("tone") or []

        customers = self._get_messages(messages, {"customer", "user"})
        agents = self._get_messages(messages, {"agent", "assistant"})

        if not customers and not agents:
            return PostInteractionSummaryResponse.create_no_data(
                session_id=session_id
            )

        concerns = [message["text"].strip() for message in customers]
        replies = [message["text"].strip() for message in agents]

        normalized: list[tuple[dict[str, Any], dict[str, Any]]] = []

        for item in analyses:
            if isinstance(item, dict):
                normalized.append(self._analysis_parts(item))

        # Some storage paths keep per-turn analysis on each customer message.
        if not normalized:
            for message in customers:
                message_analysis = message.get("analysis")

                if isinstance(message_analysis, dict):
                    normalized.append(self._analysis_parts(message_analysis))

        intents: list[str] = []
        sentiment_journey: list[dict[str, Any]] = []
        frustration_values: list[float] = []
        risk_values: list[float] = []

        for index, (sentiment, escalation) in enumerate(normalized, start=1):
            intent = sentiment.get("intent") or sentiment.get("detected_intent")

            if intent and intent not in intents:
                intents.append(intent)

            # Read frustration from whichever format the agent provides.
            frustration = sentiment.get("frustration_percent")

            if frustration is None:
                frustration = sentiment.get("frustration_score")

            if frustration is None:
                frustration = sentiment.get("frustration", 0)

            try:
                frustration = float(frustration)
            except (TypeError, ValueError):
                frustration = 0.0

            # Convert normalized scores (0–1) into percentages.
            if 0 <= frustration <= 1:
                frustration = round(frustration * 100, 2)
            else:
                frustration = round(frustration, 2)

            frustration = max(0.0, min(100.0, frustration))

            risk = (
                escalation.get("risk_score")
                if escalation.get("risk_score") is not None
                else escalation.get("risk")
            )

            if risk is None:
                risk = sentiment.get(
                    "risk_score",
                    sentiment.get("risk", 0),
                )

            try:
                risk = float(risk)
            except (TypeError, ValueError):
                risk = 0.0

            risk_level = (
                escalation.get("risk_level")
                or sentiment.get("risk_level")
                or "Not available"
            )

            emotion = (
                sentiment.get("mood")
                or sentiment.get("emotion")
                or "Not available"
            )

            sentiment_label = (
                sentiment.get("sentiment")
                or sentiment.get("sentiment_label")
                or "Not available"
            )

            frustration_values.append(frustration)
            risk_values.append(risk)

            sentiment_journey.append(
                {
                    "turn": index,
                    "emotion": emotion,
                    "sentiment": sentiment_label,
                    "frustration": frustration,
                    "risk": risk,
                    "risk_level": risk_level,
                }
            )

        strengths, improvements = self._get_coaching_feedback(tone)

        peak_frustration = max(frustration_values, default=0)
        peak_risk = max(risk_values, default=0)

        recommendations: list[str] = []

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

        resolution_status = str(
            session.get("resolution_status", "Unverified")
        ).strip()

        resolution_evidence = session.get("resolution_evidence")

        if resolution_status.lower() == "unverified":
            recommendations.append(
                "Confirm the customer's outcome before marking the issue as resolved."
            )
        elif resolution_status.lower() == "unresolved":
            recommendations.append(
                "Provide a clear next step and follow-up plan for the unresolved issue."
            )

        if not agents:
            recommendations.append(
                "Record the agent's actual reply to make reply evaluation and coaching feedback available."
            )

        return PostInteractionSummaryResponse.create_success(
            session_id=session_id,
            customer_issue=concerns[0] if concerns else "Not recorded",
            customer_concerns=concerns,
            agent_actions=replies,
            identified_intents=intents,
            customer_turns=len(customers),
            agent_replies=len(agents),
            sentiment_journey=sentiment_journey,
            frustration_trend=self._get_frustration_trend(frustration_values),
            resolution_status=resolution_status,
            resolution_evidence=resolution_evidence,
            coaching_strengths=strengths,
            coaching_improvements=improvements,
            recommendations=recommendations,
        )

    def run(
        self,
        session: Session | dict[str, Any] | None,
    ) -> AgentResult:
        """Execute the summary agent and return a shared AgentResult."""

        if isinstance(session, dict):
            session_data = session
            session_id = session.get("session_id")

        elif isinstance(session, Session):
            session_data = {
                "session_id": session.session_id,
                "status": session.status,
                "resolution_status": "Unverified",
            }
            session_id = session.session_id

        else:
            session_data = {}
            session_id = None

        try:
            response = self.summarize(session_data)

        except Exception as exc:
            logger.exception("Post-interaction summary agent failed")

            response = PostInteractionSummaryResponse.create_error(
                error_message=f"Summary generation failed: {exc}",
                session_id=session_id,
            )

        return response.to_agent_result(session_id=session_id)
