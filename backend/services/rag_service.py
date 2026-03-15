"""Policy retrieval and answer-generation helpers."""

import os
import re
from typing import List, Tuple

from sqlalchemy.orm import Session

from models import BankPolicy

try:
    from langchain_ollama import ChatOllama
except Exception:  # pragma: no cover
    ChatOllama = None


POLICY_NOT_FOUND_RESPONSE = (
    "I could not find that policy in the bank database. "
    "Would you like me to create a support ticket?"
)
POLICY_TOKEN_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "bank",
    "can",
    "do",
    "for",
    "get",
    "how",
    "i",
    "in",
    "is",
    "me",
    "my",
    "of",
    "on",
    "or",
    "please",
    "policy",
    "regarding",
    "tell",
    "the",
    "to",
    "what",
    "when",
    "where",
    "which",
    "with",
    "would",
    "you",
}


class RagService:
    def __init__(self) -> None:
        self.llm_model_name = os.getenv("OLLAMA_MODEL", "llama3")

    def _normalize(self, value: str | None) -> str:
        """Normalize stored policy text and user questions for matching."""
        normalized = (value or "").lower().replace("_", " ").replace("-", " ")
        normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
        return re.sub(r"\s+", " ", normalized).strip()

    def _tokens(self, value: str | None) -> set[str]:
        """Split normalized text into lightweight comparable tokens."""
        def canonicalize(token: str) -> str:
            if token.endswith("ies") and len(token) > 4:
                return token[:-3] + "y"
            if token.endswith("s") and len(token) > 3 and not token.endswith("ss"):
                return token[:-1]
            return token

        return {
            canonicalize(token)
            for token in self._normalize(value).split()
            if len(token) > 1 and token not in POLICY_TOKEN_STOPWORDS
        }

    def _policy_score(self, policy: BankPolicy, question: str) -> tuple[int, int, int]:
        """Score one policy row against the user's question."""
        question_text = self._normalize(question)
        question_tokens = self._tokens(question)

        type_text = self._normalize(policy.policy_type)
        topic_text = self._normalize(policy.policy_topic)
        type_tokens = self._tokens(policy.policy_type)
        topic_tokens = self._tokens(policy.policy_topic)
        description_tokens = self._tokens(policy.policy_description)

        score = 0
        if type_text and type_text in question_text:
            score += 12
        if topic_text and topic_text in question_text:
            score += 14

        score += 5 * len(question_tokens & type_tokens)
        topic_overlap = len(question_tokens & topic_tokens)
        score += 6 * topic_overlap
        score += 2 * len(question_tokens & description_tokens)

        detail_score = len(question_tokens & (type_tokens | topic_tokens | description_tokens))
        return score, detail_score, topic_overlap

    def _serialize_policies(self, policies: List[BankPolicy]) -> str:
        """Format retrieved policies into the prompt passed to the LLM."""
        return "\n\n".join(
            [
                f"policy_type: {policy.policy_type}\n"
                f"policy_topic: {policy.policy_topic}\n"
                f"policy_description: {policy.policy_description}"
                for policy in policies
            ]
        )

    def _fallback_answer(self, policies: List[BankPolicy]) -> str:
        """Return a deterministic answer when Ollama is unavailable."""
        if not policies:
            return POLICY_NOT_FOUND_RESPONSE
        if len(policies) == 1:
            return policies[0].policy_description

        lines = [
            f"{policy.policy_type} / {policy.policy_topic}: {policy.policy_description}"
            for policy in policies
        ]
        return "\n".join(lines)

    def find_relevant_policies(self, db: Session, question: str, limit: int = 3) -> List[BankPolicy]:
        """Retrieve the best matching policy rows using keyword/token overlap."""
        policies = db.query(BankPolicy).all()
        ranked: list[tuple[int, int, int, BankPolicy]] = []

        for policy in policies:
            score, detail_score, topic_overlap = self._policy_score(policy, question)
            if score >= 6 or detail_score >= 2:
                ranked.append((score, detail_score, topic_overlap, policy))

        if any(topic_overlap > 0 for _, _, topic_overlap, _ in ranked):
            ranked = [row for row in ranked if row[2] > 0]
            limit = 1

        ranked.sort(key=lambda row: (row[0], row[2], row[1], row[3].sn), reverse=True)

        unique_policies: list[BankPolicy] = []
        seen_keys: set[tuple[str, str, str]] = set()

        for _, _, _, policy in ranked:
            key = (
                self._normalize(policy.policy_type),
                self._normalize(policy.policy_topic),
                self._normalize(policy.policy_description),
            )
            if key in seen_keys:
                continue
            seen_keys.add(key)
            unique_policies.append(policy)
            if len(unique_policies) >= limit:
                break

        return unique_policies

    def answer(self, db: Session, question: str) -> Tuple[str, List[dict]]:
        """Retrieve policy records and optionally rewrite them with Ollama."""
        policies = self.find_relevant_policies(db, question, limit=3)
        if not policies:
            return POLICY_NOT_FOUND_RESPONSE, []

        retrieved_policies = self._serialize_policies(policies)
        payload = [
            {
                "sn": policy.sn,
                "policy_type": policy.policy_type,
                "policy_topic": policy.policy_topic,
            }
            for policy in policies
        ]

        if not ChatOllama:
            return self._fallback_answer(policies), payload

        llm = ChatOllama(model=self.llm_model_name)
        prompt = (
            "You are a supposed to add the policy feature. Your job is to answer user questions "
            "**only using the bank policies provided**.\n\n"
            "Rules:\n"
            "1. Use only the policy information provided from the database.\n"
            "2. Do not guess or invent policies.\n"
            "3. If the policy is not found, reply:\n"
            '"I could not find that policy in the bank database. Would you like me to create a support ticket?"\n\n'
            "Policy Information (from the database):\n"
            f"{retrieved_policies}\n\n"
            "User Question:\n"
            f"{question}\n\n"
            "Answer concisely and clearly using the policy information."
        )
        try:
            response = llm.invoke(prompt)
        except Exception:
            return self._fallback_answer(policies), payload

        content = (response.content or "").strip()
        return content or self._fallback_answer(policies), payload


rag_service = RagService()
