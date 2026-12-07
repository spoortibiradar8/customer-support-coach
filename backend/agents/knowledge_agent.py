
"""Knowledge Recommendation Agent implementation.

Consumes the KnowledgeRecommendationRequest and KnowledgeRecommendationResponse
Pydantic contracts while reusing the single verified local ChromaDB RAG
retrieval pipeline in backend.services.rag_stub.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.core.data_models import AgentResult, Session
from backend.orchestrator.knowledge_schemas import (
    ConversationHistoryItem,
    KnowledgeExecutionStatus,
    KnowledgeRecommendationRequest,
    KnowledgeRecommendationResponse,
    RetrievedPassage,
)
from backend.services import rag_stub

logger = logging.getLogger(__name__)

DOMAINS: dict[str, set[str]] = {
    "refund": {
        "refund", "refunds", "return", "returns", "exchange", "damaged",
        "faulty", "replacement", "warranty", "money", "packaging",
        "box", "label", "prepaid",
    },
    "account": {
        "password", "login", "locked", "signin", "sign-in",
        "email", "2fa", "two-step", "verification", "profile", "reset",
        "code", "authenticator", "security", "credentials",
        "account", "lock", "locks", "lockout",
    },
    "shipping": {
        "shipping", "ship", "delivery", "delivered", "parcel",
        "tracking", "courier", "dispatch", "late", "arrive", "address",
        "transit", "post", "carrier",
    },
    "billing": {
        "billing", "charge", "charged", "invoice", "payment", "card",
        "fee", "cost", "receipt", "deducted", "double", "duplicate",
    },
    "technical": {
        "technical", "error", "crash", "crashing",
        "bug", "application", "app", "website",
        "not working", "failed", "failure",
        "loading", "issue", "troubleshooting",
    },
    "cancellation": {
        "cancel", "cancellation", "cancelled", "canceled", "canceling",
        "cancelling", "cancelable", "cancellable",
    },
}

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "i", "my", "me", "you",
    "your", "we", "our", "to", "for", "in", "on", "at", "by", "from",
    "and", "or", "so", "it", "this", "that", "do", "does", "did", "can",
    "could", "would", "should", "have", "has", "had", "hello", "hi",
    "hey", "please", "thanks", "thank",
}

PRONOUN_REF_WORDS = {
    "it", "its", "this", "that", "these", "those", "them", "there", "they",
}

MAX_QUERY_CHARS = 220
MAX_CLUE_CHARS = 55

RETRIEVAL_MULTIPLIER = 4
MIN_RETRIEVAL_COUNT = 8


def _get_text_domains(text: str) -> set[str]:
    """Detect knowledge domains from text keywords."""
    tokens = set(re.findall(r"\b\w+\b", text.lower()))

    return {
        domain
        for domain, keywords in DOMAINS.items()
        if tokens & keywords
    }


def _get_intent_domains(intent: str | None) -> set[str]:
    """Map classified intent to its primary knowledge domains."""
    if not intent:
        return set()

    normalized = intent.lower()

    if "refund_or_cancellation" in normalized or any(
        word in normalized for word in ("cancel", "cancellation")
    ):
        return {"cancellation", "refund"}

    if any(word in normalized for word in ("refund", "billing", "payment")):
        return {"refund", "billing"}

    if any(
        word in normalized
        for word in ("account", "password", "login", "access")
    ):
        return {"account"}

    if any(
        word in normalized
        for word in (
            "delivery",
            "shipping",
            "tracking",
            "order_or_service_status",
        )
    ):
        return {"shipping"}

    if any(word in normalized for word in ("technical", "tech")):
        return {"technical"}

    return set()


def _get_document_domains(doc_name: str) -> set[str]:
    """Identify document topic using filename."""
    name = doc_name.lower().replace("-", "_").replace(" ", "_")

    if any(token in name for token in ("cancel", "cancellation")):
        return {"cancellation"}

    if any(token in name for token in ("refund", "return")):
        return {"refund", "billing"}

    if any(token in name for token in ("account", "password", "login")):
        return {"account"}

    if any(token in name for token in ("shipping", "delivery", "tracking")):
        return {"shipping"}
    if any(token in name for token in ("technical", "support")):
        return {"technical"}
    return set()


def _extract_salient_clue(text: str) -> str:
    """Extract a short useful clue from a customer message."""
    cleaned = re.sub(
        r"^(hi|hello|hey|good morning|good afternoon|good evening|dear support)[,.\s!]*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    cleaned = re.sub(
        r"^(also|please note that|i want to say that|i just want to let you know that)[,.\s!]*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()

    cleaned = " ".join(cleaned.split())

    if len(cleaned) <= MAX_CLUE_CHARS:
        return cleaned

    truncated = cleaned[:MAX_CLUE_CHARS]
    last_space = truncated.rfind(" ")

    if last_space > 20:
        truncated = truncated[:last_space]

    return truncated.rstrip(",. ;:")


def _is_relevant_turn(
    turn_text: str,
    current_message: str,
    intent: str | None,
) -> bool:
    """Check whether an earlier customer turn is related to the current query."""
    clean_turn = turn_text.strip().lower()
    clean_curr = current_message.strip().lower()

    if not clean_turn or not clean_curr:
        return False

    curr_domains = _get_text_domains(clean_curr)

    if intent:
        curr_domains |= _get_intent_domains(intent)

    turn_domains = _get_text_domains(clean_turn)

    if curr_domains and turn_domains:
        if curr_domains & turn_domains:
            return True

        # Cancellation or refund may be the outcome of an earlier
        # unresolved delivery issue. Preserve that conversation context.
        if (
            curr_domains & {"cancellation", "refund"}
            and turn_domains & {"shipping"}
        ):
            return True

        return False

    curr_words = (
        set(re.findall(r"\b[a-z]{3,}\b", clean_curr)) - STOP_WORDS
    )
    turn_words = (
        set(re.findall(r"\b[a-z]{3,}\b", clean_turn)) - STOP_WORDS
    )

    if curr_words & turn_words:
        return True

    all_curr_tokens = set(re.findall(r"\b\w+\b", clean_curr))
    has_pronoun = bool(all_curr_tokens & PRONOUN_REF_WORDS)
    is_short = len(clean_curr.split()) <= 7

    if (has_pronoun or is_short) and not (
        curr_domains and turn_domains and not (curr_domains & turn_domains)
    ):
        return True

    return False


class KnowledgeRecommendationAgent:

    AGENT_TYPE = "knowledge-recommendation-agent"

    def __init__(
        self,
        default_limit: int = 3,
        min_score_threshold: float = 0.20,
    ) -> None:
        self.default_limit = default_limit
        self.min_score_threshold = min_score_threshold

    def build_query(
        self,
        request: KnowledgeRecommendationRequest,
        session: Session | None = None,
    ) -> str:
        """Build a retrieval query from current message and relevant history."""
        curr_msg = request.message.strip()

        product = request.product

        if not product and session:
            product = getattr(session, "product", None)

        if product:
            product = str(product).strip()

        history = request.history or []
        customer_turns: list[str] = []

        for item in history:
            speaker = getattr(item, "speaker", None)

            if speaker is None and isinstance(item, dict):
                speaker = item.get("speaker") or item.get("role")

            if str(speaker).lower() in ("customer", "user"):
                content = getattr(item, "content", None)

                if content is None and isinstance(item, dict):
                    content = item.get("content") or item.get("text")

                if content and str(content).strip():
                    customer_turns.append(str(content).strip())

        relevant_clue: str | None = None

        for turn_text in reversed(customer_turns):
            if _is_relevant_turn(turn_text, curr_msg, request.intent):
                clue = _extract_salient_clue(turn_text)

                if clue and clue.lower() not in curr_msg.lower():
                    relevant_clue = clue
                    break

        prefix_parts: list[str] = []

        if product and product.lower() not in curr_msg.lower():
            prefix_parts.append(product)

        if request.intent and request.intent.lower() not in curr_msg.lower():
            prefix_parts.append(request.intent)

        if prefix_parts:
            base_query = f"{' - '.join(prefix_parts)} - {curr_msg}"
        else:
            base_query = curr_msg

        if relevant_clue:
            synthesized = f"{base_query} (re: {relevant_clue})"
        else:
            synthesized = base_query

        if len(synthesized) > MAX_QUERY_CHARS:
            truncated = synthesized[:MAX_QUERY_CHARS]
            last_space = truncated.rfind(" ")

            if last_space > MAX_QUERY_CHARS // 2:
                synthesized = truncated[:last_space]
            else:
                synthesized = truncated

        return synthesized

    def recommend(
        self,
        request: KnowledgeRecommendationRequest,
        session: Session | None = None,
    ) -> KnowledgeRecommendationResponse:
        """Retrieve and filter knowledge passages based on primary intent."""
        query = self.build_query(request, session=session)
        limit = request.limit or self.default_limit

        # ---------------------------------------------------------
        # FIX: Prioritize classified intent over incidental message words.
        # Example: "refund to my bank account" must not activate account FAQ.
        # ---------------------------------------------------------
        target_domains = _get_intent_domains(request.intent)

        # Include the latest customer issue domain when it is
        # directly relevant to a cancellation/refund request.
        for item in reversed(request.history):
            if item.speaker not in {"customer", "user"}:
                continue

            previous_domains = _get_text_domains(item.content)

            if not previous_domains:
                continue

            if (
                target_domains & {"cancellation", "refund"}
                and previous_domains & {"shipping"}
            ):
                target_domains |= {"shipping"}

            break

        # Fall back to current message keywords when intent is unknown.
        if not target_domains:
            target_domains = _get_text_domains(request.message)

        # Retrieve extra candidates so filtering does not leave too few results.
        retrieval_count = max(
            limit * RETRIEVAL_MULTIPLIER,
            MIN_RETRIEVAL_COUNT,
        )

        try:
            hits = rag_stub.retrieve(query=query, k=retrieval_count)

        except Exception as exc:
            logger.exception(
                "Knowledge retrieval failed for query: %s",
                query,
            )

            return KnowledgeRecommendationResponse.create_error(
                error_message=f"Knowledge retrieval error: {exc}",
                query=query,
                session_id=request.session_id,
                agent_name=self.AGENT_TYPE,
            )

        if not hits:
            return KnowledgeRecommendationResponse.create_no_match(
                query=query,
                session_id=request.session_id,
                agent_name=self.AGENT_TYPE,
            )

        # First, remove low-scoring results.
        valid_hits: list[dict[str, Any]] = []

        for hit in hits:
            score = hit.get("score")

            if (
                score is not None
                and score < self.min_score_threshold
            ):
                continue

            valid_hits.append(hit)

        # Filter results using the document's filename/topic.
        matching_hits: list[dict[str, Any]] = []
        unknown_domain_hits: list[dict[str, Any]] = []

        for hit in valid_hits:
            doc_name = hit.get("doc_name") or hit.get(
                "source", "unknown.pdf"
            )

            doc_domains = _get_document_domains(doc_name)

            # Unknown document category: keep separately as fallback.
            if not doc_domains:
                unknown_domain_hits.append(hit)
                continue

            # Never recommend a known-topic document when the
            # customer's message has no identifiable knowledge topic.
            if not target_domains or not (target_domains & doc_domains):
                continue

            matching_hits.append(hit)

        # If topic-specific results exist, use only those.
        # Unknown document categories are fallback only.
        if matching_hits:
            selected_hits = matching_hits
        elif unknown_domain_hits:
            selected_hits = unknown_domain_hits
        else:
            # Avoid returning unrelated known-domain documents.
            selected_hits = []

        # Rank selected candidates by retrieval score.
        selected_hits.sort(
            key=lambda hit: (
                hit.get("score") is not None,
                hit.get("score") if hit.get("score") is not None else 0.0,
            ),
            reverse=True,
        )

        passages: list[RetrievedPassage] = []

        for idx, hit in enumerate(selected_hits[:limit], start=1):
            score = hit.get("score")

            doc_name = hit.get("doc_name") or hit.get(
                "source", "unknown.pdf"
            )

            passages.append(
                RetrievedPassage(
                    text=hit.get("text", ""),
                    source=doc_name,
                    doc_name=doc_name,
                    chunk_id=hit.get("chunk_id"),
                    page=hit.get("page", 1),
                    rank=idx,
                    score=score,
                )
            )

        if not passages:
            return KnowledgeRecommendationResponse.create_no_match(
                query=query,
                session_id=request.session_id,
                agent_name=self.AGENT_TYPE,
            )

        return KnowledgeRecommendationResponse.create_success(
            query=query,
            passages=passages,
            session_id=request.session_id,
            agent_name=self.AGENT_TYPE,
        )

    def run(
        self,
        session: Session | dict | None,
        message: str,
        intent: str | None = None,
    ) -> AgentResult:
        """Execute the knowledge agent and return an orchestrator AgentResult."""
        try:
            if isinstance(session, dict):
                product = session.get("product")
                session_id = session.get("session_id")
                history = session.get("messages", [])
            else:
                product = getattr(session, "product", None) if session else None
                session_id = getattr(session, "session_id", None) if session else None
                history = getattr(session, "messages", []) if session else []

            req = KnowledgeRecommendationRequest(
                message=message,
                intent=intent,
                session_id=session_id,
                product=product,
                history=history,
                limit=self.default_limit,
            )

            response = self.recommend(
                req,
                session=session if not isinstance(session, dict) else None,
            )

        except Exception as exc:
            logger.exception("Knowledge recommendation agent failed")

            session_id = (
                session.get("session_id")
                if isinstance(session, dict)
                else getattr(session, "session_id", None) if session else None
            )

            response = KnowledgeRecommendationResponse.create_error(
                error_message=f"Agent error: {exc}",
                query=message,
                session_id=session_id,
                agent_name=self.AGENT_TYPE,
            )

        session_id = (
            session.get("session_id")
            if isinstance(session, dict)
            else getattr(session, "session_id", None) if session else None
        )

        return response.to_agent_result(session_id=session_id)
