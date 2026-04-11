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
from app.services.presidio_service import PresidioService
from app.services.redis_service import RedisService
from app.services.ticket_service import TicketService
from app.services.transaction_service import TransactionService


class ChatOrchestrator:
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

    def _handle_pending_state(
        self,
        user: dict,
        message: str,
        pending_state: dict,
        conversation_id: str | None = None,
    ) -> dict | None:
        text = message.strip().lower()
        if pending_state['kind'] == 'transaction_pin_confirmation':
            if text in {'cancel', 'stop', 'no', 'n'}:
                self.redis_service.clear_pending_state(user['id'])
                return {
                    'response': 'Transfer cancelled. No money was sent.',
                    'intent': 'send_money_cancelled',
                    'data': None,
                }
            if re.fullmatch(r'\d{4}', message.strip()):
                return self.transaction_service.confirm_transfer(user, pending_state, message.strip())
            return self._pending_pin_message(pending_state)
        if pending_state['kind'] == 'transaction_slot_filling':
            prediction = self.classify_intent(message)
            if text not in {'cancel', 'stop', 'no', 'n'} and prediction['intent'] not in {'transaction_send', 'fallback'}:
                return self._pending_slot_message(pending_state)
            return self.transaction_service.continue_transfer(user, pending_state, message)
        if pending_state['kind'] == 'help_followup':
            if any(token in text for token in ['yes', 'ticket', 'create', 'open']):
                pending_data = pending_state.get('data') or {}
                ticket = self.ticket_service.create_ticket(
                    user_id=user['id'],
                    ticket_type=pending_data.get('ticket_type') or 'support',
                    description=pending_data.get('original_message') or message,
                    conversation_id=conversation_id,
                )
                self.redis_service.clear_pending_state(user['id'])
                return {
                    'response': f'Support ticket #{ticket["ticket_id"]} created successfully.',
                    'intent': 'support_ticket',
                    'data': {'ticket_id': ticket['ticket_id']},
                }
            if text in {'no', 'n', 'cancel'}:
                self.redis_service.clear_pending_state(user['id'])
                return {
                    'response': 'Okay, no support ticket was created.',
                    'intent': 'help_followup_cancelled',
                    'data': None,
                }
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

    def _persist_result(self, user_id: int, message: str, result: dict, conversation_id: str | None = None) -> dict:
        logs_id = self.save_log(user_id, message, result['response'], conversation_id)
        if result.get('intent') == 'support_ticket':
            ticket_id = (result.get('data') or {}).get('ticket_id')
            if ticket_id:
                self.ticket_service.attach_log_context(ticket_id, logs_id, conversation_id)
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

    def handle_message(self, user: dict, message: str, conversation_id: str | None = None) -> dict:
        pending_state = self.redis_service.get_pending_state(user['id'])
        if pending_state:
            result = self._handle_pending_state(user, message, pending_state, conversation_id)
            if result:
                return self._persist_result(user['id'], message, result, conversation_id)

        if self._match_greeting(message):
            result = {
                'response': (
                    f'Hello {user["first_name"] or user["username"]}! '
                    'I can help with balance checks, transfers, transaction history, policies, and support tickets.'
                ),
                'intent': 'greeting',
                'data': None,
            }
            return self._persist_result(user['id'], message, result, conversation_id)

        prediction = self.classify_intent(message)
        intent = prediction['intent']
        if intent == 'transaction_send':
            result = self.transaction_service.initiate_transfer(user, message)
        elif intent == 'balance_check':
            balance = self.balance_service.get_balance(user['id'])
            result = {
                'response': f'Your current account balance is NRS {balance:.2f}.',
                'intent': 'check_balance',
                'data': {'balance': balance},
            }
        elif intent == 'transaction_history':
            history = self.history_service.get_transactions(user['id'])
            result = {
                'response': self._format_history(history),
                'intent': 'transaction_history',
                'data': {'transactions': history},
            }
        elif intent == 'policy_queries':
            result = self.policy_rag_service.answer_question(message)
        elif intent == 'help_general':
            result = self.help_service.answer_help_question(message, prediction.get('fine_label'))
            if result['data'] and result['data'].get('offer_ticket'):
                help_item = result['data'].get('help_item') or {}
                self.redis_service.set_pending_state(
                    user['id'],
                    'help_followup',
                    {
                        'original_message': message,
                        'ticket_type': self._derive_ticket_type(help_item.get('label'), prediction.get('fine_label')),
                    },
                )
        elif intent == 'ticket_generation':
            ticket = self.ticket_service.create_ticket(
                user['id'],
                'support',
                message,
                conversation_id=conversation_id,
            )
            result = {
                'response': f'Support ticket #{ticket["ticket_id"]} created successfully.',
                'intent': 'support_ticket',
                'data': {'ticket_id': ticket['ticket_id']},
            }
        else:
            result = {
                'response': 'I could not map that request clearly. Try asking about balance, transfer, policy, history, or support.',
                'intent': 'fallback',
                'data': None,
            }

        return self._persist_result(user['id'], message, result, conversation_id)
