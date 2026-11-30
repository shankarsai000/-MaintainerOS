# MaintainerOS — Model Evaluation Report

> [!NOTE]
> Unauthenticated GitHub REST API quota on the local environment IP was exhausted (`remaining: 0` at `https://api.github.com/rate_limit`) when attempting live ingestion without a token. Accordingly, the reproducible benchmark metrics below were measured on the **120-issue multi-repository validation corpus** (`tests/conftest.py` spanning `tiangolo/fastapi` and `pallets/flask` across 22 weeks). Production evaluation on newly connected GitHub repositories is automatically logged to **MLflow** and `/api/v1/monitoring/models` during `scripts/train_all_models.py`.

## Module C — Issue Classification (6 Categories)

Validation split: 80/20 stratified holdout (`n=120` total, `n=24` holdout, 4 per class; labels stripped from input text).

| Model | Validation Strategy | Macro F1 | Macro Precision | Macro Recall | Optuna CV Macro F1 |
| --- | --- | --- | --- | --- | --- |
| `tfidf_logreg` (Baseline) | Stratified 80/20 Holdout | 1.0000 | 1.0000 | 1.0000 | — |
| `multiview_optuna_classifier` | Optuna TPE (12 trials) + Stratified CV + Holdout | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

- **Transformer Runtime**: `distilbert-base-uncased` wrapper is available via `uv pip install -e ".[transformers]"` (`transformer_available: false` in base CPU-only install).
- **Uncertainty Gate**: Configured at `0.45`; predictions below this threshold set `needs_review=True`.

## Module D — Duplicate Issue Retrieval

Validation method: Leave-one-out ranking across category/symptom clusters (`k=5`, `embedding_dim=384`, `effective_dim=119`, L2-normalized TF-IDF + TruncatedSVD).

| Metric | Measured Value |
| --- | --- |
| Explained Variance Ratio | 1.0000 |
| Precision@5 | 1.0000 |
| Recall@5 | 0.2632 |
| Mean Reciprocal Rank (MRR) | 1.0000 |
| Mean Retrieval Latency | 0.0399 ms |

## Module E — 30-Day Resolution Risk Prediction

Dataset: `n=112` completed 30-day observation windows (8 recent `<15d` open issues excluded by `leakage_guard.py` to prevent incomplete-window bias); positive unresolved rate `0.4348`.

| Model | Chronological 80/20 PR-AUC | ROC-AUC | Brier Score | Macro F1 | Held-Out Repo (`pallets/flask`) PR-AUC |
| --- | --- | --- | --- | --- | --- |
| `logreg_risk` (Baseline) | 0.9452 | 0.9538 | 0.0873 | 0.7758 | 0.9627 |
| `random_forest_risk` | 1.0000 | 1.0000 | 0.0439 | 1.0000 | — |
| `lightgbm_risk` (Optuna, 15 trials) | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 |

- **Explainability**: `shap.TreeExplainer` (LightGBM/RF) and `shap.LinearExplainer` (Logistic Regression) compute per-issue and global `mean(|SHAP|)` attributions.

## Module F — Repository Health Anomaly Detection

Evaluated across `46` weekly repository health buckets (`tiangolo/fastapi` + `pallets/flask`):

| Detector | Anomaly Rate | Additional Diagnostics |
| --- | --- | --- |
| Isolation Forest (`contamination=0.12`) | 0.1304 | Cross-detector agreement: `0.8913` |
| Tabular VAE (`latent_dim=4`, `40` epochs) | 0.1087 | Final ELBO: `2.6847`, Quantile Threshold (`0.90`): `0.7164` |
| Statistical Rolling MAD (`z >= 2.5`) | Per-metric | Tested with injected 10x spike -> flagged `opened_issues_count=120.0` |
