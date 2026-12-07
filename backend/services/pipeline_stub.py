from backend.agents.coaching_agent import CoachingResponseAgent
from backend.services import rag_stub

_coaching_agent = CoachingResponseAgent()


NEG = [
    "angry", "ridiculous", "unacceptable", "worst", "terrible", "furious",
    "useless", "still", "again", "waiting", "never", "not working",
    "broken", "cancel", "lawyer", "complaint", "charged", "twice",
    "problem", "issue", "!!", "frustrating", "frustrated"
]

POS = [
    "thanks", "thank you", "great", "perfect", "appreciate", "resolved",
    "works", "happy",
]

# Positive-looking phrases that are actually negative when negated.
NEGATED_POSITIVE_CUES = (
    "not helpful", "isn't helpful", "isnt helpful", "not working",
    "doesn't work", "does not work", "not resolved", "not fixed",
    "not satisfied", "never helpful",
)

INTENTS = {
    "Account access": [
        "password", "password reset", "reset link",
        "forgot password", "login", "log in",
        "sign in", "signin", "account access",
        "locked account", "unable to access",
        "registered email", "reset email",
        "can't access", "cannot access",
        "unable to log in", "unable to sign in",
        "account locked", "locked out",
    ],
    "Refund / billing": [
        "refund", "charge", "billing", "invoice",
        "payment", "money",
    ],
    "Cancellation": [
    "cancel", "cancellation", "subscription",
    "close my account", "unsubscribe",
    "stop future payments",
    "stop my payments",
    "end my subscription",
    "terminate subscription",
    ],
    "Return / replacement": [
        "damaged", "damage", "faulty", "defective", "replacement",
        "replace", "wrong item", "arrived broken", "broken product",
        "product arrived broken", "item arrived damaged",
    ],
    "Technical issue": [
        "error", "not working", "broken", "crash",
        "bug", "app",
    ],
    "Delivery / order": [
    "delivery", "delivered", "shipping",
    "package", "tracking", "courier",
    "shipment", "parcel", "order",
    "arrived", "not arrived",
    "hasn't arrived", "has not arrived",
    "delayed", "delay", "late",
    "waiting for my order",
    "where is my order",
    ],
}

LADDERS = {
    "Calm": [
        "Hi, I need help with {p}. {s}",
        "Okay, I tried that but it's still the same. Could you check again?",
        "Alright, thanks. How long will this take?",
        "I see. Is there anything else I can try on my side?",
        "Great, that works now. Thank you!",
    ],
    "Impatient": [
        "Hello, {p} is giving me trouble. {s} I need this fixed fast.",
        "That's not helpful, I've already tried that. Can we move quicker?",
        "I'm still waiting for a real answer. This is taking too long!",
        "Honestly this is unacceptable. I need a solution right now.",
        "Fine. If it works, I'll be done with this.",
    ],
    "Angry": [
        "This is ridiculous! {s} {p} has been terrible!!",
        "I've contacted you again and nothing is fixed. This is the worst service!",
        "I want a refund and I'm ready to cancel. Get me a manager!",
        "You keep repeating yourselves. I'm furious and will file a complaint.",
        "Okay... fine. Just fix it and I may reconsider.",
    ],
    "Confused": [
        "Hi, I'm not sure what's happening with {p}. {s}",
        "Sorry, I don't understand what you mean. Where do I find that?",
        "I'm confused, can you explain step by step?",
        "Okay, I tried it but I'm not sure it worked. Did it?",
        "Oh I see now, thank you so much for explaining.",
    ],
}


def derive_recommendation_type(chunk: dict) -> str:
    doc_name = (chunk.get("doc_name") or chunk.get("source") or "").lower()
    text = (chunk.get("text") or "").lower()

    if (
        "faq" in doc_name
        or "?" in text
        or "how do i" in text
        or "can i" in text
        or "what is" in text
    ):
        return "FAQ"

    troubleshoot_words = (
        "troubleshoot", "repair", "fix", "damaged", "faulty",
        "error", "steps", "replace", "issue"
    )

    if (
        any(k in doc_name for k in ("troubleshoot", "repair"))
        or any(k in text for k in troubleshoot_words)
    ):
        return "Troubleshooting"

    return "Article"


def simulate_customer(cfg, turn):
    progression = (cfg.get("emotional_progression") or "").lower()
    persona = cfg.get("customer_type") or cfg.get("persona", "Calm")

    # The API persona "Frustrated" corresponds to the simulator's
    # "Impatient" message ladder. Avoid silently treating it as Calm.
    if persona == "Frustrated":
        persona = "Impatient"

    if progression == "gets_angrier":
        if turn == 0:
            ladder_key = persona if persona in LADDERS else "Calm"
        elif turn == 1:
            ladder_key = "Impatient"
        else:
            ladder_key = "Angry"

    elif progression == "calms_down":
        if turn == 0:
            ladder_key = "Angry"
        elif turn == 1:
            ladder_key = "Impatient"
        else:
            ladder_key = "Calm"

    elif progression == "stays_calm":
        ladder_key = "Calm"

    else:
        ladder_key = persona if persona in LADDERS else "Calm"

    ladder = LADDERS.get(ladder_key, LADDERS["Calm"])
    message_index = min(turn, len(ladder) - 1)

    return ladder[message_index].format(
        p=cfg.get("product", "your product"),
        s=cfg.get("scenario", ""),
    )


def analyze_turn(text, history, cfg):
    """Analyze a customer turn using its wording and conversation context."""
    t = (text or "").lower()
    history = history or []

    def _role(message):
        return (message.get("role") or message.get("speaker") or "").lower()

    def _content(message):
        return message.get("text") or message.get("content") or ""

    customer_history = [
        item for item in history
        if isinstance(item, dict) and _role(item) == "customer"
    ]
    n_cust = len(customer_history)

    negated_positive = any(phrase in t for phrase in NEGATED_POSITIVE_CUES)
    neg = sum(word in t for word in NEG)
    if negated_positive:
        neg += 1
    pos = sum(word in t for word in POS)

    repeat_cues = (
        "again", "still unresolved", "not resolved", "nobody helped",
        "no one helped", "contacted support", "contacted you", "third time",
        "3 times", "three times", "multiple times", "repeatedly",
        "keep contacting", "already tried", "tried that already",
    )
    unresolved_cues = (
        "still unresolved", "not resolved", "nobody helped", "no one helped",
        "not fixed", "no response", "ignored", "nobody has resolved",
        "hasn't been resolved", "has not been resolved", "already tried",
        "tried that already", "not helpful",
    )
    issue_cues = (
        "unable to", "can't", "cannot", "not able to", "haven't received",
        "have not received", "not received", "doesn't work", "does not work",
        "not working", "failed", "not arrived", "still facing",
        "still having", "having trouble", "unable to log in",
        "unable to sign in", "can't access", "cannot access", "can't log in",
        "cannot log in", "can't sign in", "cannot sign in",
    )

    repeated_contact = any(cue in t for cue in repeat_cues)
    unresolved_issue = any(cue in t for cue in unresolved_cues)
    unresolved_problem = unresolved_issue or any(cue in t for cue in issue_cues)

    urgency = 6 if any(
        cue in t for cue in ("today", "asap", "immediately", "urgent", "move quicker", "faster")
    ) else 0
    billing_issue = 8 if any(
        cue in t for cue in ("charged", "refund", "billing", "invoice", "payment", "twice")
    ) else 0

    frustration = max(
        0,
        min(
            100,
            20 + neg * 10 - pos * 20
            + billing_issue + urgency
            + (10 if t.count("!") >= 2 else 0)
            + n_cust * 4
            + (10 if repeated_contact else 0)
            + (10 if unresolved_issue else 0),
        ),
    )
    if unresolved_problem and frustration <= 30:
        frustration = 35
    if negated_positive and frustration < 40:
        frustration = 40

    # Respect the configured simulator persona on the opening turn.
    persona = cfg.get("customer_type") or cfg.get("persona", "Calm")
    progression = (cfg.get("emotional_progression") or "").lower()
    if n_cust == 0 and persona == "Frustrated":
        frustration = max(frustration, 40)

    # Read the most recent stored customer frustration from message history.
    previous_frustration = None
    for previous in reversed(customer_history):
        previous_analysis = previous.get("analysis") or {}
        previous_score = previous_analysis.get("frustration_percent")
        if previous_score is None:
            previous_score = previous_analysis.get("frustration")
        if previous_score is not None:
            try:
                previous_frustration = int(previous_score)
            except (TypeError, ValueError):
                previous_frustration = None
            if previous_frustration is not None:
                break

    # For gets_angrier, each new customer turn must be at least 15 points
    # more frustrated than the previous turn, capped at 100.
    if progression == "gets_angrier" and previous_frustration is not None:
        frustration = max(frustration, min(100, previous_frustration + 15))

    # Explicit severe-anger language should cross the Angry threshold.
    strong_anger_cues = (
        "furious", "unacceptable", "ridiculous", "worst",
        "file a complaint", "get me a manager", "ready to cancel",
    )
    if any(cue in t for cue in strong_anger_cues):
        frustration = max(frustration, 75)

    emotion = (
        "Angry" if frustration >= 75
        else "Frustrated" if frustration >= 35
        else "Satisfied" if frustration <= 20 and pos > 0 and not unresolved_problem
        else "Neutral"
    )
    sentiment = {
        "Angry": "Negative",
        "Frustrated": "Negative",
        "Neutral": "Neutral",
        "Satisfied": "Positive",
    }[emotion]

    account_access_cues = (
        "password", "reset link", "forgot password", "login", "log in",
        "sign in", "signin", "account access", "registered email",
        "unable to access", "reset email", "can't access", "cannot access",
        "unable to log in", "unable to sign in", "can't log in",
        "cannot log in", "can't sign in", "cannot sign in", "locked out",
        "account locked",
    )
    return_replacement_cues = (
        "damaged", "damage", "faulty", "defective", "replacement", "replace",
        "wrong item", "arrived broken", "broken product", "product arrived broken",
        "item arrived damaged",
    )

    if any(cue in t for cue in account_access_cues):
        intent = "Account access"
    elif any(cue in t for cue in return_replacement_cues):
        intent = "Return / replacement"
    elif any(word in t for word in INTENTS["Cancellation"]):
        intent = "Cancellation"
    else:
        intent = next(
        (
            name for name, words in INTENTS.items()
            if name != "Cancellation" and any(word in t for word in words)
        ),
        None,
    )

    # Follow-up messages often omit the original topic. Retain the latest
    # known customer intent instead of resetting it to General inquiry.
    previous_intent = None
    for previous in reversed(customer_history):
        previous_analysis = previous.get("analysis") or {}
        previous_intent = previous_analysis.get("intent")
        if previous_intent:
            break
    if intent is None:
        intent = previous_intent or "General inquiry"

    risk = max(
        0,
        min(
            100,
            int(
                frustration * 0.8 + neg * 6
                + (10 if repeated_contact else 0)
                + (10 if unresolved_issue else 0)
            ),
        ),
    )

    reasons = []
    if neg:
        reasons.append(f"{neg} negative cue(s) in the message")
    if unresolved_problem:
        reasons.append("customer reports an unresolved problem")
    if repeated_contact:
        reasons.append("customer reports repeated contact or an unsuccessful previous step")
    if unresolved_issue:
        reasons.append("previous issue remains unresolved")
    if any(cue in t for cue in ("cancel", "refund", "manager")):
        reasons.append("explicit churn/escalation request")

    opener = {
        "Angry": "I completely understand how frustrating this is, and I'm sorry. ",
        "Frustrated": "I'm sorry for the trouble — let's sort this out together. ",
        "Neutral": "Thanks for the details. ",
        "Satisfied": "Glad to hear that! ",
    }[emotion]

    # Carry the original customer topic into retrieval for context-dependent
    # follow-ups such as "I've already tried that".
    previous_customer_text = next(
        (_content(item) for item in reversed(customer_history) if _content(item)),
        "",
    )
    retrieval_query = f"{intent} {text} {previous_customer_text}".strip()

    return {
        "intent": intent,
        "emotion": emotion,
        "sentiment": sentiment,
        "frustration": frustration,
        "risk": risk,
        "risk_reason": "; ".join(reasons) or "No strong escalation signals.",
        "strategy": (
            "Acknowledge, own the issue, offer a concrete next step and timeline; "
            "offer a supervisor if asked."
        ) if risk >= 70 else "Keep resolving; confirm understanding.",
        "suggestion": (
            f"{opener}Regarding your {intent.lower()}, here's what I'll do next: "
            "[use the knowledge panel steps]. Does that work for you?"
        ),
        "chunks": rag_stub.retrieve(retrieval_query, k=3),
    }


def evaluate_agent_reply(
    text,
    customer_message=None,
    history=None,
    policies=None,
    product_name=None,
):
    return _coaching_agent.evaluate_reply(
        reply_text=text,
        customer_message=customer_message,
        history=history,
        policies=policies,
        product_name=product_name,
    )


SAMPLE_TRANSCRIPT = """Customer: Hi, my refund for order #4521 still hasn't arrived after 10 days.
Agent: Hello! I'm sorry about the delay. Let me check the status for you.
Customer: This is the third time I'm contacting you. It's ridiculous!
Agent: I understand your frustration. I can see the refund was initiated on the 3rd and is pending at the bank.
Customer: I don't care about the bank. I want my money back or I'll cancel my account.
Agent: I'm escalating this now and will email you a confirmation within 24 hours.
Customer: Okay, thanks. Please make sure it actually happens this time.
"""
