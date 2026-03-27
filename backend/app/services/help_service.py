import csv
import json
import urllib.error
import urllib.request

from app.core.config import ML_DIR, OLLAMA_MODEL, OLLAMA_URL


class HelpService:
    def __init__(self) -> None:
        self.help_items = self._load_help_items()

    def _load_help_items(self) -> list[dict]:
        file_path = ML_DIR / 'help.csv'
        if not file_path.exists():
            return []
        with open(file_path, 'r', encoding='utf-8', errors='ignore', newline='') as file_obj:
            return list(csv.DictReader(file_obj))

    def _score(self, question: str, item: dict) -> int:
        text = ' '.join(str(item.get(key, '')) for key in item.keys()).lower()
        return sum(1 for token in question.lower().split() if token in text)

    def _ollama_answer(self, question: str, context: dict) -> str | None:
        prompt = (
            'Answer the banking help question using the provided help record only.\n\n'
            f'Question: {question}\n\n'
            f'Context: {json.dumps(context, ensure_ascii=True)}'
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

    def answer_help_question(self, question: str, fine_label: str | None = None) -> dict:
        if not self.help_items:
            return {
                'response': 'Help knowledge base is not loaded. Please contact support.',
                'intent': 'help_general',
                'data': {'offer_ticket': True},
            }
        candidates = [row for row in self.help_items if row.get('label') == fine_label] if fine_label else []
        if not candidates:
            candidates = self.help_items

        item = max(candidates, key=lambda row: self._score(question, row))
        llm_answer = self._ollama_answer(question, item)
        response = (
            llm_answer.strip()
            if llm_answer
            else item.get('standard_response') or item.get('response') or 'Support information is unavailable.'
        )
        return {
            'response': f'{response}\n\nWould you like me to create a support ticket for this issue?',
            'intent': 'help_general',
            'data': {'offer_ticket': True, 'help_item': item},
        }
