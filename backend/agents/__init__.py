"""Agent implementations package."""

from backend.agents.knowledge_agent import KnowledgeRecommendationAgent
from backend.agents.escalation_agent import EscalationRiskMonitorAgent

__all__ = [
    "KnowledgeRecommendationAgent",
    "EscalationRiskMonitorAgent",
]