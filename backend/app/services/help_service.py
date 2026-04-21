import csv
import json
import re
import urllib.error
import urllib.request

from app.core.config import ML_DIR, OLLAMA_MODEL, OLLAMA_URL


class HelpService:
    TOKEN_PATTERN = re.compile(r'[a-z0-9]+')
    MIN_DIRECT_HELP_SCORE = 2
    STOPWORDS = {
        'a',
        'about',
        'am',
        'an',
        'and',
        'are',
        'can',
        'could',
        'couldn',
        'couldnt',
        'do',
        'does',
        'for',
        'from',
        'get',
        'have',
        'help',
        'how',
        'i',
        'if',
        'in',
        'is',
        'it',
        'me',
        'morning',
        'my',
        'need',
        'of',
        'on',
        'or',
        'please',
        'problem',
        'support',
        't',
        'the',
        'this',
        'to',
        'today',
        'up',
        'what',
        'when',
        'where',
        'why',
        'with',
        'you',
        'your',
    }

    def __init__(self) -> None:
        self.help_items = self._load_help_items()

    def _load_help_items(self) -> list[dict]:
        file_path = ML_DIR / 'help.csv'
        if not file_path.exists():
            return []
        with open(file_path, 'r', encoding='utf-8', errors='ignore', newline='') as file_obj:
            return list(csv.DictReader(file_obj))

    def _tokens(self, text: str) -> list[str]:
        return [
            token
            for token in self.TOKEN_PATTERN.findall(text.lower())
            if len(token) > 1 and token not in self.STOPWORDS
        ]

    def _score(self, question: str, item: dict) -> int:
        item_tokens = set(self._tokens(' '.join(str(item.get(key, '')) for key in item.keys())))
        if not item_tokens:
            return 0
        return sum(1 for token in self._tokens(question) if token in item_tokens)

    def _best_candidate(self, question: str, candidates: list[dict]) -> tuple[dict | None, int]:
        if not candidates:
            return None, 0

        scored_candidates = [(self._score(question, item), item) for item in candidates]
        best_score, best_item = max(scored_candidates, key=lambda candidate: candidate[0])
        return best_item, best_score

    def _policy_answer(self, policy_context: list[dict]) -> str | None:
        if not policy_context:
            return None

        if len(policy_context) == 1:
            item = policy_context[0]
            topic = item['policy_topic'].replace('_', ' ').title()
            return f'Based on bank policy, {topic}: {item["policy_description"]}'

        lines = [
            f'- {item["policy_topic"].replace("_", " ").title()}: {item["policy_description"]}'
            for item in policy_context
        ]
        return (
            'Based on bank policy records:\n'
            + '\n'.join(lines)
        )

    def _fallback_answer(self, item: dict | None, policy_context: list[dict]) -> str:
        policy_answer = self._policy_answer(policy_context)
        if policy_answer:
            return policy_answer
        if item:
            return item.get('standard_response') or item.get('response') or 'Support information is unavailable.'
        return 'Support information is unavailable.'

    def _clean_answer(self, response: str) -> str:
        cleaned = re.sub(r'\n+\s*Sources?:\s*.*$', '', response, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r'\s*\((?:bank\s+)?policy(?:\s+record)?\s*#?\d+[^)]*\)', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'\s*\((?:source|section):[^)]*\)', '', cleaned, flags=re.IGNORECASE)
        return cleaned.strip()

    def _ollama_answer(self, question: str, help_context: dict | None, policy_context: list[dict]) -> str | None:
        prompt = (
            'Answer the banking help question using the provided help record and bank policy records.\n'
            'Bank policy records are the source of truth when they are more specific than the help record.\n'
            'If a policy record answers the user issue, use it even when the help record is only loosely related.\n'
            'Use help record details only when they directly match the user issue; otherwise rely on policy records.\n'
            'Do not say the information is unavailable just because the help record does not contain it.\n'
            'Do not invent facts, requirements, fees, timelines, phone numbers, or steps that are not in the provided records.\n'
            'Keep the answer natural and concise. Do not ask whether to create a support ticket.\n'
            'Do not include a Sources section, citations, policy IDs, or record numbers in the final answer.\n\n'
            f'Question: {question}\n\n'
            f'Help record JSON: {json.dumps(help_context or {}, ensure_ascii=True)}\n\n'
            f'Policy records JSON: {json.dumps(policy_context, ensure_ascii=True)}'
        )
        payload = json.dumps({'model': OLLAMA_MODEL, 'prompt': prompt, 'stream': False}).encode('utf-8')
        request = urllib.request.Request(
            OLLAMA_URL,
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                raw = json.loads(response.read().decode('utf-8'))
                return raw.get('response')
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

    def answer_help_question(
        self,
        question: str,
        fine_label: str | None = None,
        policy_context: list[dict] | None = None,
    ) -> dict:
        policy_context = policy_context or []
        if not self.help_items and not policy_context:
            return {
                'response': 'Help knowledge base is not loaded. Please contact support.',
                'intent': 'help_general',
                'data': {'offer_ticket': True},
            }

        if not self.help_items:
            response = self._clean_answer(self._fallback_answer(None, policy_context))
            return {
                'response': f'{response}\n\nWould you like me to create a support ticket for this issue?',
                'intent': 'help_general',
                'data': {'offer_ticket': True, 'policy_context': policy_context},
            }

        candidates = [row for row in self.help_items if row.get('label') == fine_label] if fine_label else []
        if not candidates:
            candidates = self.help_items

        item, score = self._best_candidate(question, candidates)
        if score <= 0 and fine_label:
            item, score = self._best_candidate(question, self.help_items)

        if (not item or score <= 0) and not policy_context:
            return {
                'response': (
                    'I can help with bank cards, loans, checkbooks, account access, and banking support. '
                    'If a bank card, account, or transaction is involved, please tell me that detail.'
                ),
                'intent': 'help_general',
                'data': {'offer_ticket': False},
            }

        answer_item = item
        if policy_context and score < self.MIN_DIRECT_HELP_SCORE:
            answer_item = None

        llm_answer = self._ollama_answer(question, answer_item, policy_context)
        response = (
            llm_answer.strip()
            if llm_answer
            else self._fallback_answer(answer_item, policy_context)
        )
        response = self._clean_answer(response)
        return {
            'response': f'{response}\n\nWould you like me to create a support ticket for this issue?',
            'intent': 'help_general',
            'data': {'offer_ticket': True, 'help_item': answer_item, 'policy_context': policy_context},
        }
