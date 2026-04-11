from fastapi import HTTPException, status

from app.db import execute, fetch_all, fetch_one
from app.services.ticket_service import build_ticket_record, ensure_support_ticket_schema


class AdminTicketService:
    def __init__(self) -> None:
        ensure_support_ticket_schema()

    def _require_ticket(self, ticket_id: int) -> None:
        if not fetch_one('SELECT ticket_id FROM support_tickets WHERE ticket_id = ?', (ticket_id,)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Ticket not found.')

    def list_tickets(self) -> list[dict]:
        ensure_support_ticket_schema()
        return fetch_all('SELECT * FROM support_tickets ORDER BY updated_at DESC')

    def create_ticket(self, payload: dict) -> dict:
        ensure_support_ticket_schema()
        ticket_record = build_ticket_record(
            user_id=payload['user_id'],
            ticket_type=payload['ticket_type'],
            status=payload['status'],
            description=payload['description'],
            logs_id=payload.get('logs_id'),
            conversation_id=payload.get('conversation_id'),
            resolved_at=payload.get('resolved_at'),
        )
        ticket_id = execute(
            '''
            INSERT INTO support_tickets (
                user_id, ticket_type, status, description, logs_id, conversation_id, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING ticket_id
            ''',
            (
                ticket_record['user_id'],
                ticket_record['ticket_type'],
                ticket_record['status'],
                ticket_record['description'],
                ticket_record['logs_id'],
                ticket_record['conversation_id'],
                ticket_record['created_at'],
                ticket_record['updated_at'],
                ticket_record['resolved_at'],
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def update_ticket(self, ticket_id: int, payload: dict) -> dict:
        ensure_support_ticket_schema()
        self._require_ticket(ticket_id)
        ticket_record = build_ticket_record(
            user_id=payload['user_id'],
            ticket_type=payload['ticket_type'],
            status=payload['status'],
            description=payload['description'],
            logs_id=payload.get('logs_id'),
            conversation_id=payload.get('conversation_id'),
            resolved_at=payload.get('resolved_at'),
        )
        execute(
            '''
            UPDATE support_tickets
            SET user_id = ?, ticket_type = ?, status = ?, description = ?, logs_id = ?, conversation_id = ?, updated_at = ?, resolved_at = ?
            WHERE ticket_id = ?
            ''',
            (
                ticket_record['user_id'],
                ticket_record['ticket_type'],
                ticket_record['status'],
                ticket_record['description'],
                ticket_record['logs_id'],
                ticket_record['conversation_id'],
                ticket_record['updated_at'],
                ticket_record['resolved_at'],
                ticket_id,
            ),
        )
        return fetch_one('SELECT * FROM support_tickets WHERE ticket_id = ?', (ticket_id,))

    def delete_ticket(self, ticket_id: int) -> dict:
        self._require_ticket(ticket_id)
        execute('DELETE FROM support_tickets WHERE ticket_id = ?', (ticket_id,))
        return {'message': 'Ticket deleted successfully.'}
