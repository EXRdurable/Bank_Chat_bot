import json
import urllib.error
import urllib.request

from app.core.config import OLLAMA_MODEL, OLLAMA_URL
from app.db import fetch_all


class PolicyRAGService:
    def _score(self, question: str, policy: dict) -> int:
        text = f'{policy["policy_type"]} {policy["policy_topic"]} {policy["policy_description"]}'.lower()
        return sum(1 for token in question.lower().split() if token in text)

    def retrieve_context(self, question: str, limit: int = 3) -> list[dict]:
        policies = fetch_all('SELECT * FROM bank_policies ORDER BY sn ASC')
        ranked = sorted(policies, key=lambda item: self._score(question, item), reverse=True)
        return [item for item in ranked[:limit] if self._score(question, item) > 0] or ranked[:limit]

    def _ollama_answer(self, question: str, context: list[dict]) -> str | None:
        prompt = (
            'Answer the banking policy question using the provided policy context only.\n\n'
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

    def answer_question(self, question: str) -> dict:
        context = self.retrieve_context(question)
        llm_answer = self._ollama_answer(question, context)
        if llm_answer:
            return {
                'response': llm_answer.strip(),
                'intent': 'policy_lookup',
                'data': {'policies': context},
            }
        summary = '\n'.join(
            f'- {item["policy_topic"]}: {item["policy_description"]}'
            for item in context
        )
        return {
            'response': f'Based on current bank policies:\n{summary}',
            'intent': 'policy_lookup',
            'data': {'policies': context},
        }
