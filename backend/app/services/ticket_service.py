from datetime import datetime

from app.db import execute, fetch_all, fetch_one


class TicketService:
    def create_ticket(
        self,
        user_id: int,
        ticket_type: str,
        description: str,
        logs_id: str | None = None,
        status: str = 'open',
    ) -> dict:
        now = datetime.utcnow().isoformat()
        ticket_id = execute(
            '''
            INSERT INTO support_tickets (
                user_id, ticket_type, status, description, logs_id, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING ticket_id
            ''',
            (user_id, ticket_type, status, description, logs_id, now, now, now if status == 'resolved' else None),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def list_tickets(self) -> list[dict]:
        return fetch_all('SELECT * FROM support_tickets ORDER BY updated_at DESC')
