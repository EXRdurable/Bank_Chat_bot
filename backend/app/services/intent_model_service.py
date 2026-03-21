import pickle

from scipy.sparse import hstack

from app.core.config import INTENT_MODEL_PATH


PARENT_INTENT_MAP = {
    'balance_check': 'balance_check',
    'transaction_send': 'transaction_send',
    'transaction_history': 'transaction_history',
    'policy_questions': 'policy_queries',
    'help_services': 'help_general',
    'ticket_generation': 'ticket_generation',
}


class IntentModelService:
    def __init__(self) -> None:
        self.bundle = self._load_bundle()

    def _load_bundle(self) -> dict:
        with open(INTENT_MODEL_PATH, 'rb') as file_obj:
            return pickle.load(file_obj)

    def predict(self, text: str) -> dict:
        tfidf_char = self.bundle['tfidf_char']
        tfidf_word = self.bundle['tfidf_word']
        clf_fine = self.bundle['clf_fine']
        clf_parent = self.bundle['clf_parent']
        le_fine = self.bundle['le_fine']
        le_parent = self.bundle['le_parent']

        x_char = tfidf_char.transform([text])
        x_word = tfidf_word.transform([text])
        features = hstack([x_char, x_word])

        fine_label = str(le_fine.inverse_transform(clf_fine.predict(features))[0])
        parent_label = str(le_parent.inverse_transform(clf_parent.predict(features))[0])
        parent_probabilities = clf_parent.predict_proba(features)[0]
        confidence = float(parent_probabilities.max())

        return {
            'fine_label': fine_label,
            'parent_label': parent_label,
            'intent': PARENT_INTENT_MAP.get(parent_label, 'fallback'),
            'confidence': confidence,
        }
