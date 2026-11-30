# MaintainerOS — Model Cards

## 1. Issue Classifier (`issue_classifier`)
- **Model Families**: Baseline `tfidf_logreg` (TF-IDF + class-balanced Logistic Regression) and Optuna-tuned `multiview_optuna_classifier` (Word + Character N-Gram FeatureUnion + Logistic Regression / Calibrated SGD). Optional `distilbert-base-uncased` wrapper available via `.[transformers]`.
- **Categories**: `Bug`, `Feature Request`, `Documentation`, `Question`, `Support`, `Other` (configurable via `app/ml/config.yaml`).
- **Confidence & Uncertainty**: Predictions with `max(P(y)) < 0.45` automatically set `needs_review=True` for human triage.
- **Training Input**: Normalized `title` and `body` only (labels are stripped from inputs to prevent leakage).

## 2. Duplicate Issue Embedder (`duplicate_embedder`)
- **Model Family**: L2-normalized TF-IDF + TruncatedSVD (`384`-dim vector space; SentenceTransformer `all-MiniLM-L6-v2` supported via `.[transformers]`).
- **Similarity Measure**: Exact cosine similarity on unit-normalized vectors stored in `issue_embeddings` (`pgvector` on Postgres).
- **Governance**: Returns top-$K$ historical candidates with similarity scores and explicit disclaimer that similarity is not proof of duplication.

## 3. Resolution Risk Predictor (`resolution_risk`)
- **Model Families**: `logreg_risk` (baseline), `random_forest_risk`, and Optuna-tuned `lightgbm_risk`.
- **Target**: Probability that an issue remains unresolved beyond `horizon_days=30`.
- **Features**: 23 strictly point-in-time features observable at $t_0$ (text signals, author association, submission timing, predicted category index, prior 30-day repository backlog/closure statistics).
- **Explainability**: Local and global **SHAP** (`TreeExplainer` / `LinearExplainer`), explicitly noting predictive association vs. causality.

## 4. Repository Health Anomaly Detector (`health_anomaly`)
- **Model Families**: Univariate Rolling Median + MAD Z-Score baseline + Multivariate `IsolationForest` + NumPy `TabularVAE` (ELBO reconstruction + KL divergence).
- **Metrics Monitored**: Weekly/daily `opened_issues_count`, `closed_issues_count`, `reopened_issues_count`, `backlog_size`, `median_resolution_hours`, `bug_report_count`.
