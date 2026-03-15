"""Main chat orchestration layer that routes intents to domain actions."""

import re

from sqlalchemy.orm import Session

from models import ChatbotLog, User
from services import banking_service
from services.intent_classifier import (
    FALLBACK_RESPONSE,
    classify,
    extract_send_money_entities,
    is_confirmation,
    detect_ticket_type,
)
from services.rag_service import rag_service

HELP_RESPONSES = {
    "help_account": "I can help with account services like account details, statements, or nominee updates. Ask a specific question or request a support ticket.",
    "help_loan": "I can help with loan information (eligibility, rates, repayment). Ask your loan question or request a support ticket.",
    "help_card": "I can help with card services like statements, limits, or activation. Ask a specific card question or request a support ticket.",
    "help_checkbook": "I can help with checkbook requests, stop payments, or check status. Ask a specific checkbook question or request a support ticket.",
    "help_bank_availability": "I can help with branch hours, holidays, and service availability. Ask your availability question.",
    "help_other": "I can help with general banking questions. Ask a specific question or request a support ticket.",
}
GREETING_RESPONSE = (
    "Hello! I'm your banking assistant. I can help with balance checks, transfers, transaction history, policies, and support tickets."
)
LOAN_POLICY_PATTERN = re.compile(
    r"\b("
    r"policy|policies|rate|rates|interest|eligibility|eligible|requirement|required|"
    r"document|documents|approval|approve|process|procedure|prepay|prepayment|"
    r"repay|repayment|tenure|term|terms"
    r")\b",
    re.IGNORECASE,
)
LOAN_APPLICATION_PATTERN = re.compile(
    r"\b(apply|application|applying|request|requesting)\b.*\bloan\b|\bloan\b.*\b(apply|application|applying|request|requesting)\b",
    re.IGNORECASE,
)


def _last_log(db: Session, user_id: int) -> ChatbotLog | None:
    """Read the latest chat turn so follow-up confirmations have context."""
    return (
        db.query(ChatbotLog)
        .filter(ChatbotLog.user_id == user_id)
        .order_by(ChatbotLog.time.desc())
        .first()
    )


def _should_route_help_loan_to_policy(text: str, intent: str) -> bool:
    """Treat loan detail questions as policy lookups instead of generic help."""
    return intent == "help_loan" and bool(LOAN_POLICY_PATTERN.search(text))


def _should_auto_create_loan_ticket(text: str, intent: str) -> bool:
    """Convert loan-application style questions directly into support tickets."""
    return (
        intent == "help_loan"
        and bool(LOAN_APPLICATION_PATTERN.search(text))
        and not _should_route_help_loan_to_policy(text, intent)
    )


def handle_message(db: Session, user_id: int, text: str) -> dict:
    """Process one incoming chat message and return the final API payload."""
    user = db.get(User, user_id)
    if not user:
        return {"response": "User not found.", "intent": "error", "confidence": 0.0, "data": None}

    if is_confirmation(text):
        # Confirmation messages reuse the previous bot prompt to decide what to do next.
        last_log = _last_log(db, user_id)
        if last_log and last_log.chatbot_answer and "create a support ticket" in last_log.chatbot_answer.lower():
            result = banking_service.create_support_ticket(
                db,
                user,
                ticket_description=last_log.user_input or "",
                user_input=text,
            )
            return {"response": result["response"], "intent": "support_ticket", "confidence": 1.0, "data": result["data"]}
        if last_log and last_log.chatbot_answer:
            lowered = last_log.chatbot_answer.lower()
            if "confirm" in lowered and ("transfer" in lowered or "send" in lowered):
                entities = extract_send_money_entities(last_log.user_input or "")
                if not entities:
                    response = "I couldn't confirm the transfer. Please resend the amount and recipient."
                    banking_service.log_interaction(db, user_id, text, response)
                    db.commit()
                    return {"response": response, "intent": "send_money", "confidence": 1.0, "data": None}
                recipient_result = banking_service.resolve_recipient_user(db, entities["recipient"], sender_user=user)
                if recipient_result["status"] != "ok":
                    response = recipient_result["response"]
                    banking_service.log_interaction(db, user_id, text, response)
                    db.commit()
                    return {"response": response, "intent": "send_money", "confidence": 1.0, "data": None}
                result = banking_service.transfer_money(
                    db,
                    user,
                    entities["amount"],
                    entities["recipient"],
                    last_log.user_input or text,
                    recipient_user=recipient_result["user"],
                )
                return {"response": result["response"], "intent": "send_money", "confidence": 1.0, "data": result["data"]}

    intent, confidence = classify(text)

    if intent == "greeting":
        banking_service.log_interaction(db, user_id, text, GREETING_RESPONSE)
        db.commit()
        return {"response": GREETING_RESPONSE, "intent": intent, "confidence": confidence, "data": None}

    if intent == "fallback":
        banking_service.log_interaction(db, user_id, text, FALLBACK_RESPONSE)
        db.commit()
        return {"response": FALLBACK_RESPONSE, "intent": intent, "confidence": confidence, "data": None}

    if intent in {"check_balance", "balance_check"}:
        result = banking_service.get_balance(user)
        banking_service.log_interaction(db, user_id, text, result["response"])
        db.commit()
        return {"response": result["response"], "intent": intent, "confidence": confidence, "data": result["data"]}

    if intent in {"send_money", "transaction_send"}:
        # Transfers use a two-step confirm flow so money is not sent accidentally.
        entities = extract_send_money_entities(text)
        if not entities:
            has_amount = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:rs|rupees?|inr|nrs)?\b", text, re.IGNORECASE))
            has_recipient = bool(re.search(r"\bto\s+[a-zA-Z]+(?:\s+[a-zA-Z]+)?\b", text, re.IGNORECASE))
            if re.search(r"\b(send|transfer|pay|wire|remit)\b", text, re.IGNORECASE) and not has_amount and not has_recipient:
                response = "Tell me the amount and recipient, for example: 'send 20 NRS to Ram'."
            elif has_amount and not has_recipient:
                response = "Tell me who you want to send the money to, for example: 'send 20 NRS to Ram'."
            elif has_recipient and not has_amount:
                response = "Tell me the amount to send, for example: 'send 20 NRS to Ram'."
            else:
                response = "I couldn't parse the transfer. Try: 'send 20 NRS to Ram'."
            banking_service.log_interaction(db, user_id, text, response)
            db.commit()
            return {"response": response, "intent": intent, "confidence": confidence, "data": None}
        recipient_result = banking_service.resolve_recipient_user(db, entities["recipient"], sender_user=user)
        if recipient_result["status"] != "ok":
            response = recipient_result["response"]
            banking_service.log_interaction(db, user_id, text, response)
            db.commit()
            return {"response": response, "intent": intent, "confidence": confidence, "data": None}
        response = (
            f"I found {recipient_result['display_name']} in the database. "
            f"Do you want me to send NRS {entities['amount']:,.2f} "
            f"to {recipient_result['display_name']} (A/C: {recipient_result['account_number']})? "
            "Reply 'yes' to confirm."
        )
        banking_service.log_interaction(db, user_id, text, response)
        db.commit()
        return {
            "response": response,
            "intent": "send_money_confirm",
            "confidence": confidence,
            "data": {
                "amount": entities["amount"],
                "recipient": recipient_result["display_name"],
                "recipient_account_number": recipient_result["account_number"],
            },
        }

    if intent in {"check_history", "transaction_history"}:
        result = banking_service.transaction_history(db, user, limit=5)
        banking_service.log_interaction(db, user_id, text, result["response"])
        db.commit()
        return {"response": result["response"], "intent": intent, "confidence": confidence, "data": result["data"]}

    if intent in {"support_ticket_prompt", "ticket_generation"}:
        ticket_type = detect_ticket_type(text)
        response = (
            f"I can create a support ticket for this ({ticket_type}). "
            "Do you want me to create a support ticket? Reply 'yes' to confirm."
        )
        banking_service.log_interaction(db, user_id, text, response)
        db.commit()
        return {"response": response, "intent": intent, "confidence": confidence, "data": {"ticket_type": ticket_type}}

    if _should_route_help_loan_to_policy(text, intent):
        answer, sources = rag_service.answer(db, text)
        banking_service.log_interaction(db, user_id, text, answer)
        db.commit()
        return {"response": answer, "intent": "view_policy", "confidence": confidence, "data": {"sources": sources}}

    if _should_auto_create_loan_ticket(text, intent):
        response_template = (
            "Support ticket #{ticket_id} created ({ticket_type}). "
            "You will be shortly notified about the approval of your loan application."
        )
        result = banking_service.create_support_ticket(
            db,
            user,
            ticket_description=text,
            user_input=text,
            response_override=response_template,
        )
        return {
            "response": result["response"],
            "intent": "support_ticket",
            "confidence": confidence,
            "data": result["data"],
        }

    if intent in HELP_RESPONSES:
        response = HELP_RESPONSES[intent]
        banking_service.log_interaction(db, user_id, text, response)
        db.commit()
        return {"response": response, "intent": intent, "confidence": confidence, "data": None}

    if intent in {"view_policy", "policy_questions", "policy_query"}:
        # Policy answers come from retrieved records rather than free-form generation.
        answer, sources = rag_service.answer(db, text)
        banking_service.log_interaction(db, user_id, text, answer)
        db.commit()
        return {"response": answer, "intent": intent, "confidence": confidence, "data": {"sources": sources}}

    response = FALLBACK_RESPONSE
    banking_service.log_interaction(db, user_id, text, response)
    db.commit()
    return {"response": response, "intent": "fallback", "confidence": confidence, "data": None}
