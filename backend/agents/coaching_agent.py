
"""Coaching & Response Suggestion Agent (Member 4)."""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.core.data_models import AgentResult, Session
from backend.services import rag_stub

logger = logging.getLogger(__name__)

DOMAINS: dict[str, list[str]] = {
    "account access": [
        "password", "account", "login", "locked",
        "signin", "sign-in", "email", "2fa",
        "two-step", "reset", "code", "credentials",
        "forgot password", "reset link",
    ],
    "refund / billing": [
        "refund", "refunds", "charge", "charged", "billing",
        "invoice", "payment", "card", "fee", "cost",
        "money", "deducted", "double",
    ],
    "cancellation": [
        "cancel", "cancellation", "unsubscribe",
        "close account", "stop subscription",
    ],
    "shipping / delivery": [
        "shipping", "ship", "delivery", "delivered",
        "parcel", "tracking", "courier", "dispatch",
        "late", "arrive", "transit", "carrier",
        "delayed", "lost package", "shipped",
    ],
    "returns / damaged": [
        "return", "returns", "exchange", "damaged",
        "broken", "faulty", "replacement", "warranty",
        "box", "package", "label",
    ],
}

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "i", "my", "me", "you",
    "your", "we", "our", "to", "for", "in", "on", "at", "by", "from",
    "and", "or", "so", "it", "this", "that", "do", "does", "did", "can",
    "could", "would", "should", "have", "has", "had", "please", "thanks",
    "thank", "order",
}


def _eval_empathy(lower_text: str) -> tuple[int, str]:
    empathy_keywords = [
        "sorry", "apologize", "apologies", "understand",
        "frustrat", "inconvenience", "thank", "thanks",
        "appreciate", "glad", "happy to help", "my pleasure",
    ]

    if any(keyword in lower_text for keyword in empathy_keywords):
        return 15, "Empathy (15/15): Acknowledged customer feelings and expressed courtesy."

    return 0, "Empathy (0/15): Missing validation or apology. Consider saying 'I understand your frustration' or 'I apologize for the trouble'."


def _eval_tone(text: str, lower_text: str) -> tuple[int, str]:
    defensive_phrases = [
        "not our fault", "not our problem", "you should have",
        "you failed to", "as i already said", "policy says no",
        "read the terms", "you must wait", "calm down",
    ]

    found_defensive = [
        phrase for phrase in defensive_phrases
        if phrase in lower_text
    ]

    words = text.split()
    is_shouting = (
        (len(words) >= 3 and text.isupper())
        or text.count("!") > 2
    )

    if found_defensive:
        return 0, f"Tone (0/10): Defensive language detected ('{found_defensive[0]}'). Aim for a supportive tone."

    if is_shouting:
        return 3, "Tone (3/10): Avoid ALL CAPS and excessive exclamation marks ('!')."

    return 10, "Tone (10/10): Calm, warm, and respectful phrasing."


def _eval_clarity(word_count: int) -> tuple[int, str]:
    if 12 <= word_count <= 70:
        return 15, f" Clarity (15/15): Well-paced, clear length ({word_count} words)."

    if 8 <= word_count < 12:
        return 10, f" Clarity (10/15): Slightly brief ({word_count} words). Ensure the explanation is fully detailed."

    if 71 <= word_count <= 95:
        return 10, f" Clarity (10/15): Slightly long ({word_count} words). Aim to keep turns concise."

    if word_count < 8:
        return 4, f" Clarity (4/15): Too brief ({word_count} words) for a helpful support explanation."

    return 5, f"Clarity (5/15): Overly long ({word_count} words). Break long explanations into shorter turns."


def _eval_relevance(
    lower_reply: str,
    customer_message: str | None,
    history: list[dict[str, Any]] | None = None,
) -> tuple[int, str] | None:
    customer_texts: list[str] = []

    if customer_message and customer_message.strip():
        customer_texts.append(customer_message.strip().lower())

    if history:
        for item in history:
            speaker = ""
            content = ""

            if isinstance(item, dict):
                speaker = (
                    item.get("role") or item.get("speaker") or ""
                ).lower()
                content = item.get("text") or item.get("content") or ""

            elif hasattr(item, "speaker"):
                sp = getattr(item, "speaker", "")
                speaker = getattr(sp, "value", str(sp)).lower()
                content = getattr(item, "content", "") or getattr(item, "text", "")

            if speaker in ("customer", "user") and content.strip():
                customer_texts.append(content.strip().lower())

    if not customer_texts:
        return None

    cust_full_text = " ".join(customer_texts)

    account_cues = [
        "password", "forgot password", "reset link",
        "login", "log in", "sign in", "signin",
        "account access", "unable to access",
        "registered email", "reset email",
    ]

    shipping_cues = [
        "shipping", "shipped", "delivery", "delivered",
        "parcel", "tracking", "courier", "dispatch",
        "transit", "carrier", "lost package",
    ]

    has_account_issue = any(
        cue in cust_full_text for cue in account_cues
    )

    has_shipping_issue = any(
        cue in cust_full_text for cue in shipping_cues
    )

    if has_account_issue:
        matched = any(
            keyword in lower_reply
            for keyword in DOMAINS["account access"]
        )

        if matched:
            return (
                15,
                "Relevance (15/15): Directly addresses customer's account access issue.",
            )

        return (
            0,
            "Relevance (0/15): Customer asked about account access, but your reply does not address it.",
        )

    if has_shipping_issue:
        matched = any(
            keyword in lower_reply
            for keyword in DOMAINS["shipping / delivery"]
        )

        if matched:
            return (
                15,
                "Relevance (15/15): Directly addresses customer's shipping / delivery issue.",
            )

        return (
            0,
            "Relevance (0/15): Customer asked about shipping / delivery, but your reply does not address it.",
        )

    cust_domains = [
        domain for domain, keywords in DOMAINS.items()
        if any(keyword in cust_full_text for keyword in keywords)
    ]

    if cust_domains:
        for domain in cust_domains:
            if any(
                keyword in lower_reply
                for keyword in DOMAINS[domain]
            ):
                return (
                    15,
                    f"Relevance (15/15): Directly addresses customer's {domain} issue.",
                )

        return (
            0,
            f"Relevance (0/15): Customer asked about {cust_domains[0]}, but your reply does not address it.",
        )

    cust_tokens = (
        set(re.findall(r"\b[a-z]{3,}\b", cust_full_text))
        - STOP_WORDS
    )

    reply_tokens = (
        set(re.findall(r"\b[a-z]{3,}\b", lower_reply))
        - STOP_WORDS
    )

    overlap = cust_tokens & reply_tokens

    if len(overlap) >= 2:
        return 15, "Relevance (15/15): Directly on-topic with the customer's specific inquiry."

    if len(overlap) == 1:
        return 8, "Relevance (8/15): Partially on-topic; make sure to address the core problem directly."

    return 0, "Relevance (0/15): Reply does not seem to address what the customer asked."


def _eval_accuracy(
    lower_reply: str,
    policies: list[dict[str, Any]] | None,
    customer_message: str | None = None,
) -> tuple[int, str] | None:
    if not policies:
        return None

    policy_corpus = " ".join(
        (p.get("text") or "") for p in policies
    ).lower()

    if not policy_corpus.strip():
        return None

    customer_corpus = (customer_message or "").lower()

    timeframe_matches = re.findall(
        r"\b(\d+\s*(?:business\s*)?(?:days?|hours?|weeks?|mins?|minutes?))\b",
        lower_reply,
    )

    customer_provided_timeframes = [
        timeframe
        for timeframe in timeframe_matches
        if timeframe in customer_corpus
    ]

    unsupported_tf = [
        timeframe
        for timeframe in timeframe_matches
        if timeframe not in policy_corpus
        and timeframe not in customer_corpus
    ]

    if unsupported_tf:
        return 0, (
            f"⚠️ Accuracy (0/15): Stated timeframe "
            f"('{unsupported_tf[0]}') is not found in retrieved policy guidelines."
        )

    verified_timeframes = [
        timeframe
        for timeframe in timeframe_matches
        if timeframe in policy_corpus
    ]

    if verified_timeframes:
        return 15, (
            f"✅ Accuracy (15/15): Stated timeframe "
            f"('{verified_timeframes[0]}') is verified by official policy."
        )

    guarantee_terms = [
        "guarantee", "guaranteed", "promise",
        "free replacement immediately",
    ]

    found_guarantees = [
        term for term in guarantee_terms
        if term in lower_reply
    ]

    if found_guarantees:
        unsupported_g = [
            term for term in found_guarantees
            if term not in policy_corpus
        ]

        if unsupported_g:
            return 0, (
                f"Accuracy (0/15): Unverified commitment "
                f"('{unsupported_g[0]}') is not supported by policy guidelines."
            )

        return 15, (
            f"Accuracy (15/15): Specific commitment "
            f"('{found_guarantees[0]}') is verified by official policy."
        )

    if customer_provided_timeframes:
        return 10, (
            "Accuracy (10/15): Repeated a timeframe provided by the customer; "
            "it is not independently verified by the retrieved policy."
        )

    specific_policy_rules = [
        "original receipt", "original packaging", "prepaid label",
        "return label", "store credit", "bank transfer",
        "proof of purchase", "restocking fee", "rma",
        "serial number", "carrier tracking", "standard delivery",
        "express delivery",
    ]

    verified_rules = [
        rule for rule in specific_policy_rules
        if rule in lower_reply and rule in policy_corpus
    ]

    if verified_rules:
        return 15, (
            f"Accuracy (15/15): Specific policy rule "
            f"('{verified_rules[0]}') verified against retrieved documentation."
        )

    return 10, (
        "Accuracy (10/15): General response with no detected unsupported claims; "
        "contains insufficient detail for full verification."
    )

def _eval_actionability(
    lower_text: str,
    text: str,
) -> tuple[int, str]:
    ownership_phrases = [
        "i will", "let me", "i have", "we will",
        "i am escalating", "i'm checking",
        "i am looking", "let's", "i can check",
    ]

    action_steps = [
        "check", "track", "refund", "update", "verify",
        "status", "cancel", "submit", "please provide",
        "could you", "can you", "confirm", "share",
    ]

    has_ownership = any(
        phrase in lower_text for phrase in ownership_phrases
    )

    has_action = (
        any(term in lower_text for term in action_steps)
        or "?" in text
    )

    if has_ownership and has_action:
        return 15, "Actionability (15/15): Took personal ownership and gave a clear next step or question."

    if has_ownership or has_action:
        return 10, " Actionability (10/15): Has ownership or action step, but combine both for best results."

    return 0, "Actionability (0/15): Passive response. State clearly what you will do next or ask a guiding question."


def _eval_personalization(
    lower_reply: str,
    customer_message: str | None,
    history: list[dict[str, Any]] | None,
    product_name: str | None,
) -> tuple[int, str] | None:
    customer_texts: list[str] = []

    if customer_message and customer_message.strip():
        customer_texts.append(customer_message.strip())

    if history:
        for item in history:
            speaker = ""
            content = ""

            if isinstance(item, dict):
                speaker = (
                    item.get("role") or item.get("speaker") or ""
                ).lower()
                content = item.get("text") or item.get("content") or ""

            elif hasattr(item, "speaker"):
                sp = getattr(item, "speaker", "")
                speaker = getattr(sp, "value", str(sp)).lower()
                content = getattr(item, "content", "") or getattr(item, "text", "")

            if speaker in ("customer", "user") and content.strip():
                customer_texts.append(content.strip())

    if not customer_texts:
        return None

    combined_cust_text = " ".join(customer_texts)

    cust_order_ids = re.findall(
        r"#\d+|\b\d{4,}\b",
        combined_cust_text,
    )

    cust_product = (product_name or "").lower().strip()

    used_order_id = any(
        oid.lower() in lower_reply for oid in cust_order_ids
    )

    used_product = bool(
        cust_product
        and cust_product != "our store"
        and cust_product in lower_reply
    )

    if cust_order_ids and used_order_id:
        return 10, f"✅ Personalization (10/10): Referenced customer's specific order identifier ({cust_order_ids[0]})."

    if used_product:
        return 10, f"✅ Personalization (10/10): Specifically referenced the product ({product_name})."

    if cust_order_ids and not used_order_id:
        return 3, f"⚠️ Personalization (3/10): Customer mentioned order {cust_order_ids[0]} in the conversation. Acknowledge their specific order number."

    has_detail_ask = any(
        phrase in lower_reply
        for phrase in [
            "order number", "order id", "order details",
            "tracking number", "account details",
            "receipt", "email address", "your order",
        ]
    )

    if has_detail_ask:
        return 10, "✅ Personalization (10/10): Appropriately asked for customer details to personalize the interaction."

    return 5, "⚠️ Personalization (5/10): Response is somewhat generic. Reference the customer's specific issue or ask for their details."


def _eval_professionalism(
    text: str,
    lower_text: str,
) -> tuple[int, str]:
    slang_words = [
        "idk", "gonna", "wanna", "dunno",
        "nope", "yeah", "kinda", "ya", "u",
    ]

    found_slang = [
        word for word in slang_words
        if re.search(rf"\b{word}\b", lower_text)
    ]

    repeated_punct = bool(
        re.search(r"\?{2,}|\!{2,}", text)
    )

    if found_slang:
        return 0, f"⚠️ Professionalism (0/5): Avoid informal slang ('{found_slang[0]}') in customer support."

    if repeated_punct:
        return 2, "⚠️ Professionalism (2/5): Avoid repeated punctuation ('??', '!!')."

    return 5, "✅ Professionalism (5/5): Professional phrasing, calm formatting, and zero slang."


class CoachingResponseAgent:
    AGENT_TYPE = "coaching-response-agent"

    def __init__(self, min_policy_score: float = 0.20) -> None:
        self.min_policy_score = min_policy_score

    def evaluate_reply(
        self,
        reply_text: str,
        customer_message: str | None = None,
        history: list[dict[str, Any]] | None = None,
        policies: list[dict[str, Any]] | None = None,
        product_name: str | None = None,
    ) -> dict[str, Any]:
        text = (reply_text or "").strip()

        if not text:
            return {
                "score": 0,
                "notes": ["⚠️ The reply is empty. Please provide a helpful response."],
            }

        words = text.split()
        word_count = len(words)
        lower_text = text.lower()

        total_earned = 0
        total_possible = 0
        notes: list[str] = []

        earned, note = _eval_empathy(lower_text)
        total_earned += earned
        total_possible += 15
        notes.append(note)

        earned, note = _eval_tone(text, lower_text)
        total_earned += earned
        total_possible += 10
        notes.append(note)

        earned, note = _eval_clarity(word_count)
        total_earned += earned
        total_possible += 15
        notes.append(note)

        relevance = _eval_relevance(
            lower_text,
            customer_message,
            history,
        )

        if relevance is not None:
            earned, note = relevance
            total_earned += earned
            total_possible += 15
            notes.append(note)
        else:
            notes.append("ℹ️ Relevance: Skipped (no customer message provided to compare).")

        accuracy = _eval_accuracy(
            lower_text,
            policies,
            customer_message=customer_message,
        )

        if accuracy is not None:
            earned, note = accuracy
            total_earned += earned
            total_possible += 15
            notes.append(note)
        else:
            notes.append("ℹ️ Accuracy: Skipped (no retrieved policy documents provided for verification).")

        earned, note = _eval_actionability(lower_text, text)
        total_earned += earned
        total_possible += 15
        notes.append(note)

        personalization = _eval_personalization(
            lower_text,
            customer_message,
            history,
            product_name,
        )

        if personalization is not None:
            earned, note = personalization
            total_earned += earned
            total_possible += 10
            notes.append(note)
        else:
            notes.append("ℹ️ Personalization: Skipped (no customer message or context provided to compare).")

        earned, note = _eval_professionalism(text, lower_text)
        total_earned += earned
        total_possible += 5
        notes.append(note)

        if total_possible > 0:
            final_score = int(
                round((total_earned / total_possible) * 100)
            )
            final_score = max(0, min(100, final_score))
        else:
            final_score = 0

        return {
            "score": final_score,
            "notes": notes,
        }


    def suggest_response(
        self,
        customer_text: str,
        session: Any = None,
        policies: list[dict[str, Any]] | None = None,
        sentiment: dict[str, Any] | None = None,
    ) -> str:
        query = (customer_text or "").strip()

        if not query:
            return "Hello! How may I assist you with your inquiry today?"

        product_name = "our store"

        if session:
            if isinstance(session, dict):
                product_name = session.get("product") or "our store"
            else:
                product_name = getattr(session, "product", None) or "our store"

        # Reuse retrieved knowledge when supplied; otherwise use RAG fallback.
        if policies is None:
            try:
                policies = rag_stub.retrieve(query=query, k=2)
            except Exception as exc:
                logger.warning(
                    "RAG retrieval failed during response suggestion: %s",
                    exc,
                )
                policies = []

        valid_policies = [
            item for item in policies
            if isinstance(item, dict)
            and item.get("text")
            and item.get("score") is not None
            and item.get("score") >= self.min_policy_score
        ]

        # Choose an empathetic opening based on the sentiment analysis.
        emotion = (sentiment or {}).get("emotion", [])
        if isinstance(emotion, list):
            emotion = " ".join(str(item) for item in emotion)

        emotion = str(emotion).lower()
        detected_sentiment = str(
            (sentiment or {}).get("sentiment", "")
        ).lower()

        if any(word in emotion for word in ("anger", "angry", "frustration")):
            opener = (
                "I sincerely apologize for the frustration "
                "you have experienced."
            )
        elif detected_sentiment == "negative":
            opener = (
                "I'm sorry you're experiencing this issue. "
                "I understand your concern."
            )
        else:
            opener = "Thank you for reaching out. I'd be happy to help."

        if not valid_policies:
            return (
                f"{opener} I'll be glad to assist you with "
                f"your {product_name} inquiry. "
                "Could you please share your order details "
                "so I can look into this?"
            )

        # Select relevant policy sentences rather than displaying raw PDF chunks.
        query_words = set(re.findall(r"\b[a-z]{3,}\b", query.lower()))
        relevant_sentences: list[tuple[int, str]] = []

        for policy in valid_policies:
            policy_text = policy.get("text", "").strip()
            sentences = re.split(r"(?<=[.!?])\s+", policy_text)

            for sentence in sentences:
                sentence = sentence.strip()
                if len(sentence) < 20:
                    continue

                sentence_words = set(
                    re.findall(r"\b[a-z]{3,}\b", sentence.lower())
                )
                overlap = query_words & sentence_words

                if overlap:
                    relevant_sentences.append((len(overlap), sentence))

        relevant_sentences.sort(key=lambda item: item[0], reverse=True)

        policy_details: list[str] = []
        seen: set[str] = set()

        for _, sentence in relevant_sentences:
            normalized = sentence.lower()
            if normalized not in seen:
                policy_details.append(sentence)
                seen.add(normalized)

            if len(policy_details) == 2:
                break

        if not policy_details:
            return (
                f"{opener} I'll be happy to help with your "
                f"{product_name} inquiry. Could you please "
                "share your order details so I can check this?"
            )

        policy_information = " ".join(policy_details)
        return (
            f"{opener} Regarding your {product_name} inquiry, "
            f"our available policy states: {policy_information} "
            "Could you please share your order or tracking details "
            "so I can help check the next steps?"
        )

    def run(
        self,
        session: Any,
        message: str,
        role: str | None = None,
        policies: list[dict[str, Any]] | None = None,
        sentiment: dict[str, Any] | None = None,
    ) -> AgentResult:
        clean_message = (message or "").strip()
        session_id = getattr(session, "session_id", "sess-default") or "sess-default"

        normalized_role = str(role).lower().strip() if role else None

        if normalized_role in ("agent", "representative", "reply"):
            customer_msg = None
            history = None
            product = None

            if isinstance(session, dict):
                history = session.get("messages", [])
                product = session.get("product")
            elif session:
                history = getattr(session, "messages", None)
                product = getattr(session, "product", None)

            if history:
                for item in reversed(history):
                    speaker = ""
                    content = ""

                    if isinstance(item, dict):
                        speaker = (
                            item.get("role") or item.get("speaker") or ""
                        ).lower()
                        text = item.get("text") or item.get("content") or ""

                    elif hasattr(item, "speaker"):
                        sp = getattr(item, "speaker", "")
                        speaker = getattr(sp, "value", str(sp)).lower()
                        text = getattr(item, "content", "") or getattr(item, "text", "")

                    if speaker in ("customer", "user") and text.strip():
                        customer_msg = text.strip()
                        break

            policies = None

            if customer_msg:
                try:
                    policies = rag_stub.retrieve(
                        query=customer_msg,
                        k=2,
                    )
                except Exception:
                    policies = None

            evaluation = self.evaluate_reply(
                clean_message,
                customer_message=customer_msg,
                history=history,
                policies=policies,
                product_name=product,
            )

            payload = {
                "action": "evaluate_reply",
                "score": evaluation["score"],
                "notes": evaluation["notes"],
                "evaluation": evaluation,
            }

        else:
            suggestion = self.suggest_response(
                clean_message,
                session,
                policies=policies,
                sentiment=sentiment,
            )

            payload = {
                "action": "suggest_response",
                "suggestion": suggestion,
                "suggested_response": suggestion,
            }

        return AgentResult(
            session_id=session_id,
            agent_type=self.AGENT_TYPE,
            result=payload,
        )
