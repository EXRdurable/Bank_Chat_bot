import re
from collections import defaultdict
from difflib import SequenceMatcher

from app.core.config import TRANSFER_ENTITY_MODEL_NAME, TRANSFER_ENTITY_MODEL_ONLY

try:
    import torch
    from transformers import AutoModelForTokenClassification, AutoTokenizer
except ImportError:
    torch = None
    AutoModelForTokenClassification = None
    AutoTokenizer = None


ACCOUNT_HINT_PATTERN = re.compile(r'\b\d{8,20}\b')
AMOUNT_HINT_PATTERN = re.compile(
    r'(?i)(?:(?:nrs?|rs\.?)\s*)?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*(k|m|mn|mln|million|thousand|lakh|lac)?\s*(?:nrs?|rs\.?)?'
)
RECIPIENT_FILLER_PATTERN = re.compile(
    r'(?i)\b(?:send|transfer|pay|to|account|a/c|acc(?:ount)?|number|no|please|pls|plz|kindly|using|use|with|via|for|my|this|beneficiary)\b'
)
PUNCTUATION_PATTERN = re.compile(r'[^a-zA-Z0-9\s._-]+')
REQUEST_PREFIX_PATTERN = re.compile(
    r'(?i)^(?:(?:can|could|would|will)\s+you\s+|i\s+(?:want|need|wanna)\s+(?:to\s+)?|i(?:\s+would)?\s+like\s+to\s+)+'
)
ACTION_HINTS = {'send', 'transfer', 'pay'}

AMOUNT_SUFFIXES = {
    'k': 1_000,
    'thousand': 1_000,
    'lakh': 100_000,
    'lac': 100_000,
    'm': 1_000_000,
    'mn': 1_000_000,
    'mln': 1_000_000,
    'million': 1_000_000,
}


class TransferEntityService:
    _tokenizer = None
    _model = None
    _status = None

    @classmethod
    def _status_payload(cls, mode: str, working: bool, detail: str) -> dict:
        return {
            'mode': mode,
            'working': working,
            'model_name': TRANSFER_ENTITY_MODEL_NAME,
            'model_only': TRANSFER_ENTITY_MODEL_ONLY,
            'detail': detail,
        }

    def _strip_request_prefix(self, value: str) -> str:
        candidate = value
        while True:
            stripped = REQUEST_PREFIX_PATTERN.sub('', candidate).strip()
            if stripped == candidate:
                return stripped
            candidate = stripped

    def _ensure_initialized(self) -> None:
        if TransferEntityService._status is not None:
            return
        self._initialize()

    @classmethod
    def _initialize(cls) -> None:
        if torch is None or AutoTokenizer is None or AutoModelForTokenClassification is None:
            cls._status = cls._status_payload(
                mode='regex_fallback',
                working=False,
                detail='torch and transformers are required for transfer entity extraction.',
            )
            return

        try:
            cls._tokenizer = AutoTokenizer.from_pretrained(TRANSFER_ENTITY_MODEL_NAME)
            cls._model = AutoModelForTokenClassification.from_pretrained(TRANSFER_ENTITY_MODEL_NAME)
            cls._model.eval()
            cls._status = cls._status_payload(
                mode='transactor_aiba',
                working=True,
                detail=f'Loaded {TRANSFER_ENTITY_MODEL_NAME} for transfer slot extraction.',
            )
        except Exception as exc:
            cls._tokenizer = None
            cls._model = None
            cls._status = cls._status_payload(
                mode='regex_fallback',
                working=False,
                detail=f'Could not load {TRANSFER_ENTITY_MODEL_NAME}: {exc}',
            )

    def warm_up(self) -> dict:
        self._ensure_initialized()
        return self.get_status()

    def _model_extract(self, text: str) -> dict[str, list[str]]:
        if not text or not self._tokenizer or not self._model or not torch:
            return {}

        encoded = self._tokenizer(
            text,
            return_tensors='pt',
            truncation=True,
            max_length=128,
            return_offsets_mapping=True,
        )
        offsets = encoded.pop('offset_mapping')[0].tolist()

        with torch.no_grad():
            logits = self._model(**encoded).logits

        predictions = torch.argmax(logits, dim=-1)[0].tolist()
        entities: dict[str, list[str]] = defaultdict(list)
        current_label = None
        current_start = None
        current_end = None

        def flush_current() -> None:
            nonlocal current_label, current_start, current_end
            if current_label is None or current_start is None or current_end is None:
                current_label = None
                current_start = None
                current_end = None
                return
            snippet = text[current_start:current_end].strip()
            if snippet:
                entities[current_label].append(snippet)
            current_label = None
            current_start = None
            current_end = None

        for (start, end), prediction in zip(offsets, predictions):
            if start == end == 0:
                flush_current()
                continue

            label = str(self._model.config.id2label[int(prediction)])
            if label.startswith('B-'):
                flush_current()
                current_label = label[2:]
                current_start = start
                current_end = end
                continue
            if label.startswith('I-') and current_label == label[2:]:
                current_end = end
                continue
            flush_current()

        flush_current()
        return dict(entities)

    def _pick_first(self, values: list[str] | None) -> str | None:
        if not values:
            return None
        for value in values:
            normalized = value.strip()
            if normalized:
                return normalized
        return None

    def _normalize_currency(self, value: str | None) -> str | None:
        if not value:
            return None
        currency = value.strip().upper().replace('.', '')
        return {'RS': 'NRS', 'NPR': 'NRS'}.get(currency, currency)

    def _normalize_account_number(self, value: str | None) -> str | None:
        if not value:
            return None
        digits = re.sub(r'\D', '', value)
        return digits if 8 <= len(digits) <= 20 else None

    def _find_account_hint(self, text: str) -> str | None:
        match = ACCOUNT_HINT_PATTERN.search(text)
        return match.group(0) if match else None

    def _parse_amount_value(self, amount_text: str | None) -> float | None:
        if not amount_text:
            return None
        cleaned = amount_text.lower()
        cleaned = cleaned.replace('nrs', '').replace('rs.', '').replace('rs', '')
        cleaned = cleaned.replace(',', '')
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        number_match = re.search(r'(\d+(?:\.\d+)?)\s*(k|m|mn|mln|million|thousand|lakh|lac)?', cleaned)
        if not number_match:
            return None
        try:
            base_value = float(number_match.group(1))
            suffix = number_match.group(2)
            multiplier = AMOUNT_SUFFIXES.get(suffix, 1) if suffix else 1
            return base_value * multiplier
        except ValueError:
            return None

    def _find_amount_hint(self, text: str) -> str | None:
        for match in AMOUNT_HINT_PATTERN.finditer(text):
            candidate = match.group(0).strip()
            digits = re.sub(r'\D', '', candidate)
            has_currency_hint = bool(re.search(r'(?i)\b(?:nrs?|rs\.?|k|m|mn|mln|million|thousand|lakh|lac)\b', candidate))
            if len(digits) >= 8 and not has_currency_hint:
                continue
            return candidate
        return None

    def _clean_recipient_name(self, value: str | None) -> str | None:
        if not value:
            return None
        compact = PUNCTUATION_PATTERN.sub(' ', value)
        compact = RECIPIENT_FILLER_PATTERN.sub(' ', compact)
        compact = self._strip_request_prefix(compact)
        compact = re.sub(r'\s+', ' ', compact).strip(' .,-_')
        if not compact or compact.isdigit():
            return None
        return compact

    def _heuristic_recipient_name(self, text: str, account_number: str | None, amount_text: str | None) -> str | None:
        candidate = text
        if account_number:
            candidate = re.sub(re.escape(account_number), ' ', candidate)
        if amount_text:
            candidate = re.sub(re.escape(amount_text), ' ', candidate, flags=re.IGNORECASE)
        candidate = AMOUNT_HINT_PATTERN.sub(' ', candidate)
        candidate = RECIPIENT_FILLER_PATTERN.sub(' ', candidate)
        candidate = PUNCTUATION_PATTERN.sub(' ', candidate)
        candidate = self._strip_request_prefix(candidate)
        filtered_tokens = []
        for token in candidate.split():
            normalized = token.lower()
            if any(SequenceMatcher(None, normalized, action).ratio() >= 0.72 for action in ACTION_HINTS):
                continue
            filtered_tokens.append(token)
        candidate = ' '.join(filtered_tokens)
        candidate = re.sub(r'\s+', ' ', candidate).strip(' .,-_')
        if not candidate or candidate.isdigit():
            return None
        return candidate

    def extract(self, text: str) -> dict:
        self._ensure_initialized()
        extractor_status = self.get_status()

        message = re.sub(r'\s+', ' ', text.strip())
        model_entities = self._model_extract(message)

        model_amount_text = self._pick_first(model_entities.get('amount'))
        amount_text = model_amount_text
        if amount_text is None and not TRANSFER_ENTITY_MODEL_ONLY:
            amount_text = self._find_amount_hint(message)

        model_account_number = self._normalize_account_number(self._pick_first(model_entities.get('receiver_hr')))
        account_number = model_account_number
        if account_number is None and not TRANSFER_ENTITY_MODEL_ONLY:
            account_number = self._normalize_account_number(self._find_account_hint(message))

        model_recipient_name = self._clean_recipient_name(self._pick_first(model_entities.get('receiver_name')))
        recipient_name = model_recipient_name
        if recipient_name is None and not TRANSFER_ENTITY_MODEL_ONLY:
            recipient_name = self._heuristic_recipient_name(message, account_number, amount_text)

        model_currency = self._normalize_currency(self._pick_first(model_entities.get('currency')))

        slot_sources = {
            'amount': 'model' if model_amount_text else ('regex' if amount_text else None),
            'account_number': 'model' if model_account_number else ('regex' if account_number else None),
            'recipient_name': 'model' if model_recipient_name else ('heuristic' if recipient_name else None),
            'currency': 'model' if model_currency else None,
        }

        return {
            'amount': self._parse_amount_value(amount_text),
            'amount_text': amount_text,
            'recipient_name': recipient_name,
            'account_number': account_number,
            'currency': model_currency,
            'raw_entities': model_entities,
            'slot_sources': slot_sources,
            'extractor_status': extractor_status,
        }

    def get_status(self) -> dict:
        return dict(self._status or self._status_payload(
            mode='not_initialized',
            working=False,
            detail=f'{TRANSFER_ENTITY_MODEL_NAME} will load on the first transfer request.',
        ))
