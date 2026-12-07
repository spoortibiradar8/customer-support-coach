
"""Workflow orchestrator for customer support coaching sessions."""

from __future__ import annotations

import logging
from typing import Any

from backend.core.data_models import AgentResult, Session
from backend.orchestrator.schemas import WorkflowRequest, WorkflowResponse
from backend.services import pipeline_stub
from backend.agents.escalation_agent import EscalationRiskMonitorAgent
from backend.agents.knowledge_agent import KnowledgeRecommendationAgent
from backend.agents.coaching_agent import CoachingResponseAgent
from backend.agents.summary_agent import PostInteractionSummaryAgent

logger = logging.getLogger(__name__)


def _failed(session_id: str | None, error: str) -> WorkflowResponse:
    return WorkflowResponse(
        session_id=session_id,
        status="failed",
        result=None,
        error=error,
    )


def _session_dict(session: Any) -> dict[str, Any]:
    """Convert a Session object or dictionary into session data."""
    if isinstance(session, dict):
        return session.copy()

    if hasattr(session, "to_dict"):
        data = session.to_dict()
    elif hasattr(session, "model_dump"):
        data = session.model_dump()
    elif hasattr(session, "__dict__"):
        data = vars(session).copy()
    else:
        raise TypeError("Unsupported session data type.")

    data.setdefault("messages", [])
    data.setdefault("analyses", [])
    data.setdefault("tone", [])

    return data


def _session_model(session_data: dict[str, Any]) -> Session:
    """Build the shared Session model required by coaching and escalation."""

    session_model = Session(
        session_id=session_data.get("session_id", "sess-default"),
        mode=session_data.get("mode", "Simulator"),
        product=session_data.get("product", "Acme Online Store"),
        scenario=session_data.get("scenario"),
        persona=(
            session_data.get("persona")
            or session_data.get("customer_type")
        ),
        max_turns=session_data.get("max_turns"),
        replay_transcript=session_data.get("messages", []),
        kb_documents=session_data.get("kb_documents", []),
        status=session_data.get("status", "configured"),
    )

    # Preserve conversation history for all agents.
    history = session_data.get("messages", []) or []

    session_model.messages = history

    metadata = session_data.get("metadata", {}) or {}
    session_model.metadata = {
        **metadata,
        "conversation_history": history,
    }

    return session_model
    """Build the shared Session model required by coaching and escalation."""
    return Session(
        session_id=session_data.get("session_id", "sess-default"),
        mode=session_data.get("mode", "Simulator"),
        product=session_data.get("product", "Acme Online Store"),
        scenario=session_data.get("scenario"),
        persona=(
            session_data.get("persona")
            or session_data.get("customer_type")
        ),
        max_turns=session_data.get("max_turns"),
        replay_transcript=session_data.get("messages", []),
        kb_documents=session_data.get("kb_documents", []),
        status=session_data.get("status", "configured"),
    )


def run_workflow(
    request: Any = None,
    session_manager: Any = None,
    agent: Any = None,
    *,
    session_id: str | None = None,
    mode: str = "Simulator",
    **kwargs: Any,
) -> Any:
    """Run the existing single-agent workflow."""

    if session_manager is None and agent is None:
        sid = session_id

        if sid is None and request is not None:
            sid = getattr(request, "session_id", None) or str(request)

        if hasattr(request, "mode"):
            mode = getattr(request.mode, "value", str(request.mode))

        logger.info(
            "Milestone 1 stub workflow ready | session_id=%r | mode=%r",
            sid,
            mode,
        )

        return {
            "status": "ready",
            "session_id": sid or "sess-ready",
            "mode": mode,
        }

    if not isinstance(request, WorkflowRequest):
        try:
            req_sid = getattr(
                request,
                "session_id",
                session_id or "sess-default",
            )
            req_msg = getattr(
                request,
                "message",
                kwargs.get("message", "Ready"),
            )

            request = WorkflowRequest(
                session_id=req_sid,
                message=req_msg,
            )

        except Exception as exc:
            return _failed(session_id, f"Invalid request: {exc}")

    logger.info(
        "Workflow started | session_id=%r | message_length=%d",
        request.session_id,
        len(request.message),
    )

    req_id = request.session_id
    message = request.message.strip()

    try:
        session = session_manager.get_session(req_id)
    except Exception:
        logger.exception(
            "Session manager error | session_id=%r",
            req_id,
        )
        return _failed(
            req_id,
            "Could not retrieve the session. Please try again.",
        )

    if session is None:
        logger.warning(
            "Session not found | session_id=%r",
            req_id,
        )
        return _failed(
            req_id,
            f"Session '{req_id}' was not found.",
        )

    try:
        agent_result = agent.run(
            session=session,
            message=message,
        )
    except Exception:
        logger.exception(
            "Agent error | session_id=%r",
            req_id,
        )
        return _failed(
            req_id,
            "The agent encountered an error. Please try again.",
        )

    if not isinstance(agent_result, AgentResult):
        logger.error(
            "Agent returned %s instead of AgentResult | session_id=%r",
            type(agent_result).__name__,
            req_id,
        )
        return _failed(
            req_id,
            "The agent returned an unexpected response format.",
        )

    if not agent_result.result:
        logger.error(
            "AgentResult.result is empty | session_id=%r",
            req_id,
        )
        return _failed(
            req_id,
            "The agent returned an empty result.",
        )

    logger.info(
        "Workflow completed | session_id=%r | result_id=%r",
        req_id,
        agent_result.result_id,
    )

    return WorkflowResponse(
        session_id=req_id,
        status="completed",
        result=agent_result.result,
        error=None,
    )


def _as_dict(value: Any, component_name: str) -> dict[str, Any]:
    """Normalize supported agent responses into dictionaries."""

    if isinstance(value, AgentResult):
        value = value.result

    if hasattr(value, "model_dump"):
        value = value.model_dump()
    elif hasattr(value, "dict") and callable(value.dict):
        value = value.dict()

    if isinstance(value, dict) and value:
        return value

    if isinstance(value, str) and value.strip():
        return {"result": value.strip()}

    raise ValueError(
        f"{component_name} returned an invalid response."
    )


def _call_component(
    component: Any,
    methods: tuple[str, ...],
    **kwargs: Any,
) -> Any:
    """Call the first supported method on an agent."""

    if component is None:
        raise ValueError("Required agent was not provided.")

    for name in methods:
        method = getattr(component, name, None)

        if callable(method):
            return method(**kwargs)

    raise AttributeError(
        f"{type(component).__name__} has no supported method."
    )


class PipelineAnalysisAdapter:
    """Adapter for the existing intent and sentiment pipeline."""

    def analyze(self, session: Any, message: str) -> dict[str, Any]:
        session_data = _session_dict(session)
        history = session_data.get("messages", [])

        return pipeline_stub.analyze_turn(
            message,
            history,
            session_data,
        )


def run_multi_agent_workflow(
    request: WorkflowRequest,
    session_manager: Any,
    simulator_agent: Any = None,
    sentiment_agent: Any = None,
    knowledge_agent: Any = None,
    coaching_agent: Any = None,
    escalation_agent: Any = None,
) -> WorkflowResponse:
    """
    Coordinate the customer-turn agents.

    The post-interaction Summary Agent runs separately after session
    completion through run_post_interaction_summary().
    """

    try:
        if not isinstance(request, WorkflowRequest):
            request = WorkflowRequest.model_validate(request)

        session_id = request.session_id
        message = request.message.strip()

    except Exception as exc:
        logger.exception("Invalid multi-agent workflow request.")
        return _failed(
            None,
            f"Invalid request: {exc}",
        )

    # 1. Retrieve session.
    try:
        session = session_manager.get_session(session_id)

        if session is None:
            return _failed(
                session_id,
                f"Session '{session_id}' was not found.",
            )

        session_data = _session_dict(session)

    except Exception:
        logger.exception(
            "Session retrieval failed | session_id=%r",
            session_id,
        )
        return _failed(
            session_id,
            "Could not retrieve the session. Please try again.",
        )

    session_data.setdefault("session_id", session_id)
    session_data.setdefault("messages", [])
    session_data.setdefault("analyses", [])
    session_data.setdefault("tone", [])

    history = session_data.get("messages") or []
    session_model = _session_model(session_data)

    session_mode = str(
        getattr(session_model.mode, "value", session_model.mode)
    ).strip().lower()

    # 2. Customer Simulator.
    customer_message = message
    simulator_output = {"used": False}

    if session_mode == "simulator":
        try:
            turn = sum(
                1
                for item in history
                if isinstance(item, dict)
                and str(item.get("role", "")).lower() == "customer"
            )

            if simulator_agent is None:
                raw_simulator = pipeline_stub.simulate_customer(
                    session_data,
                    turn,
                )

            else:
                try:
                    raw_simulator = _call_component(
                        simulator_agent,
                        ("generate_message", "run", "simulate"),
                        session=session_model,
                        message=message,
                    )
                except ValueError:
                    # Also support a plain callable simulator.
                    if callable(simulator_agent):
                        raw_simulator = simulator_agent(
                            session_data,
                            turn,
                        )
                    else:
                        raise

            if isinstance(raw_simulator, str):
                customer_message = raw_simulator.strip()
                simulator_output = {
                    "message": customer_message,
                    "used": True,
                }
            else:
                simulator_output = _as_dict(
                    raw_simulator,
                    "Customer Simulator",
                )

                customer_message = (
                    simulator_output.get("message")
                    or simulator_output.get("customer_message")
                    or simulator_output.get("response")
                )

                if not isinstance(customer_message, str):
                    raise ValueError(
                        "Simulator did not return a customer message."
                    )

                customer_message = customer_message.strip()
                simulator_output["used"] = True

            if not customer_message:
                raise ValueError(
                    "Simulator returned an empty customer message."
                )

        except Exception:
            logger.exception(
                "Customer Simulator failed | session_id=%r",
                session_id,
            )
            return _failed(
                session_id,
                "The customer simulator failed. Please try again.",
            )

    # 3. Intent and Sentiment Analysis.
    try:
        if sentiment_agent is None:
            raw_sentiment = pipeline_stub.analyze_turn(
                customer_message,
                history,
                session_data,
            )
        else:
            raw_sentiment = _call_component(
                sentiment_agent,
                ("run", "analyze", "predict"),
                session=session_model,
                message=customer_message,
        )

        sentiment_output = _as_dict(
            raw_sentiment,
            "Intent and Sentiment Agent",
        )

    except Exception:
        logger.exception(
            "Intent and sentiment analysis failed | session_id=%r",
            session_id,
        )
        return _failed(
            session_id,
            "Intent and sentiment analysis failed. Please try again.",
        )

    detected_intent = sentiment_output.get("intent")

    # 4. Knowledge Recommendation.
    try:
        if knowledge_agent is None:
            knowledge_agent = KnowledgeRecommendationAgent()

        raw_knowledge = _call_component(
            knowledge_agent,
            ("run",),
            session=session_data,
            message=customer_message,
            intent=detected_intent,
        )

        knowledge_output = _as_dict(
            raw_knowledge,
            "Knowledge Recommendation Agent",
        )

    except Exception:
        logger.exception(
            "Knowledge recommendation failed | session_id=%r",
            session_id,
        )
        return _failed(
            session_id,
            "Knowledge recommendations failed. Please try again.",
        )

    # 5. Escalation Risk Monitor.
    try:
        if escalation_agent is None:
            escalation_agent = EscalationRiskMonitorAgent()

        customer_turn_count = sum(
            1
            for item in history
            if isinstance(item, dict)
            and str(item.get("role", "")).lower() in ("customer", "user")
        ) + 1

        frustration_score = sentiment_output.get(
            "frustration_percent",
            sentiment_output.get("frustration_score"),
        )

        raw_escalation = escalation_agent.run(
            session=session_model,
            message=customer_message,
            frustration_score=frustration_score,
            turn_count=customer_turn_count,
        )

        escalation_output = _as_dict(
            raw_escalation,
            "Escalation Risk Monitor",
        )

    except Exception:
        logger.exception(
            "Escalation Risk Monitor failed | session_id=%r",
            session_id,
        )
        return _failed(
            session_id,
            "Escalation risk analysis failed. Please try again.",
        )

    # 6. Coaching and Response.
    try:
        if coaching_agent is None:
            coaching_agent = CoachingResponseAgent()

        # Reuse knowledge retrieved by the Knowledge Recommendation Agent.
        retrieved_passages = knowledge_output.get("passages", [])

        raw_coaching = coaching_agent.run(
            session=session_model,
            message=customer_message,
            policies=retrieved_passages,
            sentiment=sentiment_output,
        )

        coaching_output = _as_dict(
            raw_coaching,
            "Coaching and Response Agent",
        )

    except Exception:
        logger.exception(
            "Coaching agent failed | session_id=%r",
            session_id,
        )
        return _failed(
            session_id,
            "Coaching suggestions failed. Please try again.",
        )

    combined_result = {
        "customer_message": customer_message,
        "simulator": simulator_output,
        "intent_sentiment": sentiment_output,
        "knowledge_recommendation": knowledge_output,
        "escalation_monitor": escalation_output,
        "coaching": coaching_output,
    }

    logger.info(
        "Multi-agent workflow completed | session_id=%r",
        session_id,
    )

    return WorkflowResponse(
        session_id=session_id,
        status="completed",
        result=combined_result,
        error=None,
    )


def run_post_interaction_summary(
    session: dict[str, Any],
    summary_agent: Any = None,
) -> dict[str, Any]:
    """
    Generate a post-interaction summary from completed session data.

    Pass the complete storage dictionary so that messages, analyses,
    and coaching evaluations are available to the Summary Agent.
    """

    if not isinstance(session, dict):
        raise TypeError("Session must be provided as a dictionary.")

    if summary_agent is None:
        summary_agent = PostInteractionSummaryAgent()

    if hasattr(summary_agent, "summarize"):
        response = summary_agent.summarize(session)
    else:
        response = _call_component(
            summary_agent,
            ("run",),
            session=session,
        )

    result = _as_dict(
        response,
        "Post-Interaction Summary Agent",
    )

    logger.info(
        "Post-interaction summary generated | session_id=%r",
        session.get("session_id"),
    )

    return result
