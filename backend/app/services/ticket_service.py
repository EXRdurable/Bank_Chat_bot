from datetime import datetime

from app.db import execute, fetch_all, fetch_one


_support_ticket_schema_ready = False


def normalize_optional_text(value: str | None) -> str | None:
    return (value or '').strip() or None


def ensure_support_ticket_schema() -> None:
    global _support_ticket_schema_ready
    if _support_ticket_schema_ready:
        return

    execute('ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS conversation_id VARCHAR(64)')
    execute(
        '''
        CREATE INDEX IF NOT EXISTS idx_support_tickets_user_conversation_updated_at
        ON support_tickets (user_id, conversation_id, updated_at DESC)
        '''
    )
    _support_ticket_schema_ready = True


class TicketService:
    def __init__(self) -> None:
        ensure_support_ticket_schema()

    def create_ticket(
        self,
        user_id: int,
        ticket_type: str,
        description: str,
        logs_id: str | None = None,
        conversation_id: str | None = None,
        status: str = 'open',
    ) -> dict:
        ensure_support_ticket_schema()
        now = datetime.utcnow().isoformat()
        ticket_id = execute(
            '''
            INSERT INTO support_tickets (
                user_id, ticket_type, status, description, logs_id, conversation_id, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING ticket_id
            ''',
            (
                user_id,
                ticket_type,
                status,
                description,
                normalize_optional_text(logs_id),
                normalize_optional_text(conversation_id),
                now,
                now,
                now if status == 'resolved' else None,
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def list_tickets(self) -> list[dict]:
        ensure_support_ticket_schema()
        return fetch_all('SELECT * FROM support_tickets ORDER BY updated_at DESC')

    def attach_log_context(
        self,
        ticket_id: int,
        logs_id: str,
        conversation_id: str | None = None,
    ) -> dict | None:
        ensure_support_ticket_schema()
        execute(
            '''
            UPDATE support_tickets
            SET logs_id = ?, conversation_id = COALESCE(?, conversation_id)
            WHERE ticket_id = ?
            ''',
            (
                normalize_optional_text(logs_id),
                normalize_optional_text(conversation_id),
                ticket_id,
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))
