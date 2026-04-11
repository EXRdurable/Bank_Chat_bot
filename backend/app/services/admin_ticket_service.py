from datetime import datetime

from fastapi import HTTPException, status

from app.db import execute, fetch_all, fetch_one
from app.services.ticket_service import ensure_support_ticket_schema, normalize_optional_text


class AdminTicketService:
    def __init__(self) -> None:
        ensure_support_ticket_schema()

    def list_tickets(self) -> list[dict]:
        ensure_support_ticket_schema()
        return fetch_all('SELECT * FROM support_tickets ORDER BY updated_at DESC')

    def create_ticket(self, payload: dict) -> dict:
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
                payload['user_id'],
                payload['ticket_type'],
                payload['status'],
                payload['description'],
                normalize_optional_text(payload.get('logs_id')),
                normalize_optional_text(payload.get('conversation_id')),
                now,
                now,
                payload.get('resolved_at') or (now if payload['status'] == 'resolved' else None),
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def update_ticket(self, ticket_id: int, payload: dict) -> dict:
        ensure_support_ticket_schema()
        if not fetch_one('SELECT ticket_id FROM support_tickets WHERE ticket_id = ?', (ticket_id,)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Ticket not found.')
        now = datetime.utcnow().isoformat()
        execute(
            '''
            UPDATE support_tickets
            SET user_id = ?, ticket_type = ?, status = ?, description = ?, logs_id = ?, conversation_id = ?, updated_at = ?, resolved_at = ?
            WHERE ticket_id = ?
            ''',
            (
                payload['user_id'],
                payload['ticket_type'],
                payload['status'],
                payload['description'],
                normalize_optional_text(payload.get('logs_id')),
                normalize_optional_text(payload.get('conversation_id')),
                now,
                payload.get('resolved_at') or (now if payload['status'] == 'resolved' else None),
                ticket_id,
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def delete_ticket(self, ticket_id: int) -> dict:
        if not fetch_one('SELECT ticket_id FROM support_tickets WHERE ticket_id = ?', (ticket_id,)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Ticket not found.')
        execute('DELETE FROM support_tickets WHERE ticket_id = ?', (ticket_id,))
        return {'message': 'Ticket deleted successfully.'}
