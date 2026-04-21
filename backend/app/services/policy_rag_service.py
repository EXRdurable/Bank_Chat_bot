import json
import re
import urllib.error
import urllib.request

from app.core.config import OLLAMA_MODEL, OLLAMA_URL
from app.db import fetch_all


class PolicyRAGService:
    STOPWORDS = {
        'a', 'am', 'an', 'and', 'are', 'can', 'could', 'couldnt', 'find', 'for',
        'from', 'give', 'i', 'in', 'is', 'it', 'me', 'morning', 'my', 'of',
        'on', 'please', 'policy', 'show', 'tell', 'that', 'the', 'this', 'to',
        'up', 'what', 'your',
    }

    def _tokens(self, text: str) -> list[str]:
        normalized = str(text).lower().replace('_', ' ')
        return [token for token in re.findall(r'[a-z0-9]+', normalized) if token not in self.STOPWORDS]

    def _score(self, question: str, policy: dict) -> int:
        question_tokens = self._tokens(question)
        if not question_tokens:
            return 0

        type_tokens = set(self._tokens(policy['policy_type']))
        topic_tokens = set(self._tokens(policy['policy_topic']))
        description_tokens = set(self._tokens(policy['policy_description']))

        score = 0
        for token in question_tokens:
            if token in type_tokens:
                score += 5
            if token in topic_tokens:
                score += 7
            if token in description_tokens:
                score += 1

        question_phrase = ' '.join(question_tokens)
        policy_label = ' '.join(self._tokens(f'{policy["policy_type"]} {policy["policy_topic"]}'))
        if question_phrase and question_phrase in policy_label:
            score += 10

        return score

    def retrieve_context(self, question: str, limit: int = 3, min_score: int = 1) -> list[dict]:
        policies = fetch_all('SELECT * FROM bank_policies ORDER BY sn ASC')
        scored = [(self._score(question, item), item) for item in policies]
        ranked = [item for score, item in sorted(scored, key=lambda pair: pair[0], reverse=True) if score >= min_score]
        return ranked[:limit]

    def _topic_overlap(self, question: str, policy: dict) -> int:
        question_tokens = set(self._tokens(question))
        topic_tokens = set(self._tokens(policy['policy_topic']))
        return len(question_tokens & topic_tokens)

    def _narrow_context_to_specific_topic(self, question: str, context: list[dict]) -> list[dict]:
        if len(context) <= 1:
            return context

        ranked_by_topic = sorted(
            ((self._topic_overlap(question, policy), policy) for policy in context),
            key=lambda pair: pair[0],
            reverse=True,
        )
        best_overlap, best_policy = ranked_by_topic[0]
        if best_overlap > 0 and all(best_overlap > overlap for overlap, _ in ranked_by_topic[1:]):
            return [best_policy]
        return context

    def _needs_claim_verification(self, question: str) -> bool:
        text = question.lower()
        markers = (
            'i am sure',
            'im sure',
            "i'm sure",
            'i think',
            'i believe',
            'i know',
            'is it true',
            'is that true',
            'is that correct',
            'correct?',
            'true?',
            'false?',
            'wrong?',
            'incorrect',
            'someone said',
            'i heard',
            'is it false',
        )
        if any(marker in text for marker in markers):
            return True
        return bool(re.search(r'\b(?:is|are|was|were)\s+(?:only\s+|just\s+|about\s+)?\d+(?:\.\d+)?\s*(?:%|percent|percentage)\b', text))

    def _percentage_claims(self, question: str) -> list[float]:
        matches = re.findall(r'\b(\d+(?:\.\d+)?)\s*(?:%|percent|percentage)\b', question.lower())
        return [float(value) for value in matches]

    def _percentage_values(self, text: str) -> list[float]:
        matches = re.findall(r'\b(\d+(?:\.\d+)?)\s*%', str(text).lower())
        matches.extend(re.findall(r'\b(\d+(?:\.\d+)?)\s*percent\b', str(text).lower()))
        return [float(value) for value in matches]

    def _local_claim_verdict(self, question: str, context: list[dict]) -> str | None:
        if not context or not self._needs_claim_verification(question):
            return None

        claimed_percentages = self._percentage_claims(question)
        if not claimed_percentages:
            return None

        policy_percentages: list[float] = []
        for item in context:
            policy_percentages.extend(self._percentage_values(item.get('policy_description', '')))

        if not policy_percentages:
            return None

        for claimed in claimed_percentages:
            if any(abs(claimed - policy_value) < 0.001 for policy_value in policy_percentages):
                return 'supported'
        return 'unsupported'

    def _build_sources(self, context: list[dict]) -> str:
        if not context:
            return ''
        return '\n'.join(
            f'- {item["policy_type"].replace("_", " ").title()} > {item["policy_topic"].replace("_", " ").title()}'
            for item in context
        )

    def _build_grounded_answer(self, context: list[dict]) -> str:
        if not context:
            return 'I could not find a matching bank policy for that question.'

        policy_family = context[0]['policy_type'].replace('_', ' ').title()
        if len(context) == 1:
            item = context[0]
            topic = item['policy_topic'].replace('_', ' ').title()
            return (
                f'Based on current bank policy records, {policy_family} - {topic}: '
                f'{item["policy_description"]}\n\n'
                f'Sources:\n{self._build_sources(context)}'
            )

        lines = [
            f'- {item["policy_topic"].replace("_", " ").title()}: {item["policy_description"]}'
            for item in context
        ]
        return (
            f'Based on current bank policy records, {policy_family} includes:\n'
            + '\n'.join(lines)
            + f'\n\nSources:\n{self._build_sources(context)}'
        )

    def _ollama_rewrite(self, question: str, context: list[dict], grounded_answer: str) -> str | None:
        if not context:
            return None

        prompt = (
            'You are rewriting a bank policy answer for an end user.\n'
            'The grounded answer and policy context come from the bank database and are the source of truth.\n'
            'If the user message contains a claim, verify it against the source and clearly correct it when needed.\n'
            'Do not invent facts, examples, warnings, or requirements that are not present in the source.\n'
            'Keep the answer natural and concise.\n'
            'Always preserve a Sources section at the end.\n\n'
            f'User question: {question}\n\n'
            f'Grounded answer:\n{grounded_answer}\n\n'
            f'Policy context JSON:\n{json.dumps(context, ensure_ascii=True)}\n'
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
                answer = raw.get('response')
                return answer.strip() if answer else None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

    def _extract_json_object(self, text: str) -> dict | None:
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            pass

        match = re.search(r'\{.*\}', text, re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None

    def _ollama_verify(self, question: str, context: list[dict], grounded_answer: str, candidate_answer: str) -> bool:
        if not context or not candidate_answer:
            return False

        prompt = (
            'You are validating whether a candidate bank policy answer is fully supported by source records.\n'
            'Return strict JSON only in this format: {"supported": true/false, "reason": "..."}\n'
            'Mark supported as false if the candidate adds facts not present in the source, contradicts the source, '
            'or fails to correct a conflicting user claim when the source makes the correct answer clear.\n\n'
            f'User question: {question}\n\n'
            f'Grounded answer:\n{grounded_answer}\n\n'
            f'Policy context JSON:\n{json.dumps(context, ensure_ascii=True)}\n\n'
            f'Candidate answer:\n{candidate_answer}\n'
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
                verification = self._extract_json_object(raw.get('response', ''))
                if verification is None:
                    return False
                return bool(verification.get('supported'))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return False

    def _ollama_claim_verdict(self, question: str, context: list[dict], grounded_answer: str) -> str | None:
        if not context or not self._needs_claim_verification(question):
            return None

        prompt = (
            'You are deciding whether the user claim matches the bank policy source records.\n'
            'Return strict JSON only in this format: {"verdict": "supported|unsupported|unclear"}\n'
            'Use "supported" when the user claim matches the source.\n'
            'Use "unsupported" when the user claim conflicts with the source.\n'
            'Use "unclear" only when the question does not actually contain a concrete claim to check.\n\n'
            f'User question: {question}\n\n'
            f'Grounded answer:\n{grounded_answer}\n\n'
            f'Policy context JSON:\n{json.dumps(context, ensure_ascii=True)}\n'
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
                verdict_payload = self._extract_json_object(raw.get('response', ''))
                if verdict_payload is None:
                    return None
                verdict = str(verdict_payload.get('verdict', '')).strip().lower()
                if verdict in {'supported', 'unsupported'}:
                    return verdict
                return None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None

    def _apply_claim_verdict(self, response: str, verdict: str | None) -> str:
        if verdict not in {'supported', 'unsupported'}:
            return response

        prefix = (
            'Based on current bank policy records, that claim is correct.'
            if verdict == 'supported'
            else 'Based on current bank policy records, that claim is incorrect.'
        )

        if 'Sources:\n' not in response:
            return f'{prefix}\n\n{response}'

        body, sources = response.split('Sources:\n', 1)
        return f'{prefix}\n\n{body.strip()}\n\nSources:\n{sources.strip()}'

    def answer_question(self, question: str) -> dict:
        context = self._narrow_context_to_specific_topic(question, self.retrieve_context(question))
        grounded_answer = self._build_grounded_answer(context)
        natural_answer = self._ollama_rewrite(question, context, grounded_answer)
        claim_verdict = self._local_claim_verdict(question, context) or self._ollama_claim_verdict(question, context, grounded_answer)
        response = grounded_answer
        if natural_answer and self._ollama_verify(question, context, grounded_answer, natural_answer):
            response = natural_answer
        response = self._apply_claim_verdict(response, claim_verdict)
        return {
            'response': response,
            'intent': 'policy_lookup',
            'data': {'policies': context},
        }
