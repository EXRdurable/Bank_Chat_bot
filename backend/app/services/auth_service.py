from datetime import datetime

from fastapi import HTTPException, status

from app.core.security import create_access_token, generate_account_number, hash_secret, verify_secret
from app.db import execute, fetch_one




class AuthService:
    def _validate_password_length(self, password: str) -> None:
        if len(password) < 6:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Password minimum 6 character')

    def serialize_user(self, user: dict) -> dict:
        return {
            'id': user['id'],
            'username': user['username'],
            'user_name': user['username'],
            'first_name': user['first_name'],
            'last_name': user['last_name'],
            'email': user['email'],
            'phone': user['phone'],
            'account_number': user['account_number'],
            'balance': float(user['balance']),
            'account_balance': float(user['balance']),
            'has_pin': bool(user['pin_hash']),
            'role': user['role'],
            'is_active': bool(user['is_active']),
        }

    def get_user_by_username(self, username: str) -> dict | None:
        return fetch_one('SELECT * FROM users WHERE username = ?', (username,))

    def get_user_by_id(self, user_id: int) -> dict | None:
        return fetch_one('SELECT * FROM users WHERE id = ?', (user_id,))

    def register(self, payload: dict) -> dict:
        self._validate_password_length(payload['password'])
        if self.get_user_by_username(payload['username']):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Username already exists.')
        if fetch_one('SELECT id FROM users WHERE email = ?', (payload['email'],)):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Email already exists.')

        now = datetime.utcnow().isoformat()
        user_id = execute(
            '''
            INSERT INTO users (
                username, password_hash, first_name, last_name, email, phone,
                account_number, balance, pin_hash, role, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            ''',
            (
                payload['username'],
                hash_secret(payload['password']),
                payload['first_name'],
                payload['last_name'],
                payload['email'],
                payload['phone'],
                generate_account_number(),
                10000,
                None,
                'customer',
                True,
                now,
                now,
            ),
        )
        user = self.get_user_by_id(user_id)
        return self.serialize_user(user)

    def login(self, username: str, password: str) -> dict:
        user = self.get_user_by_username(username)
        if not user or not verify_secret(password, user['password_hash']):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid username or password.')
        if not user['is_active']:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='User access is denied. If help required call:- "970******"',
            )
        access_token = create_access_token({'sub': str(user['id']), 'role': user['role']})
        return {'access_token': access_token, 'token_type': 'bearer'}

    def change_password(self, user: dict, current_password: str, new_password: str) -> dict:
        self._validate_password_length(new_password)
        if not verify_secret(current_password, user['password_hash']):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Current password is incorrect')
        if current_password == new_password:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='New password must be different')
        execute(
            'UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?',
            (hash_secret(new_password), datetime.utcnow().isoformat(), user['id']),
        )
        return {'message': 'Password updated successfully'}

    def change_pin(self, user: dict, current_pin: str | None, new_pin: str) -> dict:
        if user['pin_hash'] and not verify_secret(current_pin or '', user['pin_hash']):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Current PIN is incorrect')
        execute(
            'UPDATE users SET pin_hash = ?, updated_at = ? WHERE id = ?',
            (hash_secret(new_pin), datetime.utcnow().isoformat(), user['id']),
        )
        return {'message': 'PIN updated successfully'}
