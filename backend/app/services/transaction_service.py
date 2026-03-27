import re
from difflib import SequenceMatcher

from fastapi import HTTPException, status

from app.core.security import verify_secret
from app.db import execute, fetch_all, fetch_one
from app.services.redis_service import RedisService
from app.services.transfer_entity_service import TransferEntityService


PIN_PATTERN = re.compile(r'^\d{4}$')
CANCEL_TOKENS = {'cancel', 'stop', 'no', 'n'}
FOLLOW_UP_CONFIRM_TOKENS = {'yes', 'y', 'confirm', 'continue', 'use it'}


class TransactionService:
    def __init__(self) -> None:
        self.redis_service = RedisService()
        self.transfer_entity_service = TransferEntityService()

    def _empty_slots(self) -> dict:
        return {
            'amount': None,
            'amount_text': None,
            'recipient_name': None,
            'account_number': None,
            'currency': None,
            'selected_recipient_id': None,
        }

    def extract_transfer_slots(self, message: str, requested_slot: str | None = None) -> dict:
        slots = self.transfer_entity_service.extract(message)
        cleaned = re.sub(r'\s+', ' ', message.strip())
        if requested_slot == 'recipient' and not slots.get('recipient_name') and not slots.get('account_number'):
            if re.fullmatch(r'\d{8,20}', cleaned):
                slots['account_number'] = cleaned
            elif cleaned and cleaned.lower() not in CANCEL_TOKENS:
                slots['recipient_name'] = cleaned
        return slots

    def _merge_slots(self, existing: dict, incoming: dict) -> dict:
        merged = self._empty_slots()
        merged.update(existing or {})

        recipient_updated = False
        for key in ('amount', 'amount_text', 'recipient_name', 'account_number', 'currency'):
            value = incoming.get(key)
            if value in (None, ''):
                continue
            merged[key] = value
            if key in {'recipient_name', 'account_number'}:
                recipient_updated = True

        if recipient_updated:
            merged['selected_recipient_id'] = None

        if incoming.get('selected_recipient_id'):
            merged['selected_recipient_id'] = incoming['selected_recipient_id']

        return merged

    def _normalize_name(self, value: str | None) -> str | None:
        if not value:
            return None
        normalized = re.sub(r'\s+', ' ', value.strip().lower())
        return normalized or None

    def _user_display_name(self, user: dict) -> str:
        full_name = ' '.join(part for part in [user.get('first_name'), user.get('last_name')] if part).strip()
        return full_name or str(user['username'])

    def _candidate_payload(self, user: dict) -> dict:
        return {
            'id': int(user['id']),
            'username': str(user['username']),
            'display_name': self._user_display_name(user),
            'account_number': str(user['account_number']),
        }

    def _format_candidates(self, candidates: list[dict]) -> str:
        if not candidates:
            return ''
        lines = [
            f'{index}. {candidate["display_name"]} (@{candidate["username"]}) - A/C: {candidate["account_number"]}'
            for index, candidate in enumerate(candidates, start=1)
        ]
        return '\n'.join(lines)

    def _set_slot_state(
        self,
        user_id: int,
        slots: dict,
        response: str,
        requested_slot: str,
        candidates: list[dict] | None = None,
    ) -> dict:
        data = {
            'slots': slots,
            'requested_slot': requested_slot,
            'candidate_recipients': candidates or [],
        }
        self.redis_service.set_pending_state(user_id, 'transaction_slot_filling', data)
        return {
            'response': response,
            'intent': 'send_money_clarification',
            'data': {
                'requested_slot': requested_slot,
                'candidate_recipients': candidates or [],
                'slots': slots,
            },
        }

    def _cancel_transfer(self, user_id: int) -> dict:
        self.redis_service.clear_pending_state(user_id)
        return {
            'response': 'Transfer cancelled. No money was sent.',
            'intent': 'send_money_cancelled',
            'data': None,
        }

    def _find_user_by_id(self, user_id: int) -> dict | None:
        return fetch_one('SELECT * FROM users WHERE id = ?', (user_id,))

    def _find_by_account_number(self, user_id: int, account_number: str) -> dict | None:
        return fetch_one(
            'SELECT * FROM users WHERE account_number = ? AND id <> ?',
            (account_number, user_id),
        )

    def _find_exact_name_matches(self, user_id: int, recipient_name: str) -> list[dict]:
        normalized = self._normalize_name(recipient_name)
        if not normalized:
            return []
        return fetch_all(
            '''
            SELECT * FROM users
            WHERE id <> ?
              AND (
                lower(username) = ?
                OR lower(first_name || ' ' || last_name) = ?
                OR lower(first_name) = ?
                OR lower(last_name) = ?
              )
            ''',
            (user_id, normalized, normalized, normalized, normalized),
        )

    def _user_matches_name(self, user: dict, recipient_name: str) -> bool:
        normalized = self._normalize_name(recipient_name)
        if not normalized:
            return False
        options = {
            self._normalize_name(str(user.get('username'))),
            self._normalize_name(self._user_display_name(user)),
            self._normalize_name(str(user.get('first_name') or '')),
            self._normalize_name(str(user.get('last_name') or '')),
        }
        return normalized in options

    def _similarity(self, source: str, candidate: str) -> float:
        if not source or not candidate:
            return 0.0
        if source == candidate:
            return 1.0
        if source in candidate or candidate in source:
            return 0.92
        return SequenceMatcher(None, source, candidate).ratio()

    def _rank_fuzzy_candidates(self, user_id: int, recipient_name: str, limit: int = 3) -> list[dict]:
        normalized = self._normalize_name(recipient_name)
        if not normalized:
            return []

        users = fetch_all('SELECT * FROM users WHERE id <> ?', (user_id,))
        ranked: list[tuple[float, dict]] = []
        for user in users:
            candidate_strings = [
                self._normalize_name(str(user.get('username'))),
                self._normalize_name(self._user_display_name(user)),
                self._normalize_name(str(user.get('first_name') or '')),
                self._normalize_name(str(user.get('last_name') or '')),
            ]
            score = max(self._similarity(normalized, candidate or '') for candidate in candidate_strings)
            if score >= 0.62:
                ranked.append((score, user))

        ranked.sort(key=lambda item: item[0], reverse=True)
        seen_ids: set[int] = set()
        candidates: list[dict] = []
        for _, user in ranked:
            user_id_value = int(user['id'])
            if user_id_value in seen_ids:
                continue
            seen_ids.add(user_id_value)
            candidates.append(self._candidate_payload(user))
            if len(candidates) >= limit:
                break
        return candidates

    def _combine_candidates(self, *candidate_lists: list[dict]) -> list[dict]:
        combined: list[dict] = []
        seen_ids: set[int] = set()
        for candidate_list in candidate_lists:
            for candidate in candidate_list:
                candidate_id = int(candidate['id'])
                if candidate_id in seen_ids:
                    continue
                seen_ids.add(candidate_id)
                combined.append(candidate)
        return combined

    def _select_candidate_from_follow_up(self, message: str, candidates: list[dict]) -> dict | None:
        if not candidates:
            return None

        text = message.strip()
        normalized = self._normalize_name(text)
        if text.isdigit():
            index = int(text) - 1
            if 0 <= index < len(candidates):
                return self._find_user_by_id(candidates[index]['id'])

        if len(candidates) == 1 and normalized in FOLLOW_UP_CONFIRM_TOKENS:
            return self._find_user_by_id(candidates[0]['id'])

        for candidate in candidates:
            options = {
                self._normalize_name(candidate['username']),
                self._normalize_name(candidate['display_name']),
                candidate['account_number'],
            }
            if normalized in options or text == candidate['account_number']:
                return self._find_user_by_id(candidate['id'])
        return None

    def _resolve_recipient(self, user: dict, slots: dict) -> dict:
        selected_recipient_id = slots.get('selected_recipient_id')
        if selected_recipient_id:
            recipient = self._find_user_by_id(int(selected_recipient_id))
            if recipient and int(recipient['id']) != int(user['id']):
                return {'status': 'resolved', 'recipient': recipient}

        account_number = slots.get('account_number')
        recipient_name = slots.get('recipient_name')
        account_match = self._find_by_account_number(user['id'], account_number) if account_number else None
        exact_name_matches = self._find_exact_name_matches(user['id'], recipient_name) if recipient_name else []

        if account_match and not recipient_name:
            return {'status': 'resolved', 'recipient': account_match}

        if account_match and recipient_name:
            if self._user_matches_name(account_match, recipient_name):
                return {'status': 'resolved', 'recipient': account_match}
            matching_exact = [match for match in exact_name_matches if int(match['id']) == int(account_match['id'])]
            if matching_exact:
                return {'status': 'resolved', 'recipient': account_match}
            account_candidate = self._candidate_payload(account_match)
            response = (
                f'The name "{recipient_name}" does not match account {account_number}. '
                f'Reply "1" to use {account_candidate["display_name"]} (@{account_candidate["username"]}), '
                'send the correct recipient details, or reply "no" to cancel.\n'
                f'{self._format_candidates([account_candidate])}'
            )
            return {
                'status': 'clarify',
                'requested_slot': 'recipient',
                'response': response,
                'candidates': [account_candidate],
            }

        if account_number and not account_match:
            exact_candidates = [self._candidate_payload(match) for match in exact_name_matches]
            fuzzy_candidates = self._rank_fuzzy_candidates(user['id'], recipient_name) if recipient_name else []
            candidates = self._combine_candidates(exact_candidates, fuzzy_candidates)
            if candidates:
                response = (
                    f'I could not find account {account_number}. '
                    'I found these recipient matches instead. Reply with the number, '
                    'send corrected recipient details, or reply "no" to cancel.\n'
                    f'{self._format_candidates(candidates)}'
                )
                return {
                    'status': 'clarify',
                    'requested_slot': 'recipient',
                    'response': response,
                    'candidates': candidates,
                }
            response = (
                f'I could not find account {account_number}. '
                'Please enter the correct recipient name or account number, or reply "no" to cancel.'
            )
            return {
                'status': 'clarify',
                'requested_slot': 'recipient',
                'response': response,
                'candidates': [],
            }

        if recipient_name:
            if len(exact_name_matches) == 1:
                return {'status': 'resolved', 'recipient': exact_name_matches[0]}
            if len(exact_name_matches) > 1:
                candidates = [self._candidate_payload(match) for match in exact_name_matches[:3]]
                response = (
                    f'I found multiple recipients matching "{recipient_name}". '
                    'Reply with the number, the exact account number, or "no" to cancel.\n'
                    f'{self._format_candidates(candidates)}'
                )
                return {
                    'status': 'clarify',
                    'requested_slot': 'recipient',
                    'response': response,
                    'candidates': candidates,
                }

            fuzzy_candidates = self._rank_fuzzy_candidates(user['id'], recipient_name)
            if fuzzy_candidates:
                response = (
                    f'I could not find an exact recipient for "{recipient_name}". '
                    'Did you mean one of these? Reply with the number, the correct recipient details, or "no" to cancel.\n'
                    f'{self._format_candidates(fuzzy_candidates)}'
                )
                return {
                    'status': 'clarify',
                    'requested_slot': 'recipient',
                    'response': response,
                    'candidates': fuzzy_candidates,
                }

            response = (
                f'I could not find "{recipient_name}" in your recipients. '
                'Please enter the correct recipient name or account number, or reply "no" to cancel.'
            )
            return {
                'status': 'clarify',
                'requested_slot': 'recipient',
                'response': response,
                'candidates': [],
            }

        response = 'Who would you like to send money to? Reply with a recipient name or account number, or "no" to cancel.'
        return {
            'status': 'clarify',
            'requested_slot': 'recipient',
            'response': response,
            'candidates': [],
        }

    def _build_pin_confirmation(self, user: dict, recipient: dict, amount: float) -> dict:
        if not user.get('pin_hash'):
            return {
                'response': 'Set your 4-digit transaction PIN in Settings before sending money.',
                'intent': 'pin_setup_required',
                'data': None,
            }

        pending_data = {
            'sender_user_id': user['id'],
            'receiver_user_id': recipient['id'],
            'receiver_account_number': recipient['account_number'],
            'amount': amount,
            'transaction_type': 'transfer',
            'recipient_username': recipient['username'],
        }
        self.redis_service.set_pending_state(user['id'], 'transaction_pin_confirmation', pending_data)
        return {
            'response': (
                f'Enter your 4-digit PIN to send NRS {amount:.2f} '
                f'to {recipient["username"]} (A/C: {recipient["account_number"]}). '
                f'Reply "cancel" to stop.'
            ),
            'intent': 'send_money_confirm',
            'data': {
                'amount': amount,
                'recipient': recipient['username'],
                'recipient_account_number': recipient['account_number'],
            },
        }

    def _process_transfer_request(self, user: dict, message: str, pending_state: dict | None = None) -> dict:
        text = message.strip()
        if not text:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Please enter a transfer request.')

        if text.lower() in CANCEL_TOKENS:
            return self._cancel_transfer(user['id'])

        slots = self._empty_slots()
        requested_slot = None
        candidate_recipients: list[dict] = []
        if pending_state:
            slots.update(pending_state['data'].get('slots') or {})
            requested_slot = pending_state['data'].get('requested_slot')
            candidate_recipients = pending_state['data'].get('candidate_recipients') or []

        selected_recipient = self._select_candidate_from_follow_up(text, candidate_recipients)
        if selected_recipient:
            slots['selected_recipient_id'] = int(selected_recipient['id'])
            slots['recipient_name'] = selected_recipient['username']
            slots['account_number'] = selected_recipient['account_number']

        is_numeric_candidate_choice = bool(candidate_recipients) and text.isdigit() and 0 < int(text) <= len(candidate_recipients)
        is_single_candidate_confirmation = (
            len(candidate_recipients) == 1 and self._normalize_name(text) in FOLLOW_UP_CONFIRM_TOKENS
        )
        extracted_slots = {}
        if not (is_numeric_candidate_choice or is_single_candidate_confirmation):
            extracted_slots = self.extract_transfer_slots(text, requested_slot=requested_slot)
        slots = self._merge_slots(slots, extracted_slots)

        recipient_identifiers_present = bool(
            slots.get('selected_recipient_id') or slots.get('recipient_name') or slots.get('account_number')
        )
        if not recipient_identifiers_present:
            if slots.get('amount') is not None:
                response = (
                    f'Who would you like to send NRS {float(slots["amount"]):.2f} to? '
                    'Reply with a recipient name or account number, or "no" to cancel.'
                )
            else:
                response = 'Who would you like to send money to? Reply with a recipient name or account number, or "no" to cancel.'
            return self._set_slot_state(user['id'], slots, response, requested_slot='recipient')

        resolution = self._resolve_recipient(user, slots)
        if resolution['status'] != 'resolved':
            return self._set_slot_state(
                user['id'],
                slots,
                resolution['response'],
                requested_slot=resolution['requested_slot'],
                candidates=resolution.get('candidates'),
            )

        recipient = resolution['recipient']
        slots['selected_recipient_id'] = int(recipient['id'])
        slots['recipient_name'] = recipient['username']
        slots['account_number'] = recipient['account_number']

        amount = slots.get('amount')
        if amount is None:
            response = (
                f'How much would you like to send to {self._user_display_name(recipient)} '
                f'(@{recipient["username"]})? Reply with the amount or "no" to cancel.'
            )
            return self._set_slot_state(user['id'], slots, response, requested_slot='amount')

        if float(amount) <= 0:
            response = 'Please enter a valid transfer amount greater than zero, or reply "no" to cancel.'
            return self._set_slot_state(user['id'], slots, response, requested_slot='amount')

        if int(recipient['id']) == int(user['id']):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Cannot transfer to the same user.')
        if float(user['balance']) < float(amount):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Insufficient balance for this transfer.')

        return self._build_pin_confirmation(user, recipient, float(amount))

    def initiate_transfer(self, user: dict, message: str) -> dict:
        return self._process_transfer_request(user, message)

    def continue_transfer(self, user: dict, pending_state: dict, message: str) -> dict:
        return self._process_transfer_request(user, message, pending_state=pending_state)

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
