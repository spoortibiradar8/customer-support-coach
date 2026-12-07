
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from frontend.views.report import (
    format_duration,
    build_conversation_summary,
    calculate_resolution_quality,
    build_coaching_feedback,
    get_frustration_trend,
)


def test_format_duration():
    assert format_duration(125) == "2 min 5 sec"
    assert format_duration(45) == "45 sec"
    assert format_duration(None) == "Not available"


def test_build_conversation_summary():
    messages = [
        {"role": "customer", "text": "My order is delayed."},
        {"role": "agent", "text": "I will check the tracking."},
        {"role": "customer", "text": "Please update me."},
    ]
    analyses = [{"intent": "Delivery / order"}]

    result = build_conversation_summary(messages, analyses)

    assert result["customer_issue"] == "My order is delayed."
    assert result["customer_turns"] == 2
    assert result["agent_replies"] == 1
    assert "Delivery / order" in result["identified_intents"]


def test_calculate_resolution_quality_resolved():
    data = {
        "resolution_status": "resolved",
        "resolution_evidence": "Customer confirmed delivery.",
    }
    messages = [
        {"role": "agent", "text": "Your issue is resolved."}
    ]

    result = calculate_resolution_quality(data, messages)

    assert result["status"] == "Resolved"


def test_calculate_resolution_quality_unverified():
    data = {"resolution_status": "Unverified"}
    messages = [
        {"role": "agent", "text": "I will check this."}
    ]

    result = calculate_resolution_quality(data, messages)

    assert result["status"].startswith("Partially addressed")


def test_build_coaching_feedback():
    tone = [
        {
            "notes": [
                "Empathy (15/15)",
                "Clarity (10/15)",
            ]
        }
    ]

    result = build_coaching_feedback(tone)

    assert "Empathy (15/15)" in result["strengths"]
    assert "Clarity (10/15)" in result["improvements"]


def test_get_frustration_trend():
    assert "decreased" in get_frustration_trend([70, 50, 30])
    assert "increased" in get_frustration_trend([20, 40, 60])
    assert "stable" in get_frustration_trend([40, 42, 41])
