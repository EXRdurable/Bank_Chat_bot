from datetime import datetime

from fastapi import HTTPException, status

from app.db import execute, fetch_all, fetch_one
from app.services.auth_service import AuthService


class AdminUserService:
    def __init__(self) -> None:
        self.auth_service = AuthService()

    def list_users(self) -> list[dict]:
        users = fetch_all('SELECT * FROM users ORDER BY id ASC')
        return [self.auth_service.serialize_user(user) for user in users]

    def set_active(self, user_id: int, is_active: bool) -> dict:
        target = fetch_one('SELECT * FROM users WHERE id = ?', (user_id,))
        if not target:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found.')
        execute(
            'UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?',
            (bool(is_active), datetime.utcnow().isoformat(), user_id),
        )
        return {'message': 'User status updated successfully.'}

    def delete_user(self, user_id: int) -> dict:
        target = fetch_one('SELECT id FROM users WHERE id = ?', (user_id,))
        if not target:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='User not found.')
        execute('DELETE FROM users WHERE id = ?', (user_id,))
        return {'message': 'User deleted successfully.'}
