"""Module E: Resolution-Risk prediction models (Logistic Regression, Random Forest, Optuna LightGBM)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.explainability.shap_explainer import (
    compute_global_shap_importance,
    compute_shap_explanation,
)
from app.ml.features.schema import RISK_FEATURE_NAMES

optuna.logging.set_verbosity(optuna.logging.WARNING)


@dataclass
class RiskModelBundle:
    model_type: str
    model: Any
    feature_names: list[str]
    horizon_days: int
    high_risk_threshold: float
    medium_risk_threshold: float
    background_sample: pd.DataFrame
    global_importance: list[dict[str, Any]]
    metrics: dict[str, Any]
    hyperparameters: dict[str, Any]

    def predict_one(self, feature_dict: dict[str, float]) -> dict[str, Any]:
        t0 = time.perf_counter()
        row = pd.DataFrame([[feature_dict[name] for name in self.feature_names]], columns=self.feature_names)
        prob = float(self.model.predict_proba(row)[0][1])

        if prob >= self.high_risk_threshold:
            risk_level = "high"
        elif prob >= self.medium_risk_threshold:
            risk_level = "medium"
        else:
            risk_level = "low"

        explanation = compute_shap_explanation(
            self.model,
            self.model_type,
            row,
            background_df=self.background_sample,
        )
        explanation["global_top_features"] = self.global_importance
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        return {
            "horizon_days": self.horizon_days,
            "unresolved_probability": round(prob, 4),
            "risk_level": risk_level,
            "risk_threshold": self.high_risk_threshold,
            "predicted_unresolved": prob >= self.high_risk_threshold,
            "explanation": explanation,
            "latency_ms": latency_ms,
        }


def _compute_binary_metrics(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    y_pred = (y_prob >= threshold).astype(int)
    pr_auc = float(average_precision_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.0
    roc_auc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) > 1 else 0.5
    brier = float(brier_score_loss(y_true, y_prob))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    pos_precision = float(precision_score(y_true, y_pred, pos_label=1, zero_division=0))
    pos_recall = float(recall_score(y_true, y_pred, pos_label=1, zero_division=0))

    # Calibration bins
    prob_true, prob_pred = calibration_curve(y_true, y_prob, n_bins=min(5, max(2, len(y_true) // 10)), strategy="quantile")
    cal_bins = [
        {"mean_predicted": round(float(mp), 4), "fraction_positive": round(float(fp), 4)}
        for mp, fp in zip(prob_pred, prob_true, strict=True)
    ]

    return {
        "pr_auc": round(pr_auc, 4),
        "roc_auc": round(roc_auc, 4),
        "brier_score": round(brier, 4),
        "macro_f1": round(macro_f1, 4),
        "unresolved_precision": round(pos_precision, 4),
        "unresolved_recall": round(pos_recall, 4),
        "positive_rate": round(float(np.mean(y_true)), 4),
        "calibration_bins": cal_bins,
    }


def split_time_and_repo_aware(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame | None]:
    """
    Create both:
      1) Time-aware chronological split (oldest 80% train, newest 20% test)
      2) Held-out repository validation split (if >= 2 repositories exist)
    """
    ordered = df.copy()
    ordered["github_created_at"] = pd.to_datetime(ordered["github_created_at"], utc=True)
    ordered = ordered.sort_values("github_created_at").reset_index(drop=True)
    split_idx = max(1, int(len(ordered) * 0.8))
    train_df = ordered.iloc[:split_idx].copy()
    time_val_df = ordered.iloc[split_idx:].copy()

    held_out_repo_df: pd.DataFrame | None = None
    repos = ordered["repository_full_name"].unique().tolist()
    if len(repos) >= 2:
        # Hold out the repository with median count so train still has diverse data
        counts = ordered["repository_full_name"].value_counts()
        held_out_repo = counts.index[-1]
        candidate_val = ordered[ordered["repository_full_name"] == held_out_repo].copy()
        if len(candidate_val) >= 10 and candidate_val["target_unresolved"].nunique() > 1:
            held_out_repo_df = candidate_val

    return train_df, time_val_df, held_out_repo_df


def train_risk_models(
    df: pd.DataFrame,
    *,
    horizon_days: int = 30,
    high_risk_threshold: float = 0.65,
    medium_risk_threshold: float = 0.40,
    optuna_trials: int = 15,
    random_seed: int = 42,
) -> dict[str, RiskModelBundle]:
    """
    Train and evaluate:
      1) Logistic Regression baseline
      2) Random Forest
      3) Optuna-tuned LightGBM classifier
    """
    train_df, time_val_df, held_out_repo_df = split_time_and_repo_aware(df)
    x_train = train_df[RISK_FEATURE_NAMES].astype(float)
    y_train = train_df["target_unresolved"].astype(int).values
    x_time_val = time_val_df[RISK_FEATURE_NAMES].astype(float)
    y_time_val = time_val_df["target_unresolved"].astype(int).values
    x_full = df[RISK_FEATURE_NAMES].astype(float)
    y_full = df["target_unresolved"].astype(int).values

    bg_sample = x_full.iloc[: min(100, len(x_full))].copy()
    bundles: dict[str, RiskModelBundle] = {}

    # 1. Logistic Regression Baseline
    lr_pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(class_weight="balanced", max_iter=1000, random_state=random_seed)),
        ]
    )
    lr_pipe.fit(x_train, y_train)
    lr_probs = lr_pipe.predict_proba(x_time_val)[:, 1]
    lr_metrics = _compute_binary_metrics(y_time_val, lr_probs)
    if held_out_repo_df is not None:
        lr_repo_train = df[df["repository_full_name"] != held_out_repo_df["repository_full_name"].iloc[0]]
        lr_repo_pipe = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(class_weight="balanced", max_iter=1000, random_state=random_seed)),
            ]
        )
        lr_repo_pipe.fit(lr_repo_train[RISK_FEATURE_NAMES], lr_repo_train["target_unresolved"])
        repo_probs = lr_repo_pipe.predict_proba(held_out_repo_df[RISK_FEATURE_NAMES])[:, 1]
        lr_metrics["held_out_repo_pr_auc"] = _compute_binary_metrics(
            held_out_repo_df["target_unresolved"].values, repo_probs
        )["pr_auc"]

    lr_pipe.fit(x_full, y_full)
    bundles["logreg_risk"] = RiskModelBundle(
        model_type="logreg_risk",
        model=lr_pipe,
        feature_names=list(RISK_FEATURE_NAMES),
        horizon_days=horizon_days,
        high_risk_threshold=high_risk_threshold,
        medium_risk_threshold=medium_risk_threshold,
        background_sample=bg_sample,
        global_importance=compute_global_shap_importance(lr_pipe, "logreg_risk", x_full),
        metrics=lr_metrics,
        hyperparameters={"class_weight": "balanced", "max_iter": 1000},
    )

    # 2. Random Forest
    rf = RandomForestClassifier(
        n_estimators=160,
        max_depth=8,
        min_samples_leaf=3,
        class_weight="balanced",
        random_state=random_seed,
        n_jobs=1,
    )
    rf.fit(x_train, y_train)
    rf_probs = rf.predict_proba(x_time_val)[:, 1]
    rf_metrics = _compute_binary_metrics(y_time_val, rf_probs)
    rf.fit(x_full, y_full)
    bundles["random_forest_risk"] = RiskModelBundle(
        model_type="random_forest_risk",
        model=rf,
        feature_names=list(RISK_FEATURE_NAMES),
        horizon_days=horizon_days,
        high_risk_threshold=high_risk_threshold,
        medium_risk_threshold=medium_risk_threshold,
        background_sample=bg_sample,
        global_importance=compute_global_shap_importance(rf, "random_forest_risk", x_full),
        metrics=rf_metrics,
        hyperparameters={"n_estimators": 160, "max_depth": 8, "min_samples_leaf": 3},
    )

    # 3. Optuna-tuned LightGBM
    def objective(trial: optuna.Trial) -> float:
        params: dict[str, Any] = {
            "n_estimators": trial.suggest_int("n_estimators", 50, 200),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.2, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 8, 31),
            "max_depth": trial.suggest_int("max_depth", 3, 7),
            "min_child_samples": trial.suggest_int("min_child_samples", 3, 20),
            "subsample": trial.suggest_float("subsample", 0.7, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.7, 1.0),
            "class_weight": "balanced",
            "random_state": random_seed,
            "verbose": -1,
            "n_jobs": 1,
        }
        clf = lgb.LGBMClassifier(**params)
        clf.fit(x_train, y_train)
        probs = np.asarray(clf.predict_proba(x_time_val))[:, 1]
        if len(np.unique(y_time_val)) > 1:
            return float(average_precision_score(y_time_val, probs))
        return 0.5

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=random_seed))
    study.optimize(objective, n_trials=optuna_trials, show_progress_bar=False)

    best_lgb_params: dict[str, Any] = {
        **study.best_params,
        "class_weight": "balanced",
        "random_state": random_seed,
        "verbose": -1,
        "n_jobs": 1,
    }
    lgbm = lgb.LGBMClassifier(**best_lgb_params)
    lgbm.fit(x_train, y_train)
    lgb_probs = np.asarray(lgbm.predict_proba(x_time_val))[:, 1]
    lgb_metrics = _compute_binary_metrics(y_time_val, lgb_probs)
    lgb_metrics["optuna_best_pr_auc"] = round(float(study.best_value), 4)

    if held_out_repo_df is not None:
        held_repo = held_out_repo_df["repository_full_name"].iloc[0]
        repo_train = df[df["repository_full_name"] != held_repo]
        if len(repo_train) >= 15 and repo_train["target_unresolved"].nunique() > 1:
            lgb_repo = lgb.LGBMClassifier(**best_lgb_params)
            lgb_repo.fit(repo_train[RISK_FEATURE_NAMES].astype(float), repo_train["target_unresolved"].astype(int))
            repo_probs = np.asarray(lgb_repo.predict_proba(held_out_repo_df[RISK_FEATURE_NAMES].astype(float)))[:, 1]
            lgb_metrics["held_out_repo_pr_auc"] = _compute_binary_metrics(
                held_out_repo_df["target_unresolved"].astype(int).values, repo_probs
            )["pr_auc"]
            lgb_metrics["held_out_repo_name"] = held_repo

    lgbm.fit(x_full, y_full)
    bundles["lightgbm_risk"] = RiskModelBundle(
        model_type="lightgbm_risk",
        model=lgbm,
        feature_names=list(RISK_FEATURE_NAMES),
        horizon_days=horizon_days,
        high_risk_threshold=high_risk_threshold,
        medium_risk_threshold=medium_risk_threshold,
        background_sample=bg_sample,
        global_importance=compute_global_shap_importance(lgbm, "lightgbm_risk", x_full),
        metrics=lgb_metrics,
        hyperparameters=best_lgb_params,
    )

    return bundles
