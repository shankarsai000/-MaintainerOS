"""Module C: Issue Classification pipeline (TF-IDF + Logistic Regression baseline & Optuna-tuned Classifier)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import optuna
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

from app.ml.data.preprocessor import build_model_text

optuna.logging.set_verbosity(optuna.logging.WARNING)


@dataclass
class ClassificationBundle:
    model_type: str
    pipeline: Pipeline
    classes: list[str]
    uncertainty_threshold: float
    metrics: dict[str, Any]
    hyperparameters: dict[str, Any]

    def predict_one(self, title: str, body: str, labels: list[str] | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        # Use title + body (+ optional label context only if non-training inference; keep consistent with training!)
        text = build_model_text(title, body, labels=None)
        probs = self.pipeline.predict_proba([text])[0]
        class_list = list(self.pipeline.classes_)
        prob_map = {str(c): round(float(p), 4) for c, p in zip(class_list, probs, strict=True)}
        best_idx = int(np.argmax(probs))
        best_label = str(class_list[best_idx])
        confidence = float(probs[best_idx])
        needs_review = confidence < self.uncertainty_threshold
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        return {
            "predicted_category": best_label,
            "confidence": round(confidence, 4),
            "needs_review": needs_review,
            "uncertainty_threshold": self.uncertainty_threshold,
            "class_probabilities": prob_map,
            "latency_ms": latency_ms,
        }


def _evaluate_predictions(
    y_true: list[str], y_pred: list[str], labels: list[str]
) -> dict[str, Any]:
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    macro_precision = float(precision_score(y_true, y_pred, average="macro", zero_division=0))
    macro_recall = float(recall_score(y_true, y_pred, average="macro", zero_division=0))
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()
    report = classification_report(y_true, y_pred, labels=labels, output_dict=True, zero_division=0)
    per_class = {
        lbl: {
            "precision": round(float(report[lbl]["precision"]), 4),
            "recall": round(float(report[lbl]["recall"]), 4),
            "f1": round(float(report[lbl]["f1-score"]), 4),
            "support": int(report[lbl]["support"]),
        }
        for lbl in labels
        if lbl in report
    }
    return {
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "macro_precision": round(macro_precision, 4),
        "macro_recall": round(macro_recall, 4),
        "confusion_matrix_labels": labels,
        "confusion_matrix": cm,
        "per_class": per_class,
    }


def _safe_stratified_split(
    texts: list[str],
    labels: list[str],
    *,
    random_seed: int,
) -> tuple[list[str], list[str], list[str], list[str]]:
    unique_labels = sorted(set(labels))
    min_class_count = min(labels.count(c) for c in unique_labels)
    val_count = max(1, int(round(len(labels) * 0.2)))
    can_stratify = min_class_count >= 2 and val_count >= len(unique_labels)
    return train_test_split(
        texts,
        labels,
        test_size=0.2,
        random_state=random_seed,
        stratify=labels if can_stratify else None,
    )


def train_tfidf_logreg_baseline(
    texts: list[str],
    labels: list[str],
    *,
    uncertainty_threshold: float = 0.45,
    random_seed: int = 42,
    max_features: int = 12000,
) -> ClassificationBundle:
    """Train baseline TF-IDF + Class-Balanced Logistic Regression classifier."""
    unique_labels = sorted(set(labels))
    x_train, x_val, y_train, y_val = _safe_stratified_split(
        texts, labels, random_seed=random_seed
    )

    pipeline = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2),
                    max_features=max_features,
                    sublinear_tf=True,
                    min_df=1,
                ),
            ),
            (
                "clf",
                LogisticRegression(
                    C=2.0,
                    class_weight="balanced",
                    max_iter=1000,
                    random_state=random_seed,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)
    val_preds = list(pipeline.predict(x_val))
    metrics = _evaluate_predictions(list(y_val), val_preds, unique_labels)

    # Refit on full corpus for production inference after honest validation metrics are recorded
    pipeline.fit(texts, labels)
    return ClassificationBundle(
        model_type="tfidf_logreg",
        pipeline=pipeline,
        classes=unique_labels,
        uncertainty_threshold=uncertainty_threshold,
        metrics=metrics,
        hyperparameters={"C": 2.0, "ngram_range": "(1, 2)", "max_features": max_features, "class_weight": "balanced"},
    )


def train_optuna_multiview_classifier(
    texts: list[str],
    labels: list[str],
    *,
    uncertainty_threshold: float = 0.45,
    n_trials: int = 12,
    random_seed: int = 42,
) -> ClassificationBundle:
    """
    Train Optuna-tuned Multi-View (Word + Char N-gram) Calibrated Linear/Logistic classifier
    with cross-validated macro-F1 optimization.
    """
    unique_labels = sorted(set(labels))
    x_train, x_val, y_train, y_val = _safe_stratified_split(
        texts, labels, random_seed=random_seed
    )

    def build_pipe(trial_params: dict[str, Any]) -> Pipeline:
        word_vec = TfidfVectorizer(
            ngram_range=(1, trial_params["word_ngram_max"]),
            max_features=trial_params["word_max_features"],
            sublinear_tf=True,
            min_df=1,
        )
        char_vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=trial_params["char_max_features"],
            sublinear_tf=True,
            min_df=1,
        )
        if trial_params["estimator"] == "sgd_calibrated":
            base_clf = SGDClassifier(
                loss="modified_huber",
                alpha=trial_params["alpha"],
                class_weight="balanced",
                max_iter=1500,
                random_state=random_seed,
            )
            cv_splits = max(2, min(3, min(y_train.count(c) for c in set(y_train))))
            clf: Any = CalibratedClassifierCV(base_clf, cv=cv_splits, method="sigmoid")
        else:
            clf = LogisticRegression(
                C=trial_params["logreg_c"],
                class_weight="balanced",
                max_iter=1200,
                random_state=random_seed,
            )
        return Pipeline(
            [
                ("features", FeatureUnion([("word", word_vec), ("char", char_vec)])),
                ("clf", clf),
            ]
        )

    cv_folds = max(2, min(3, min(y_train.count(c) for c in set(y_train))))
    x_arr = np.array(x_train, dtype=object)
    y_arr = np.array(y_train, dtype=object)

    def objective(trial: optuna.Trial) -> float:
        params = {
            "estimator": trial.suggest_categorical("estimator", ["logreg", "sgd_calibrated"]),
            "word_ngram_max": trial.suggest_int("word_ngram_max", 1, 2),
            "word_max_features": trial.suggest_int("word_max_features", 6000, 15000, step=3000),
            "char_max_features": trial.suggest_int("char_max_features", 4000, 10000, step=3000),
            "logreg_c": trial.suggest_float("logreg_c", 0.5, 6.0, log=True),
            "alpha": trial.suggest_float("alpha", 1e-5, 1e-3, log=True),
        }
        skf = StratifiedKFold(n_splits=cv_folds, shuffle=True, random_state=random_seed)
        scores: list[float] = []
        for tr_idx, va_idx in skf.split(x_arr, y_arr):
            pipe = build_pipe(params)
            pipe.fit(x_arr[tr_idx].tolist(), y_arr[tr_idx].tolist())
            preds = pipe.predict(x_arr[va_idx].tolist())
            scores.append(float(f1_score(y_arr[va_idx].tolist(), preds, average="macro", zero_division=0)))
        return float(np.mean(scores))

    sampler = optuna.samplers.TPESampler(seed=random_seed)
    study = optuna.create_study(direction="maximize", sampler=sampler)
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)

    best_params = dict(study.best_params)
    best_pipe = build_pipe(best_params)
    best_pipe.fit(x_train, y_train)
    val_preds = list(best_pipe.predict(x_val))
    metrics = _evaluate_predictions(list(y_val), val_preds, unique_labels)
    metrics["optuna_cv_macro_f1"] = round(float(study.best_value), 4)

    # Final fit on full dataset
    best_pipe.fit(texts, labels)
    return ClassificationBundle(
        model_type="multiview_optuna_classifier",
        pipeline=best_pipe,
        classes=unique_labels,
        uncertainty_threshold=uncertainty_threshold,
        metrics=metrics,
        hyperparameters=best_params,
    )
