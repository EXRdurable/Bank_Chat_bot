import re


try:
    from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
    from presidio_anonymizer import AnonymizerEngine
    from presidio_anonymizer.entities import OperatorConfig
except ImportError:
    AnalyzerEngine = None
    Pattern = None
    PatternRecognizer = None
    AnonymizerEngine = None
    OperatorConfig = None


PIN_ONLY_PATTERN = re.compile(r'^\d{4}$')
PIN_PATTERN = re.compile(r'\b\d{4}\b')
EMAIL_PATTERN = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
NUMBER_PATTERN = re.compile(r'\b\d{10,16}\b')
SUPPORTED_PRESIDIO_ENTITIES = {'PIN_CODE', 'EMAIL_ADDRESS', 'PHONE_NUMBER'}


class PresidioService:
    _analyzer = None
    _anonymizer = None
    _status = None

    def __init__(self) -> None:
        if PresidioService._status is None:
            self._initialize()

    @classmethod
    def _initialize(cls) -> None:
        if (
            AnalyzerEngine is None
            or PatternRecognizer is None
            or Pattern is None
            or AnonymizerEngine is None
            or OperatorConfig is None
        ):
            cls._status = {
                'mode': 'regex_fallback',
                'working': False,
                'detail': 'Microsoft Presidio packages are not installed.',
            }
            return

        try:
            cls._analyzer = AnalyzerEngine()
            cls._anonymizer = AnonymizerEngine()
            cls._analyzer.registry.add_recognizer(
                PatternRecognizer(
                    supported_entity='PIN_CODE',
                    patterns=[
                        Pattern(
                            name='four_digit_pin',
                            regex=r'\b\d{4}\b',
                            score=1.0,
                        ),
                    ],
                )
            )
            cls._status = {
                'mode': 'microsoft_presidio',
                'working': True,
                'detail': 'Microsoft Presidio is active with a custom PIN_CODE recognizer for 4-digit PINs.',
            }
        except Exception as exc:
            cls._analyzer = None
            cls._anonymizer = None
            cls._status = {
                'mode': 'regex_fallback',
                'working': False,
                'detail': f'Microsoft Presidio could not start: {exc}',
            }

    def _regex_redact(self, text: str) -> str:
        redacted = EMAIL_PATTERN.sub('[REDACTED_EMAIL]', text)
        redacted = NUMBER_PATTERN.sub('[REDACTED_NUMBER]', redacted)
        redacted = PIN_PATTERN.sub('[REDACTED_PIN]', redacted)
        return redacted

    def redact(self, text: str) -> str:
        stripped = text.strip()
        if PIN_ONLY_PATTERN.fullmatch(stripped):
            return '[REDACTED_PIN]'

        if self._analyzer and self._anonymizer:
            results = [
                result
                for result in self._analyzer.analyze(text=text, language='en')
                if result.entity_type in SUPPORTED_PRESIDIO_ENTITIES
            ]
            if results:
                text = self._anonymizer.anonymize(
                    text=text,
                    analyzer_results=results,
                    operators={
                        'PIN_CODE': OperatorConfig('replace', {'new_value': '[REDACTED_PIN]'}),
                        'EMAIL_ADDRESS': OperatorConfig('replace', {'new_value': '[REDACTED_EMAIL]'}),
                        'PHONE_NUMBER': OperatorConfig('replace', {'new_value': '[REDACTED_NUMBER]'}),
                    },
                ).text

        return self._regex_redact(text)

    def get_status(self) -> dict:
        return dict(self._status or {
            'mode': 'regex_fallback',
            'working': False,
            'detail': 'Microsoft Presidio status is unavailable.',
        })
