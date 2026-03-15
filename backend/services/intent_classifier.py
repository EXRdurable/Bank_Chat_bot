"""Intent classification helpers built on a small scikit-learn text model."""

import csv
import json
import logging
import os
import pickle
import re
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Tuple

import numpy as np
from scipy.sparse import hstack
from sklearn import __version__ as sklearn_version
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import LabelEncoder

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_PATH = BASE_DIR.parent / "ml" / "bank_intent_model.pkl"
FALLBACK_MODEL_PATH = BASE_DIR.parent / "ml" / "model.pkl"
MODEL_PATH = Path(os.getenv("INTENT_MODEL_PATH", DEFAULT_MODEL_PATH if DEFAULT_MODEL_PATH.exists() else FALLBACK_MODEL_PATH))

DEFAULT_JSON = BASE_DIR.parent / "ml" / "bank_intent_dataset.json"
DEFAULT_CSV = BASE_DIR.parent / "ml" / "bank_intent_dataset.csv"
DATASET_PATH = Path(os.getenv("INTENT_DATASET_PATH", DEFAULT_JSON if DEFAULT_JSON.exists() else DEFAULT_CSV))

FALLBACK_THRESHOLD = float(os.getenv("INTENT_FALLBACK_THRESHOLD", "0.6"))
FALLBACK_RESPONSE = (
    "I'm sorry, I didn't quite catch that. "
    "Do you want to check your balance or make a transfer?"
)

BALANCE_PATTERN = re.compile(
    r"\b(balance|account balance|available balance|how much (money|balance))\b",
    re.IGNORECASE,
)
POLICY_HINT_PATTERN = re.compile(
    r"\b("
    r"policy|penalty|fee|fees|charge|charges|limit|limits|interest|rate|rates|"
    r"eligibility|eligible|documents|document|approval|prepayment|repayment|terms"
    r")\b",
    re.IGNORECASE,
)
GREETING_PATTERN = re.compile(
    r"^\s*(hi|hello|hey|good\s+(morning|afternoon|evening))[\s!.?,]*$",
    re.IGNORECASE,
)
LOAN_PATTERN = re.compile(r"\b(?:loan|loans|emi|mortgage)\b", re.IGNORECASE)
SUPPORT_CONTACT_PATTERN = re.compile(
    r"\b("
    r"customer support|contact support|support team|support desk|help desk|customer care|"
    r"care team|live agent|human agent|customer service|service representative|"
    r"speak to (?:support|an agent|a representative|someone)|"
    r"talk to (?:support|an agent|a representative|someone)|"
    r"need (?:customer\s+)?support"
    r")\b",
    re.IGNORECASE,
)
SUPPORT_TICKET_PATTERN = re.compile(r"\b(ticket|case|complaint|issue)\b", re.IGNORECASE)

INTENT_ALIASES = {
    "transaction_history": "check_history",
    "transaction_send": "send_money",
    "policy_questions": "view_policy",
    "ticket_generation": "support_ticket_prompt",
}

logger = logging.getLogger(__name__)


@dataclass
class IntentModel:
    tfidf_char: TfidfVectorizer
    tfidf_word: TfidfVectorizer
    clf_fine: LogisticRegression
    le_fine: LabelEncoder

    def predict_proba(self, texts: list[str]) -> np.ndarray:
        xc = self.tfidf_char.transform(texts)
        xw = self.tfidf_word.transform(texts)
        x = hstack([xc, xw])
        return self.clf_fine.predict_proba(x)

    @property
    def classes_(self) -> np.ndarray:
        return self.le_fine.classes_


@dataclass
class SimpleIntentModel:
    tfidf: TfidfVectorizer
    clf: LogisticRegression

    def predict_proba(self, texts: list[str]) -> np.ndarray:
        x = self.tfidf.transform(texts)
        return self.clf.predict_proba(x)

    @property
    def classes_(self) -> np.ndarray:
        return np.asarray(self.clf.classes_)


class SupportsIntentPrediction(Protocol):
    def predict_proba(self, texts: list[str]) -> np.ndarray: ...

    @property
    def classes_(self) -> np.ndarray: ...


def load_dataset() -> tuple[list[str], list[str]]:
    """Load the training dataset from JSON or CSV."""
    texts: list[str] = []
    labels: list[str] = []

    if DATASET_PATH.suffix.lower() == ".json":
        with open(DATASET_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            for row in data:
                text = row.get("text")
                label = row.get("label")
                if text and label:
                    texts.append(text)
                    labels.append(label)
        else:
            for intent in data.get("intents", []):
                for ex in intent.get("examples", []):
                    texts.append(ex)
                    labels.append(intent.get("label"))
    elif DATASET_PATH.suffix.lower() == ".csv":
        with open(DATASET_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                text = row.get("text")
                label = row.get("label")
                if text and label:
                    texts.append(text)
                    labels.append(label)
    else:
        raise ValueError(f"Unsupported dataset format: {DATASET_PATH}")

    return texts, labels


def train_model() -> IntentModel:
    """Train and persist the intent classifier used by the chat router."""
    texts, labels = load_dataset()

    le_fine = LabelEncoder().fit(labels)

    tfidf_char = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 5),
        max_features=80_000,
        sublinear_tf=True,
        min_df=2,
    )
    tfidf_word = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 3),
        max_features=60_000,
        sublinear_tf=True,
        min_df=2,
    )

    X_char = tfidf_char.fit_transform(texts)
    X_word = tfidf_word.fit_transform(texts)
    X = hstack([X_char, X_word])

    clf_fine = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)

    y_fine = le_fine.transform(labels)

    clf_fine.fit(X, y_fine)

    model_bundle = {
        "tfidf_char": tfidf_char,
        "tfidf_word": tfidf_word,
        "clf_fine": clf_fine,
        "le_fine": le_fine,
        "fine_labels": list(le_fine.classes_),
        "num_samples": len(texts),
        "sklearn_version": sklearn_version,
    }

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(model_bundle, f)

    return IntentModel(tfidf_char, tfidf_word, clf_fine, le_fine)


def _build_model(bundle: dict) -> SupportsIntentPrediction | None:
    """Normalize supported pickle layouts into a shared prediction interface."""
    combined_vectorizer_keys = {"tfidf_char", "tfidf_word", "clf_fine", "le_fine"}
    simple_vectorizer_keys = {"tfidf", "clf"}

    if combined_vectorizer_keys.issubset(bundle.keys()):
        return IntentModel(
            bundle["tfidf_char"],
            bundle["tfidf_word"],
            bundle["clf_fine"],
            bundle["le_fine"],
        )

    if simple_vectorizer_keys.issubset(bundle.keys()):
        return SimpleIntentModel(bundle["tfidf"], bundle["clf"])

    return None


def _is_usable_model(model: SupportsIntentPrediction, path: Path) -> bool:
    """Reject loaded models that cannot complete a minimal prediction round-trip."""
    try:
        proba = model.predict_proba(["model smoke test"])
        classes = np.asarray(model.classes_)
    except Exception:
        logger.warning("Discarding intent model at %s because prediction smoke test failed", path, exc_info=True)
        return False

    if not isinstance(proba, np.ndarray) or proba.ndim != 2 or proba.shape[0] != 1:
        logger.warning("Discarding intent model at %s because predict_proba returned an invalid shape", path)
        return False

    if classes.size == 0 or proba.shape[1] != classes.size:
        logger.warning("Discarding intent model at %s because classes/probabilities do not line up", path)
        return False

    return True


def _load_model_bundle(path: Path) -> SupportsIntentPrediction | None:
    """Load a saved model bundle and ignore incompatible pickles."""
    try:
        with warnings.catch_warnings(record=True) as caught_warnings:
            warnings.simplefilter("always", InconsistentVersionWarning)
            with open(path, "rb") as f:
                bundle = pickle.load(f)
    except (pickle.PickleError, EOFError, AttributeError, ValueError, TypeError):
        return None

    if not isinstance(bundle, dict):
        return None

    model = _build_model(bundle)
    if model is None:
        return None

    mismatch_warning = next(
        (warning for warning in caught_warnings if issubclass(warning.category, InconsistentVersionWarning)),
        None,
    )
    if mismatch_warning is not None:
        logger.warning("Loaded intent model at %s with sklearn version mismatch: %s", path, mismatch_warning.message)

    if not _is_usable_model(model, path):
        return None

    return model


def get_model() -> SupportsIntentPrediction:
    """Return the cached model from disk or retrain if it is missing/stale."""
    global _model
    if _model is not None:
        return _model

    if MODEL_PATH.exists():
        model = _load_model_bundle(MODEL_PATH)
        if model:
            _model = model
            return _model
        logger.info("Retraining intent model at %s with scikit-learn %s", MODEL_PATH, sklearn_version)
    _model = train_model()
    return _model


_model: SupportsIntentPrediction | None = None


def classify(text: str) -> Tuple[str, float]:
    """Classify free-text into one of the supported banking intents."""
    global _model

    if GREETING_PATTERN.search(text):
        return "greeting", 1.0

    if BALANCE_PATTERN.search(text) and not POLICY_HINT_PATTERN.search(text):
        return "check_balance", 1.0

    # Route obvious loan-policy questions deterministically instead of relying on ML confidence.
    if LOAN_PATTERN.search(text) and POLICY_HINT_PATTERN.search(text):
        return "view_policy", 1.0

    # Short support-contact requests often underfit the model and should not fall back.
    if SUPPORT_CONTACT_PATTERN.search(text) and not SUPPORT_TICKET_PATTERN.search(text):
        return "help_other", 1.0

    if _model is None:
        _model = get_model()

    proba = _model.predict_proba([text])[0]
    max_proba = float(np.max(proba))
    label = _model.classes_[int(np.argmax(proba))]
    label = INTENT_ALIASES.get(label, label)

    if max_proba < FALLBACK_THRESHOLD:
        return "fallback", max_proba
    return label, max_proba


def extract_send_money_entities(text: str) -> dict | None:
    """Extract amount and recipient from simple transfer phrasings."""
    patterns = [
        re.compile(
            r"(?:send|transfer|pay|wire|remit)?\s*"
            r"(\d+(?:\.\d+)?)\s*(?:rs|rupees?|inr|nrs)?\s+"
            r"to\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)",
            re.IGNORECASE,
        ),
        re.compile(
            r"pay\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)\s+"
            r"(\d+(?:\.\d+)?)\s*(?:rs|rupees?|inr|nrs)?",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:send|transfer|wire|remit)\s+"
            r"([a-zA-Z]+(?:\s+[a-zA-Z]+)?)\s+"
            r"(\d+(?:\.\d+)?)\s*(?:rs|rupees?|inr|nrs)?",
            re.IGNORECASE,
        ),
    ]

    for pattern in patterns:
        match = pattern.search(text)
        if not match:
            continue

        first, second = match.group(1).strip(), match.group(2).strip()
        if re.fullmatch(r"\d+(?:\.\d+)?", first):
            return {"amount": float(first), "recipient": second}
        return {"amount": float(second), "recipient": first}

    return None


def is_confirmation(text: str) -> bool:
    """Recognize lightweight confirmation replies used in follow-up flows."""
    normalized = text.strip().lower()
    return normalized in {"yes", "y", "yeah", "yep", "sure", "please", "ok", "okay", "confirm"}


def detect_ticket_type(text: str) -> str:
    """Map a free-text issue into a broad support-ticket category."""
    lowered = text.lower()
    if "loan" in lowered:
        return "Loan ticket"
    if "card" in lowered or "debit" in lowered or "credit" in lowered:
        return "Card issue ticket"
    if "checkbook" in lowered or "cheque" in lowered or "chequebook" in lowered:
        return "Checkbook request ticket"
    return "Help ticket"
