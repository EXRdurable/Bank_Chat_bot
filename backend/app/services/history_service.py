from datetime import datetime, timedelta

from app.db import execute, fetch_all
from app.services.presidio_service import PresidioService


class HistoryService:
    CHAT_IDLE_WINDOW_MINUTES = 15
    _schema_ready = False

    def __init__(self) -> None:
        self.presidio_service = PresidioService()
        self._ensure_chat_log_schema()

    @classmethod
    def _ensure_chat_log_schema(cls) -> None:
        if cls._schema_ready:
            return

        execute('ALTER TABLE chatbot_logs ADD COLUMN IF NOT EXISTS conversation_id VARCHAR(64)')
        execute(
            '''
            CREATE INDEX IF NOT EXISTS idx_chatbot_logs_user_conversation_created_at
            ON chatbot_logs (user_id, conversation_id, created_at DESC)
            '''
        )
        cls._schema_ready = True

    def get_transactions(self, user_id: int, limit: int = 10) -> list[dict]:
        return fetch_all(
            '''
            SELECT
                *,
                CASE
                    WHEN receiver_user_id = ? THEN 'received'
                    ELSE 'sent'
                END AS direction
            FROM transactions
            WHERE sender_user_id = ? OR receiver_user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            ''',
            (user_id, user_id, user_id, limit),
        )

    def _serialize_timestamp(self, value: object) -> str:
        if isinstance(value, datetime):
            return value.isoformat()
        return str(value)

    def _parse_timestamp(self, value: object) -> datetime | None:
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    def _build_chat_messages(self, item: dict, created_at: str) -> list[dict]:
        return [
            {
                'id': f'{item["logs_id"]}-user',
                'logs_id': item['logs_id'],
                'sender': 'user',
                'text': self.presidio_service.redact(item.get('user_input') or '') or '[REDACTED]',
                'created_at': created_at,
            },
            {
                'id': f'{item["logs_id"]}-bot',
                'logs_id': item['logs_id'],
                'sender': 'bot',
                'text': self.presidio_service.redact(item.get('bot_response') or ''),
                'created_at': created_at,
            },
        ]

    def get_chat_sessions(self, user_id: int, limit: int = 20) -> list[dict]:
        safe_limit = max(1, min(limit, 50))
        fetch_limit = max(200, min(safe_limit * 40, 1000))
        logs = fetch_all(
            '''
            SELECT logs_id, conversation_id, user_input, bot_response, created_at
            FROM (
                SELECT logs_id, conversation_id, user_input, bot_response, created_at
                FROM chatbot_logs
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            ) recent_logs
            ORDER BY created_at ASC
            ''',
            (user_id, fetch_limit),
        )

        idle_gap = timedelta(minutes=self.CHAT_IDLE_WINDOW_MINUTES)
        sessions: list[dict] = []
        current_session: dict | None = None

        for item in logs:
            created_at_dt = self._parse_timestamp(item.get('created_at'))
            created_at = self._serialize_timestamp(item.get('created_at'))
            stored_conversation_id = (item.get('conversation_id') or '').strip() or None

            start_new_session = False
            if current_session is None:
                start_new_session = True
            elif stored_conversation_id:
                start_new_session = current_session['conversation_id'] != stored_conversation_id
            elif current_session.get('stored_conversation_id'):
                start_new_session = True
            elif created_at_dt and current_session.get('_last_created_at'):
                start_new_session = created_at_dt - current_session['_last_created_at'] > idle_gap

            if start_new_session:
                session_id = stored_conversation_id or f'legacy-{created_at.replace(":", "").replace("-", "").replace("T", "-")}-{item["logs_id"]}'
                current_session = {
                    'conversation_id': session_id,
                    'stored_conversation_id': stored_conversation_id,
                    'started_at': created_at,
                    'last_message_at': created_at,
                    'preview': self.presidio_service.redact(item.get('user_input') or '') or 'New chat',
                    'message_count': 0,
                    'messages': [],
                    '_last_created_at': created_at_dt,
                }
                sessions.append(current_session)

            current_session['messages'].extend(self._build_chat_messages(item, created_at))
            current_session['message_count'] = len(current_session['messages'])
            current_session['last_message_at'] = created_at
            current_session['_last_created_at'] = created_at_dt

            latest_preview = self.presidio_service.redact(item.get('user_input') or '') or self.presidio_service.redact(item.get('bot_response') or '')
            if latest_preview:
                current_session['preview'] = latest_preview

        trimmed_sessions = sessions[-safe_limit:]
        response: list[dict] = []
        for session in reversed(trimmed_sessions):
            response.append(
                {
                    key: value
                    for key, value in session.items()
                    if key not in {'stored_conversation_id', '_last_created_at'}
                }
            )
        return response
