"""
Train and save the bank intent model bundle from ml/bank_intent_dataset.csv.

Outputs ml/bank_intent_model.pkl using the combined char+word TF-IDF format
that the backend runtime can load directly.
"""

import csv
import pickle
from pathlib import Path

import numpy as np
import scipy
from scipy.sparse import hstack
from sklearn import __version__ as sklearn_version
from sklearn.metrics import accuracy_score
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.preprocessing import LabelEncoder


ROOT = Path(__file__).resolve().parent
DATASET_PATH = ROOT / "bank_intent_dataset.csv"
MODEL_PATH = ROOT / "bank_intent_model.pkl"


def load_dataset(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    texts = [(row.get("text") or "").strip() for row in rows]
    labels = [(row.get("label") or "").strip() for row in rows]
    parent_labels = [(row.get("parent_label") or "").strip() for row in rows]
    filtered = [
        (text, label, parent_label)
        for text, label, parent_label in zip(texts, labels, parent_labels)
        if text and label and parent_label
    ]
    if not filtered:
        raise ValueError(f"No valid training rows found in {path}.")
    texts, labels, parent_labels = zip(*filtered)
    return texts, labels, parent_labels


def train():
    texts, labels, parent_labels = load_dataset(DATASET_PATH)

    le_fine = LabelEncoder().fit(labels)
    le_parent = LabelEncoder().fit(parent_labels)

    y_fine = le_fine.transform(labels)
    y_parent = le_parent.transform(parent_labels)

    X_train, X_test, y_train_f, y_test_f, y_train_p, y_test_p = train_test_split(
        texts,
        y_fine,
        y_parent,
        test_size=0.15,
        random_state=42,
        stratify=y_fine,
    )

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

    X_train_char = tfidf_char.fit_transform(X_train)
    X_test_char = tfidf_char.transform(X_test)
    X_train_word = tfidf_word.fit_transform(X_train)
    X_test_word = tfidf_word.transform(X_test)

    X_train_combined = hstack([X_train_char, X_train_word])
    X_test_combined = hstack([X_test_char, X_test_word])

    clf_fine = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)
    clf_parent = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)

    clf_fine.fit(X_train_combined, y_train_f)
    clf_parent.fit(X_train_combined, y_train_p)

    y_pred_fine = clf_fine.predict(X_test_combined)
    y_pred_parent = clf_parent.predict(X_test_combined)

    acc_fine = accuracy_score(y_test_f, y_pred_fine)
    acc_parent = accuracy_score(y_test_p, y_pred_parent)

    tfidf_char_final = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 5),
        max_features=80_000,
        sublinear_tf=True,
        min_df=2,
    )
    tfidf_word_final = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 3),
        max_features=60_000,
        sublinear_tf=True,
        min_df=2,
    )
    X_all_char = tfidf_char_final.fit_transform(texts)
    X_all_word = tfidf_word_final.fit_transform(texts)
    X_all = hstack([X_all_char, X_all_word])

    cv_clf = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)
    cv_scores = cross_val_score(cv_clf, X_all, y_fine, cv=5, scoring="accuracy", n_jobs=-1)

    clf_fine_final = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)
    clf_parent_final = LogisticRegression(C=5.0, max_iter=1000, solver="lbfgs", random_state=42)
    clf_fine_final.fit(X_all, y_fine)
    clf_parent_final.fit(X_all, y_parent)

    model_bundle = {
        "bundle_format": "combined_tfidf_v2",
        "sklearn_version": sklearn_version,
        "scipy_version": scipy.__version__,
        "tfidf_char": tfidf_char_final,
        "tfidf_word": tfidf_word_final,
        "clf_fine": clf_fine_final,
        "clf_parent": clf_parent_final,
        "le_fine": le_fine,
        "le_parent": le_parent,
        "fine_labels": list(le_fine.classes_),
        "parent_labels": list(le_parent.classes_),
        "accuracy_fine": float(acc_fine),
        "accuracy_parent": float(acc_parent),
        "cv_mean": float(np.mean(cv_scores)),
        "cv_std": float(np.std(cv_scores)),
        "num_samples": len(texts),
    }

    with MODEL_PATH.open("wb") as f:
        pickle.dump(model_bundle, f, protocol=pickle.HIGHEST_PROTOCOL)

    return model_bundle


if __name__ == "__main__":
    bundle = train()
    print("Saved model:", MODEL_PATH)
    print(
        "Accuracy fine:",
        bundle["accuracy_fine"],
        "parent:",
        bundle["accuracy_parent"],
        "cv mean:",
        bundle["cv_mean"],
    )
    print("Built with scikit-learn:", bundle["sklearn_version"], "scipy:", bundle["scipy_version"])
