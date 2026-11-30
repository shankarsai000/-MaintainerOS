# MaintainerOS — Architecture Diagrams

## High-Level System Architecture

```mermaid
flowchart LR
    U[Maintainer Browser<br/>React + TypeScript + Vite] -->|HTTPS / REST + Cookies| API[FastAPI Backend<br/>Modular Monolith]
    GH[GitHub Platform<br/>REST API v3 & OAuth] <-->|OAuth / PAT + Paginated Sync| API
    GH -->|HMAC-SHA256 Webhooks| API

    API -->|Enqueue Sync / Webhook Jobs| Q[Task Queue<br/>Redis + Celery / ThreadPool]
    Q --> W[Async Worker]
    W -->|Read/Write Normalized Data & Snapshots| DB[(PostgreSQL + pgvector<br/>or SQLite Dev)]
    API -->|ORM Transactions| DB

    API -->|Load SHA-256 Verified Artifacts| ART[(Signed Model Artifacts<br/>.joblib)]
    TR[Offline Training Pipeline<br/>Optuna + LightGBM + SHAP + VAE] -->|Log Runs & Metrics| MLF[(MLflow Tracking Store)]
    TR -->|Save Artifacts| ART
    TR -->|Register & Promote| DB
```

## Intelligence & Explainability Pipeline

```mermaid
flowchart TD
    IN[Incoming Issue or Query] --> PRE[Preprocessor & Quality Checks]
    PRE --> CLS[Module C: Issue Classifier<br/>TF-IDF LogReg / Optuna Multi-View]
    PRE --> RET[Module D: L2-Normalized Embedder<br/>Cosine Top-K Retrieval]
    PRE --> LG[Leakage Guard<br/>Point-in-Time Features t < t0]
    LG --> RISK[Module E: Resolution Risk<br/>Optuna LightGBM]
    RISK --> SHAP[SHAP TreeExplainer / LinearExplainer]
    CLS --> DB[(Predictions & Explanations Table)]
    RET --> DB
    SHAP --> DB
```
