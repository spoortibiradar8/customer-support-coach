
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pytest

from backend.agents.summary_agent import PostInteractionSummaryAgent


@pytest.fixture
def agent():
    return PostInteractionSummaryAgent()


@pytest.fixture
def sample_session():
    return {
        "session_id": "sess-summary01",
        "status": "completed",
        "resolution_status": "Unverified",
        "resolution_evidence": "",
        "messages": [
            {"role": "customer", "text": "My order is delayed."},
            {"role": "agent", "text": "I will check the tracking."},
            {"role": "customer", "text": "Please update me."},
        ],
        "analyses": [
            {
                "intent": "Delivery / order",
                "emotion": "Frustrated",
                "sentiment": "Negative",
                "frustration": 60,
                "risk": 55,
                "risk_level": "Medium",
            },
            {
                "intent": "Delivery / order",
                "emotion": "Neutral",
                "sentiment": "Neutral",
                "frustration": 30,
                "risk": 25,
                "risk_level": "Low",
            },
        ],
        "tone": [
            {
                "notes": [
                    "Empathy (15/15)",
                    "Clarity (10/15)",
                ]
            }
        ],
    }


def test_summary_generation(agent, sample_session):
    result = agent.summarize(sample_session)

    assert result.status == "success"
    assert result.customer_issue == "My order is delayed."
    assert result.customer_turns == 2
    assert result.agent_replies == 1


def test_identified_intents(agent, sample_session):
    result = agent.summarize(sample_session)

    assert result.identified_intents == ["Delivery / order"]


def test_frustration_trend(agent, sample_session):
    result = agent.summarize(sample_session)

    assert "decreased" in result.frustration_trend


def test_coaching_feedback(agent, sample_session):
    result = agent.summarize(sample_session)

    assert "Empathy (15/15)" in result.coaching_strengths
    assert "Clarity (10/15)" in result.coaching_improvements


def test_recommendations(agent, sample_session):
    result = agent.summarize(sample_session)

    assert any(
        "Confirm the customer's outcome" in item
        for item in result.recommendations
    )


def test_empty_session(agent):
    result = agent.summarize({
        "session_id": "sess-empty01",
        "messages": [],
        "analyses": [],
        "tone": [],
    })

    assert result.status == "no_data"


def test_agent_result_structure(agent, sample_session):
    result = agent.run(sample_session)

    assert result.session_id == "sess-summary01"
    assert result.agent_type == "PostInteractionSummaryAgent"
    assert result.result["status"] == "success"
