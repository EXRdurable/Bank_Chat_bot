from app.db import fetch_all


class HistoryService:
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
