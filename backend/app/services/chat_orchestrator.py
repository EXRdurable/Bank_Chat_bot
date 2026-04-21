import uuid
from datetime import datetime
import re

from fastapi import HTTPException, status

from app.db import execute
from app.services.balance_service import BalanceService
from app.services.help_service import HelpService
from app.services.history_service import HistoryService
from app.services.intent_model_service import IntentModelService
from app.services.policy_rag_service import PolicyRAGService
from app.services.progress_service import progress_service
from app.services.presidio_service import PresidioService
from app.services.redis_service import RedisService
from app.services.ticket_service import TicketService
from app.services.transaction_service import TransactionService


class ChatOrchestrator:
    ACKNOWLEDGEMENT_MESSAGES = {
        'ok',
        'okay',
        'k',
        'kk',
        'sure',
        'alright',
        'all right',
        'got it',
        'understood',
        'noted',
        'fine',
        'cool',
        'thanks',
        'thank you',
        'thx',
    }
    HELP_FOLLOWUP_AFFIRMATIVES = {
        'yes',
        'y',
        'yes please',
        'please do',
        'do it',
        'go ahead',
        'create ticket',
        'open ticket',
        'raise ticket',
        'log ticket',
        'create a ticket',
        'open a ticket',
        'raise a ticket',
        'log a ticket',
        'create support ticket',
        'open support ticket',
        'raise support ticket',
        'log support ticket',
        'ticket please',
        'support ticket please',
    }
    NEGATIVE_MESSAGES = {'no', 'n', 'cancel', 'stop', 'no thanks', 'no thank you', 'not now'}
    SIMPLE_RECIPIENT_BLOCKLIST = {
        'balance',
        'history',
        'statement',
        'policy',
        'policies',
        'help',
        'support',
        'ticket',
        'loan',
        'card',
        'password',
        'pin',
        'problem',
        'issue',
        'complaint',
        'yes',
        'yeah',
        'yep',
        'okay',
        'ok',
    }
    SINGLE_CANDIDATE_CONFIRMATIONS = {
        'yes',
        'y',
        'yeah',
        'yah',
        'yep',
        'yup',
        'ok',
        'okay',
        'sure',
        'confirm',
        'continue',
        'use it',
        'use this',
        'yes please',
        'please do',
        'go ahead',
    }

    def __init__(self) -> None:
        self.balance_service = BalanceService()
        self.history_service = HistoryService()
        self.intent_model_service = IntentModelService()
        self.policy_rag_service = PolicyRAGService()
        self.help_service = HelpService()
        self.ticket_service = TicketService()
        self.presidio_service = PresidioService()
        self.redis_service = RedisService()
        self.transaction_service = TransactionService()

    def classify_intent(self, message: str) -> dict:
        return self.intent_model_service.predict(message)

    def _match_greeting(self, message: str) -> bool:
        return bool(re.fullmatch(r'\s*(hi|hello|hey|hii+|hola|good morning|good afternoon|good evening)\s*[!.]?\s*', message, re.IGNORECASE))

    def _normalize_message(self, message: str) -> str:
        cleaned = re.sub(r'[^a-z0-9\s]', ' ', message.lower())
        return re.sub(r'\s+', ' ', cleaned).strip()

    def _is_acknowledgement(self, message: str) -> bool:
        return self._normalize_message(message) in self.ACKNOWLEDGEMENT_MESSAGES

    def _emit_progress(self, request_id: str | None, step: str, label: str) -> None:
        progress_service.emit(request_id, step, label)

    def _derive_ticket_type(self, *labels: str | None) -> str:
        for label in labels:
            normalized = (label or '').strip().lower()
            if not normalized or normalized in {'ticket_generation', 'fallback'}:
                continue
            if normalized.startswith('help_'):
                normalized = normalized.removeprefix('help_')
            elif normalized.endswith('_help'):
                normalized = normalized.removesuffix('_help')
            normalized = re.sub(r'[^a-z0-9_]+', '_', normalized).strip('_')
            if normalized and normalized not in {'general', 'services'}:
                return normalized
        return 'support'

    def _acknowledgement_result(self, followup_closed: bool = False) -> dict:
        response = (
            'Okay. No support ticket was created. Let me know if you need anything else.'
            if followup_closed
            else 'Okay. Let me know if you need anything else.'
        )
        return {
            'response': response,
            'intent': 'acknowledgement',
            'data': None,
        }

    def _support_ticket_result(self, ticket_id: int) -> dict:
        return {
            'response': f'Support ticket #{ticket_id} created successfully.',
            'intent': 'support_ticket',
            'data': {'ticket_id': ticket_id},
        }

    def _create_support_ticket(
        self,
        *,
        user_id: int,
        ticket_type: str,
        description: str,
        conversation_id: str | None = None,
    ) -> dict:
        ticket = self.ticket_service.create_ticket(
            user_id=user_id,
            ticket_type=ticket_type,
            description=description,
            conversation_id=conversation_id,
        )
        return self._support_ticket_result(ticket['ticket_id'])

    def _pending_pin_message(self, pending_state: dict) -> dict:
        data = pending_state.get('data') or {}
        amount = float(data.get('amount') or 0)
        recipient = data.get('recipient_username') or 'the selected recipient'
        account_number = data.get('receiver_account_number')
        account_suffix = f' (A/C: {account_number})' if account_number else ''
        return {
            'response': (
                f'You have a pending transfer of NRS {amount:.2f} to {recipient}{account_suffix}. '
                'Enter your 4-digit PIN to continue, or reply "cancel" to stop this transfer before starting something else.'
            ),
            'intent': 'send_money_confirm',
            'data': {
                'amount': amount,
                'recipient': recipient,
                'recipient_account_number': account_number,
            },
        }

    def _pending_slot_message(self, pending_state: dict) -> dict:
        data = pending_state.get('data') or {}
        slots = data.get('slots') or {}
        requested_slot = data.get('requested_slot') or 'details'
        amount = slots.get('amount')
        recipient = slots.get('recipient_name')
        if requested_slot == 'recipient' and amount is not None:
            response = (
                f'You have a pending transfer for NRS {float(amount):.2f}. '
                'Please reply with the recipient name or account number, or reply "cancel" to stop this transfer before starting something else.'
            )
        elif requested_slot == 'amount' and recipient:
            response = (
                f'You have a pending transfer to {recipient}. '
                'Please reply with the amount to continue, or reply "cancel" to stop this transfer before starting something else.'
            )
        else:
            response = (
                'You have a pending transfer request. '
                'Please continue that transfer or reply "cancel" to stop it before starting something else.'
            )
        return {
            'response': response,
            'intent': 'send_money_clarification',
            'data': {
                'requested_slot': requested_slot,
                'candidate_recipients': data.get('candidate_recipients') or [],
                'slots': slots,
            },
        }

    def _candidate_reply_matches(self, message: str, candidates: list[dict]) -> bool:
        if not candidates:
            return False
        text = self._normalize_message(message)
        if not text:
            return False
        if text.isdigit() and 0 < int(text) <= len(candidates):
            return True
        if len(candidates) == 1 and text in self.SINGLE_CANDIDATE_CONFIRMATIONS:
            return True
        for candidate in candidates:
            options = {
                self._normalize_message(str(candidate.get('username') or '')),
                self._normalize_message(str(candidate.get('display_name') or '')),
                re.sub(r'\D', '', str(candidate.get('account_number') or '')),
            }
            if text in options:
                return True
        return False

    def _looks_like_simple_recipient_reply(self, message: str) -> bool:
        cleaned = message.strip()
        if not cleaned or len(cleaned) > 80:
            return False

        digits = re.sub(r'\D', '', cleaned)
        if 8 <= len(digits) <= 20:
            return True

        name_candidate = cleaned.lstrip('@')
        normalized = self._normalize_message(name_candidate)
        tokens = normalized.split()
        if not (1 <= len(tokens) <= 4):
            return False
        if any(token in self.SIMPLE_RECIPIENT_BLOCKLIST for token in tokens):
            return False
        return bool(re.fullmatch(r'[a-z][a-z0-9 ._-]*', name_candidate.strip().lower()))

    def _is_pending_transfer_slot_reply(self, message: str, pending_state: dict) -> bool:
        data = pending_state.get('data') or {}
        requested_slot = data.get('requested_slot')
        if requested_slot == 'amount':
            slots = self.transaction_service.extract_transfer_slots(message, requested_slot=requested_slot)
            return slots.get('amount') is not None
        if requested_slot == 'recipient':
            candidates = data.get('candidate_recipients') or []
            return (
                self._candidate_reply_matches(message, candidates)
                or self._looks_like_simple_recipient_reply(message)
            )
        return False

    def _handle_pending_state(
        self,
        user: dict,
        message: str,
        pending_state: dict,
        conversation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict | None:
        text = self._normalize_message(message)
        if pending_state['kind'] == 'transaction_pin_confirmation':
            if text in {'cancel', 'stop', 'no', 'n'}:
                self._emit_progress(request_id, 'pending_transfer_cancel', 'Cancelling pending transfer')
                self.redis_service.clear_pending_state(user['id'])
                return {
                    'response': 'Transfer cancelled. No money was sent.',
                    'intent': 'send_money_cancelled',
                    'data': None,
                }
            if re.fullmatch(r'\d{4}', message.strip()):
                self._emit_progress(request_id, 'transfer_confirmation', 'Confirming transfer with PIN')
                return self.transaction_service.confirm_transfer(user, pending_state, message.strip())
            self._emit_progress(request_id, 'pending_transfer_prompt', 'Waiting for the pending transfer details')
            return self._pending_pin_message(pending_state)
        if pending_state['kind'] == 'transaction_slot_filling':
            self._emit_progress(request_id, 'pending_transfer_review', 'Reviewing pending transfer details')
            prediction = self.classify_intent(message)
            if (
                text not in {'cancel', 'stop', 'no', 'n'}
                and prediction['intent'] not in {'transaction_send', 'fallback'}
                and not self._is_pending_transfer_slot_reply(message, pending_state)
            ):
                return self._pending_slot_message(pending_state)
            return self.transaction_service.continue_transfer(user, pending_state, message)
        if pending_state['kind'] == 'help_followup':
            if text in self.HELP_FOLLOWUP_AFFIRMATIVES:
                pending_data = pending_state.get('data') or {}
                self._emit_progress(request_id, 'ticket_creation', 'Creating support ticket')
                self.redis_service.clear_pending_state(user['id'])
                return self._create_support_ticket(
                    user_id=user['id'],
                    ticket_type=pending_data.get('ticket_type') or 'support',
                    description=pending_data.get('original_message') or message,
                    conversation_id=conversation_id,
                )
            if text in self.NEGATIVE_MESSAGES:
                self._emit_progress(request_id, 'followup_close', 'Closing ticket follow-up')
                self.redis_service.clear_pending_state(user['id'])
                return {
                    'response': 'Okay, no support ticket was created.',
                    'intent': 'help_followup_cancelled',
                    'data': None,
                }
            if self._is_acknowledgement(message):
                self._emit_progress(request_id, 'followup_acknowledgement', 'Closing ticket follow-up')
                self.redis_service.clear_pending_state(user['id'])
                return self._acknowledgement_result(followup_closed=True)
            self.redis_service.clear_pending_state(user['id'])
        return None

    def _format_history(self, items: list[dict]) -> str:
        if not items:
            return 'No recent transactions found.'

        def format_timestamp(value: str) -> str:
            try:
                return datetime.fromisoformat(str(value)).strftime('%b %d, %Y %I:%M %p')
            except ValueError:
                return str(value)

        lines = [
            (
                f'{index}. '
                f'{str(item["transaction_type"]).replace("_", " ").title()} - '
                f'{item.get("direction", "sent")} - '
                f'NRS {float(item["amount"]):.2f} at {format_timestamp(item["created_at"])} - '
                f'{item["status"]}'
            )
            for index, item in enumerate(items, start=1)
        ]
        return 'Recent transactions:\n' + '\n'.join(lines)

    def _redact_user_input_for_logs(self, user_input: str) -> str:
        return self.presidio_service.redact(user_input)

    def _redact_bot_response_for_logs(self, bot_response: str) -> str:
        normalized = re.sub(
            r'((?:current\s+account\s+)?balance\s+is\s+NRS\s+)([\d,]+(?:\.\d{2})?)',
            r'\1[REDACTED_BALANCE]',
            bot_response,
            flags=re.IGNORECASE,
        )
        return self.presidio_service.redact(normalized)

    def _persist_result(
        self,
        user_id: int,
        message: str,
        result: dict,
        conversation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        self._emit_progress(request_id, 'chat_log_save', 'Saving chat log')
        logs_id = self.save_log(user_id, message, result['response'], conversation_id)
        if result.get('intent') == 'support_ticket':
            ticket_id = (result.get('data') or {}).get('ticket_id')
            if ticket_id:
                self._emit_progress(request_id, 'ticket_link', 'Linking ticket to the conversation log')
                self.ticket_service.attach_log_context(ticket_id, logs_id, conversation_id)
        progress_service.complete(request_id, 'Done')
        return result

    def save_log(self, user_id: int, user_input: str, bot_response: str, conversation_id: str | None = None) -> str:
        logs_id = f'LOG-{uuid.uuid4().hex[:12].upper()}'
        normalized_conversation_id = (conversation_id or '').strip() or None
        execute(
            '''
            INSERT INTO chatbot_logs (logs_id, user_id, conversation_id, user_input, bot_response, created_at)
            VALUES (?, ?, ?, ?, ?, NOW())
            ''',
            (
                logs_id,
                user_id,
                normalized_conversation_id,
                self._redact_user_input_for_logs(user_input),
                self._redact_bot_response_for_logs(bot_response),
            ),
        )
        return logs_id

    def reset_chat_state(self, user_id: int) -> None:
        self.redis_service.clear_pending_state(user_id)

    def _handle_classified_intent(
        self,
        user: dict,
        message: str,
        prediction: dict,
        conversation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        intent = prediction['intent']
        if intent == 'transaction_send':
            self._emit_progress(request_id, 'transfer_flow', 'Preparing transfer workflow')
            return self.transaction_service.initiate_transfer(user, message)
        if intent == 'balance_check':
            self._emit_progress(request_id, 'balance_lookup', 'Fetching account balance')
            balance = self.balance_service.get_balance(user['id'])
            return {
                'response': f'Your current account balance is NRS {balance:.2f}.',
                'intent': 'check_balance',
                'data': {'balance': balance},
            }
        if intent == 'transaction_history':
            self._emit_progress(request_id, 'history_lookup', 'Loading transaction history')
            history = self.history_service.get_transactions(user['id'])
            return {
                'response': self._format_history(history),
                'intent': 'transaction_history',
                'data': {'transactions': history},
            }
        if intent == 'policy_queries':
            self._emit_progress(request_id, 'policy_lookup', 'Searching policy knowledge')
            return self.policy_rag_service.answer_question(message)
        if intent == 'help_general':
            self._emit_progress(request_id, 'help_lookup', 'Looking up support guidance')
            policy_context = self.policy_rag_service.retrieve_context(message, limit=2, min_score=2)
            result = self.help_service.answer_help_question(message, prediction.get('fine_label'), policy_context)
            if result['data'] and result['data'].get('offer_ticket'):
                help_item = result['data'].get('help_item') or {}
                self._emit_progress(request_id, 'followup_state_save', 'Saving follow-up state')
                self.redis_service.set_pending_state(
                    user['id'],
                    'help_followup',
                    {
                        'original_message': message,
                        'ticket_type': self._derive_ticket_type(help_item.get('label'), prediction.get('fine_label')),
                    },
                )
            return result
        if intent == 'ticket_generation':
            self._emit_progress(request_id, 'ticket_creation', 'Creating support ticket')
            return self._create_support_ticket(
                user_id=user['id'],
                ticket_type='support',
                description=message,
                conversation_id=conversation_id,
            )

        self._emit_progress(request_id, 'fallback_response', 'Preparing fallback response')
        return {
            'response': 'I could not map that request clearly. Try asking about balance, transfer, policy, history, or support.',
            'intent': 'fallback',
            'data': None,
        }

    def handle_message(
        self,
        user: dict,
        message: str,
        conversation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        self._emit_progress(request_id, 'session_state', 'Reading session state')
        pending_state = self.redis_service.get_pending_state(user['id'])
        if pending_state:
            self._emit_progress(request_id, 'pending_request', 'Continuing pending request')
            result = self._handle_pending_state(user, message, pending_state, conversation_id, request_id)
            if result:
                return self._persist_result(user['id'], message, result, conversation_id, request_id)

        if self._match_greeting(message):
            self._emit_progress(request_id, 'greeting', 'Preparing greeting response')
            result = {
                'response': (
                    f'Hello {user["first_name"] or user["username"]}! '
                    'I can help with balance checks, transfers, transaction history, policies, and support tickets.'
                ),
                'intent': 'greeting',
                'data': None,
            }
            return self._persist_result(user['id'], message, result, conversation_id, request_id)

        if self._is_acknowledgement(message):
            self._emit_progress(request_id, 'acknowledgement', 'Preparing acknowledgement response')
            result = self._acknowledgement_result()
            return self._persist_result(user['id'], message, result, conversation_id, request_id)

        self._emit_progress(request_id, 'intent_classification', 'Checking intent')
        prediction = self.classify_intent(message)
        result = self._handle_classified_intent(user, message, prediction, conversation_id, request_id)
        return self._persist_result(user['id'], message, result, conversation_id, request_id)
