import re

from fastapi import HTTPException, status

from app.core.security import verify_secret
from app.db import execute, fetch_one
from app.services.redis_service import RedisService

TRANSFER_REQUEST_PATTERNS = [
    re.compile(
        r'\b(?:send|transfer|pay)\s+'
        r'(?:(?:nrs?|rs\.?)\s*)?'
        r'(\d+(?:\.\d+)?)'
        r'\s*(?:nrs?|rs\.?)?'
        r'\s+(?:to\s+)?'
        r'([a-z0-9][a-z0-9\s._-]*)\s*$',
        re.IGNORECASE,
    ),
    re.compile(
        r'\b(?:send|transfer|pay)\s+'
        r'([a-z0-9][a-z0-9\s._-]*)'
        r'\s+(?:(?:nrs?|rs\.?)\s*)?'
        r'(\d+(?:\.\d+)?)'
        r'\s*(?:nrs?|rs\.?)?\s*$',
        re.IGNORECASE,
    ),
]
PIN_PATTERN = re.compile(r'^\d{4}$')


class TransactionService:
    def __init__(self) -> None:
        self.redis_service = RedisService()

    def extract_transfer_entities(self, message: str) -> dict | None:
        text = message.strip()
        for index, pattern in enumerate(TRANSFER_REQUEST_PATTERNS):
            match = pattern.search(text)
            if not match:
                continue
            if index == 0:
                amount, recipient_hint = match.group(1), match.group(2)
            else:
                recipient_hint, amount = match.group(1), match.group(2)
            return {
                'amount': float(amount),
                'recipient_hint': recipient_hint.strip(),
            }
        return None

    def find_recipient(self, recipient_hint: str) -> dict | None:
        normalized = recipient_hint.lower()
        recipient = fetch_one(
            '''
            SELECT * FROM users
            WHERE lower(username) = ? OR lower(account_number) = ?
            ''',
            (normalized, normalized),
        )
        if recipient:
            return recipient
        return fetch_one(
            '''
            SELECT * FROM users
            WHERE lower(first_name || ' ' || last_name) = ?
            ''',
            (normalized,),
        )

    def initiate_transfer(self, user: dict, message: str) -> dict:
        entities = self.extract_transfer_entities(message)
        if not entities:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Could not parse transfer request.')
        if not user.get('pin_hash'):
            return {
                'response': 'Set your 4-digit transaction PIN in Settings before sending money.',
                'intent': 'pin_setup_required',
                'data': None,
            }
        recipient = self.find_recipient(entities['recipient_hint'])
        if not recipient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Recipient not found.')
        if int(recipient['id']) == int(user['id']):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Cannot transfer to the same user.')
        if float(user['balance']) < entities['amount']:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Insufficient balance for this transfer.')

        pending_data = {
            'sender_user_id': user['id'],
            'receiver_user_id': recipient['id'],
            'receiver_account_number': recipient['account_number'],
            'amount': entities['amount'],
            'transaction_type': 'transfer',
            'recipient_username': recipient['username'],
        }
        self.redis_service.set_pending_state(user['id'], 'transaction_pin_confirmation', pending_data)
        return {
            'response': (
                f'Enter your 4-digit PIN to send NRS {entities["amount"]:.2f} '
                f'to {recipient["username"]} (A/C: {recipient["account_number"]}). '
                f'Reply "cancel" to stop.'
            ),
            'intent': 'send_money_confirm',
            'data': {
                'amount': entities['amount'],
                'recipient': recipient['username'],
                'recipient_account_number': recipient['account_number'],
            },
        }

    def confirm_transfer(self, user: dict, pending_state: dict, pin_input: str) -> dict:
        if not PIN_PATTERN.fullmatch(pin_input.strip()):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Enter a valid 4-digit PIN to confirm the transfer.')
        if not verify_secret(pin_input.strip(), user.get('pin_hash')):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Incorrect transaction PIN.')

        data = pending_state['data']
        sender = fetch_one('SELECT * FROM users WHERE id = ?', (data['sender_user_id'],))
        receiver = fetch_one('SELECT * FROM users WHERE id = ?', (data['receiver_user_id'],))
        if not sender or not receiver:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Transfer participants not found.')
        if float(sender['balance']) < float(data['amount']):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Insufficient balance for this transfer.')

        execute(
            'UPDATE users SET balance = ?, updated_at = NOW() WHERE id = ?',
            (float(sender['balance']) - float(data['amount']), sender['id']),
        )
        execute(
            'UPDATE users SET balance = ?, updated_at = NOW() WHERE id = ?',
            (float(receiver['balance']) + float(data['amount']), receiver['id']),
        )
        execute(
            '''
            INSERT INTO transactions (
                sender_user_id, receiver_user_id, receiver_account_number, amount, transaction_type, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, NOW())
            RETURNING transaction_id
            ''',
            (
                sender['id'],
                receiver['id'],
                receiver['account_number'],
                float(data['amount']),
                data['transaction_type'],
                'completed',
            ),
        )
        self.redis_service.clear_pending_state(user['id'])
        next_balance = float(sender['balance']) - float(data['amount'])
        return {
            'response': (
                f'Transfer complete. NRS {float(data["amount"]):.2f} was sent to '
                f'{receiver["username"]}. Your new balance is NRS {next_balance:.2f}.'
            ),
            'intent': 'send_money',
            'data': {
                'amount': float(data['amount']),
                'recipient': receiver['username'],
                'recipient_account_number': receiver['account_number'],
                'balance': next_balance,
            },
        }
