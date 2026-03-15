"""Helpers that perform concrete banking and logging actions."""

from datetime import datetime

from sqlalchemy.orm import Session

from models import ChatbotLog, Transaction, SupportTicket, User
from services.intent_classifier import detect_ticket_type


def log_interaction(db: Session, user_id: int, user_input: str, answer: str) -> ChatbotLog:
    """Persist one conversational turn and expose the row for follow-up work."""
    log = ChatbotLog(
        user_id=user_id,
        time=datetime.utcnow(),
        user_input=user_input,
        chatbot_answer=answer,
    )
    db.add(log)
    db.flush()
    return log


def get_balance(user: User) -> dict:
    """Return the user's current balance in both text and structured form."""
    response = (
        f"Your current account balance is NRS {user.account_balance:,.2f}. "
        f"Account number: {user.account_number}."
    )
    return {"response": response, "data": {"balance": user.account_balance}}


def _normalize_name(value: str | None) -> str:
    """Normalize free-text names before comparing them against user records."""
    return " ".join((value or "").strip().lower().split())


def _display_name(user: User) -> str:
    """Prefer a readable full name, then fall back to the username."""
    full_name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
    return full_name or user.user_name or "the recipient"


def resolve_recipient_user(db: Session, recipient_name: str, sender_user: User | None = None) -> dict:
    """Match a transfer recipient against known users and explain failures clearly."""
    requested_name = recipient_name.strip()
    normalized_name = _normalize_name(requested_name)
    if not normalized_name:
        return {
            "status": "not_found",
            "response": "I couldn't identify the recipient. Please try again with a valid username.",
        }

    if sender_user:
        sender_aliases = {
            _normalize_name(sender_user.user_name),
            _normalize_name(sender_user.first_name),
            _normalize_name(sender_user.last_name),
            _normalize_name(_display_name(sender_user)),
        }
        sender_aliases.discard("")
        if normalized_name in sender_aliases:
            return {
                "status": "self_transfer",
                "response": "You can't send money to your own account in this flow. Please choose another user.",
            }

    query = db.query(User)
    if sender_user:
        query = query.filter(User.user_id != sender_user.user_id)

    matches: list[User] = []
    username_matches: list[User] = []
    for candidate in query.all():
        aliases = {
            _normalize_name(candidate.user_name),
            _normalize_name(candidate.first_name),
            _normalize_name(candidate.last_name),
            _normalize_name(_display_name(candidate)),
        }
        aliases.discard("")
        if normalized_name in aliases:
            matches.append(candidate)
            if _normalize_name(candidate.user_name) == normalized_name:
                username_matches.append(candidate)

    selected_user: User | None = None
    if len(username_matches) == 1:
        selected_user = username_matches[0]
    elif len(matches) == 1:
        selected_user = matches[0]
    elif len(matches) > 1:
        options = ", ".join(
            f"{candidate.user_name} (A/C: {candidate.account_number or 'unavailable'})"
            for candidate in matches[:3]
        )
        return {
            "status": "ambiguous",
            "response": (
                f"I found multiple users matching '{requested_name}': {options}. "
                "Please send using the exact username."
            ),
        }

    if not selected_user:
        return {
            "status": "not_found",
            "response": f"I couldn't find a user named '{requested_name}' in the database. Please check the name and try again.",
        }

    return {
        "status": "ok",
        "user": selected_user,
        "display_name": selected_user.user_name or _display_name(selected_user),
        "account_number": selected_user.account_number or "unavailable",
    }


def transfer_money(
    db: Session,
    user: User,
    amount: float,
    recipient: str,
    user_input: str,
    recipient_user: User | None = None,
) -> dict:
    """Move funds between two users and store matching transaction records."""
    if amount <= 0:
        response = "Transfer amount must be greater than zero."
        log_interaction(db, user.user_id, user_input, response)
        db.commit()
        return {"response": response, "data": None}

    recipient_result = (
        {"status": "ok", "user": recipient_user, "display_name": recipient_user.user_name, "account_number": recipient_user.account_number}
        if recipient_user
        else resolve_recipient_user(db, recipient, sender_user=user)
    )
    if recipient_result["status"] != "ok":
        response = recipient_result["response"]
        log_interaction(db, user.user_id, user_input, response)
        db.commit()
        return {"response": response, "data": None}

    recipient_user = recipient_result["user"]
    recipient_label = recipient_result["display_name"]
    recipient_account_number = recipient_result["account_number"]

    if user.account_balance < amount:
        response = f"Insufficient balance. Your current balance is NRS {user.account_balance:,.2f}."
        log_interaction(db, user.user_id, user_input, response)
        db.commit()
        return {"response": response, "data": None}

    current_time = datetime.utcnow()
    log = log_interaction(db, user.user_id, user_input, "")
    user.account_balance -= amount
    recipient_user.account_balance = (recipient_user.account_balance or 0) + amount

    sender_txn = Transaction(
        user_id=user.user_id,
        logs_id=log.logs_id,
        transaction_type="debit",
        transaction_to=recipient_label,
        transaction_time=current_time,
        transaction_amount=amount,
        transaction_description=f"Sent NRS {amount:,.2f} to {recipient_label} (A/C: {recipient_account_number})",
    )
    recipient_txn = Transaction(
        user_id=recipient_user.user_id,
        transaction_type="credit",
        transaction_to=user.user_name or _display_name(user),
        transaction_time=current_time,
        transaction_amount=amount,
        transaction_description=f"Received NRS {amount:,.2f} from {user.user_name or _display_name(user)}",
    )
    db.add(sender_txn)
    db.add(recipient_txn)
    db.flush()

    response = (
        f"Successfully sent NRS {amount:,.2f} to {recipient_label} (A/C: {recipient_account_number}). "
        f"Remaining balance: NRS {user.account_balance:,.2f}."
    )
    log.chatbot_answer = response
    db.commit()
    return {
        "response": response,
        "data": {
            "transaction_id": sender_txn.transaction_id,
            "amount": amount,
            "recipient": recipient_label,
            "recipient_account_number": recipient_account_number,
        },
    }


def transaction_history(db: Session, user: User, limit: int = 5) -> dict:
    """Return recent transactions in both chat-friendly and structured formats."""
    txns = (
        db.query(Transaction)
        .filter(Transaction.user_id == user.user_id)
        .order_by(Transaction.transaction_time.desc())
        .limit(limit)
        .all()
    )
    if not txns:
        response = "You have no transaction history yet."
        return {"response": response, "data": []}

    data = [
        {
            "transaction_id": t.transaction_id,
            "type": t.transaction_type,
            "amount": t.transaction_amount,
            "to": t.transaction_to,
            "time": t.transaction_time.isoformat() if t.transaction_time else None,
            "description": t.transaction_description,
        }
        for t in txns
    ]
    response_lines = [
        f"{t['type'].upper()} NRS {t['amount']:,.2f} "
        f"{'to' if t['type'] == 'debit' else 'from'} {t['to']} on {t['time']}"
        for t in data
    ]
    response = "Your recent transactions:\n" + "\n".join(response_lines)
    return {"response": response, "data": data}


def create_support_ticket(
    db: Session,
    user: User,
    ticket_description: str,
    user_input: str,
    response_override: str | None = None,
) -> dict:
    """Create a support ticket and tie it back to the chat log that requested it."""
    ticket_type = detect_ticket_type(ticket_description or user_input)
    log = log_interaction(db, user.user_id, user_input, "")
    ticket = SupportTicket(
        user_id=user.user_id,
        logs_id=log.logs_id,
        ticket_type=ticket_type,
        ticket_description=ticket_description or user_input,
        ticket_status="open",
    )
    db.add(ticket)
    db.flush()
    response = (
        response_override.format(ticket_id=ticket.ticket_id, ticket_type=ticket_type)
        if response_override
        else f"Support ticket #{ticket.ticket_id} created ({ticket_type})."
    )
    log.chatbot_answer = response
    db.commit()
    return {"response": response, "data": {"ticket_id": ticket.ticket_id, "ticket_type": ticket_type}}
