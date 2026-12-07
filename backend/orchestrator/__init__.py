"""Orchestrator package with lazy exports to avoid circular imports."""

from importlib import import_module

_ORCHESTRATOR_EXPORTS = {
    "run_workflow",
    "run_multi_agent_workflow",
    "run_post_interaction_summary",
}

_SCHEMA_EXPORTS = {
    "ConversationHistoryItem",
    "KnowledgeExecutionStatus",
    "KnowledgeRecommendationRequest",
    "KnowledgeRecommendationResponse",
    "RetrievedPassage",
}

__all__ = sorted(_ORCHESTRATOR_EXPORTS | _SCHEMA_EXPORTS)


def __getattr__(name):
    if name in _ORCHESTRATOR_EXPORTS:
        module = import_module("backend.orchestrator.orchestrator")
        return getattr(module, name)

    if name in _SCHEMA_EXPORTS:
        module = import_module("backend.orchestrator.schemas")
        return getattr(module, name)

    raise AttributeError(
        f"module {__name__!r} has no attribute {name!r}"
    )