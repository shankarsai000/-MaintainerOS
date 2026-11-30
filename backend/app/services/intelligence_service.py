"""Unified intelligence inference service: classification, duplicate retrieval, and SHAP risk."""

from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError, ValidationDomainError
from app.db.models.entities import Issue, IssueEmbedding
from app.db.repositories.ml_store import save_prediction_with_explanation
from app.ml.features.schema import extract_risk_features
from app.ml.retrieval.retriever import rank_similar_issues
from app.monitoring.metrics import PREDICTION_LATENCY_MS, PREDICTIONS_TOTAL
from app.services.model_registry_service import get_active_model_bundle


def _resolve_issue_context(
    db: Session,
    *,
    issue_id: str | None,
    repository_id: str | None,
    title: str | None,
    body: str | None,
    labels: list[str] | None,
) -> tuple[Issue | None, str | None, str, str, list[str]]:
    if issue_id:
        issue = db.get(Issue, issue_id)
        if issue is None:
            raise ResourceNotFoundError("Issue", issue_id)
        return (
            issue,
            issue.repository_id,
            issue.title,
            issue.body or "",
            list(issue.labels_json or []),
        )
    if not title or not title.strip():
        raise ValidationDomainError("Either 'issue_id' or a non-empty 'title' must be provided.")
    return None, repository_id, title.strip(), str(body or ""), list(labels or [])


def run_classification(
    db: Session,
    *,
    issue_id: str | None = None,
    repository_id: str | None = None,
    title: str | None = None,
    body: str | None = None,
    labels: list[str] | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    issue, repo_id, t, b, lbls = _resolve_issue_context(
        db,
        issue_id=issue_id,
        repository_id=repository_id,
        title=title,
        body=body,
        labels=labels,
    )
    mv, bundle = get_active_model_bundle(db, "issue_classifier")
    res = bundle.predict_one(t, b, lbls)

    PREDICTIONS_TOTAL.labels(prediction_type="classification", model_version=mv.version).inc()
    PREDICTION_LATENCY_MS.labels(prediction_type="classification").observe(res["latency_ms"])

    pred_id: str | None = None
    created_at = datetime.now(UTC)
    if persist:
        pred = save_prediction_with_explanation(
            db,
            issue_id=issue.id if issue else None,
            repository_id=repo_id,
            model_version_id=mv.id,
            prediction_type="classification",
            predicted_label=res["predicted_category"],
            predicted_probability=res["confidence"],
            confidence_score=res["confidence"],
            needs_review=res["needs_review"],
            horizon_days=None,
            output_payload=res,
            feature_snapshot={"title_length": len(t), "body_length": len(b), "label_count": len(lbls)},
            latency_ms=res["latency_ms"],
        )
        pred_id = pred.id
        created_at = pred.created_at

    return {
        "prediction_id": pred_id,
        "issue_id": issue.id if issue else None,
        "predicted_category": res["predicted_category"],
        "confidence": res["confidence"],
        "needs_review": res["needs_review"],
        "uncertainty_threshold": res["uncertainty_threshold"],
        "class_probabilities": res["class_probabilities"],
        "model_version": mv.version,
        "model_type": mv.model_type,
        "latency_ms": res["latency_ms"],
        "created_at": created_at,
    }


def ensure_issue_embedding(db: Session, issue: Issue) -> IssueEmbedding:
    mv, embedder = get_active_model_bundle(db, "duplicate_embedder")
    text_hash = hashlib.sha256(f"{issue.title}\n{issue.body}".encode()).hexdigest()
    existing = db.scalar(select(IssueEmbedding).where(IssueEmbedding.issue_id == issue.id))
    if existing is not None and existing.text_hash == text_hash and existing.model_version_id == mv.id:
        return existing

    vec = embedder.encode_issue(issue.title, issue.body or "")
    if existing is None:
        existing = IssueEmbedding(
            issue_id=issue.id,
            repository_id=issue.repository_id,
            model_version_id=mv.id,
            embedding_dim=embedder.embedding_dim,
            embedding_vector=vec,
            text_hash=text_hash,
        )
        db.add(existing)
    else:
        existing.model_version_id = mv.id
        existing.embedding_dim = embedder.embedding_dim
        existing.embedding_vector = vec
        existing.text_hash = text_hash
    db.flush()
    return existing


def run_duplicate_retrieval(
    db: Session,
    *,
    issue_id: str | None = None,
    repository_id: str | None = None,
    title: str | None = None,
    body: str | None = None,
    top_k: int = 5,
    min_similarity: float = 0.15,
    persist: bool = True,
) -> dict[str, Any]:
    issue, repo_id, t, b, _ = _resolve_issue_context(
        db,
        issue_id=issue_id,
        repository_id=repository_id,
        title=title,
        body=body,
        labels=None,
    )
    mv, embedder = get_active_model_bundle(db, "duplicate_embedder")

    if issue is not None:
        emb_row = ensure_issue_embedding(db, issue)
        query_vec = emb_row.embedding_vector
    else:
        query_vec = embedder.encode_issue(t, b)

    # Index any unembedded issues in the target repository (incremental indexing)
    stmt = select(Issue).where(Issue.is_pull_request.is_(False))
    if repo_id:
        stmt = stmt.where(Issue.repository_id == repo_id)
    corpus_issues = db.scalars(stmt.limit(500)).all()

    candidates_data: list[dict[str, Any]] = []
    for cand_issue in corpus_issues:
        if issue is not None and cand_issue.id == issue.id:
            continue
        emb = ensure_issue_embedding(db, cand_issue)
        candidates_data.append(
            {
                "issue_id": cand_issue.id,
                "repository_id": cand_issue.repository_id,
                "issue_number": cand_issue.issue_number,
                "title": cand_issue.title,
                "state": cand_issue.state,
                "html_url": cand_issue.html_url,
                "github_created_at": cand_issue.github_created_at,
                "labels": list(cand_issue.labels_json or []),
                "embedding": emb.embedding_vector,
            }
        )

    ranked, latency_ms = rank_similar_issues(
        query_vec,
        candidates_data,
        top_k=top_k,
        min_similarity=min_similarity,
        exclude_issue_id=issue.id if issue else None,
    )

    PREDICTIONS_TOTAL.labels(prediction_type="duplicate_retrieval", model_version=mv.version).inc()
    PREDICTION_LATENCY_MS.labels(prediction_type="duplicate_retrieval").observe(latency_ms)

    top_sim = ranked[0]["similarity_score"] if ranked else 0.0
    pred_id: str | None = None
    created_at = datetime.now(UTC)
    if persist:
        pred = save_prediction_with_explanation(
            db,
            issue_id=issue.id if issue else None,
            repository_id=repo_id,
            model_version_id=mv.id,
            prediction_type="duplicate_retrieval",
            predicted_label=f"top_{len(ranked)}_candidates",
            predicted_probability=top_sim,
            confidence_score=top_sim,
            needs_review=len(ranked) > 0,
            horizon_days=None,
            output_payload={
                "candidates": [
                    {
                        "issue_id": c["issue_id"],
                        "issue_number": c["issue_number"],
                        "title": c["title"],
                        "similarity_score": c["similarity_score"],
                    }
                    for c in ranked
                ]
            },
            feature_snapshot={"corpus_searched": len(candidates_data)},
            latency_ms=latency_ms,
        )
        pred_id = pred.id
        created_at = pred.created_at

    return {
        "prediction_id": pred_id,
        "issue_id": issue.id if issue else None,
        "candidates": ranked,
        "model_version": mv.version,
        "latency_ms": latency_ms,
        "disclaimer": (
            "Candidate matches indicate semantic text similarity, not confirmed duplication. Human review is required."
        ),
        "created_at": created_at,
    }


def run_resolution_risk(
    db: Session,
    *,
    issue_id: str | None = None,
    repository_id: str | None = None,
    title: str | None = None,
    body: str | None = None,
    labels: list[str] | None = None,
    author_association: str = "NONE",
    horizon_days: int = 30,
    persist: bool = True,
) -> dict[str, Any]:
    issue, repo_id, t, b, lbls = _resolve_issue_context(
        db,
        issue_id=issue_id,
        repository_id=repository_id,
        title=title,
        body=body,
        labels=labels,
    )
    mv, risk_bundle = get_active_model_bundle(db, "resolution_risk")

    # Determine category without target leakage
    cls_res = run_classification(
        db,
        issue_id=issue.id if issue else None,
        repository_id=repo_id,
        title=t,
        body=b,
        labels=lbls,
        persist=False,
    )
    pred_cat = cls_res["predicted_category"]

    created_at_ref = issue.github_created_at if issue else datetime.now(UTC)
    assoc = issue.author_association if issue else author_association

    prior_issues: list[dict[str, Any]] = []
    if repo_id:
        rows = db.scalars(
            select(Issue)
            .where(
                Issue.repository_id == repo_id,
                Issue.is_pull_request.is_(False),
                Issue.github_created_at < created_at_ref,
            )
            .order_by(Issue.github_created_at.desc())
            .limit(400)
        ).all()
        prior_issues = [
            {
                "github_created_at": r.github_created_at,
                "github_closed_at": r.github_closed_at,
            }
            for r in rows
        ]

    feats = extract_risk_features(
        title=t,
        body=b,
        labels=lbls,
        author_association=assoc,
        created_at=created_at_ref,
        predicted_category=pred_cat,
        prior_repo_issues=prior_issues,
    )

    res = risk_bundle.predict_one(feats)
    res["horizon_days"] = horizon_days

    PREDICTIONS_TOTAL.labels(prediction_type="resolution_risk", model_version=mv.version).inc()
    PREDICTION_LATENCY_MS.labels(prediction_type="resolution_risk").observe(res["latency_ms"])

    pred_id: str | None = None
    created_at = datetime.now(UTC)
    if persist:
        pred = save_prediction_with_explanation(
            db,
            issue_id=issue.id if issue else None,
            repository_id=repo_id,
            model_version_id=mv.id,
            prediction_type="resolution_risk",
            predicted_label=res["risk_level"],
            predicted_probability=res["unresolved_probability"],
            confidence_score=max(res["unresolved_probability"], 1.0 - res["unresolved_probability"]),
            needs_review=res["risk_level"] == "high",
            horizon_days=horizon_days,
            output_payload={
                "unresolved_probability": res["unresolved_probability"],
                "risk_level": res["risk_level"],
                "predicted_unresolved": res["predicted_unresolved"],
            },
            feature_snapshot=feats,
            latency_ms=res["latency_ms"],
            explanation_data=res["explanation"],
        )
        pred_id = pred.id
        created_at = pred.created_at

    return {
        "prediction_id": pred_id,
        "issue_id": issue.id if issue else None,
        "horizon_days": horizon_days,
        "unresolved_probability": res["unresolved_probability"],
        "risk_level": res["risk_level"],
        "risk_threshold": res["risk_threshold"],
        "predicted_unresolved": res["predicted_unresolved"],
        "model_version": mv.version,
        "model_type": mv.model_type,
        "explanation": res["explanation"],
        "latency_ms": res["latency_ms"],
        "created_at": created_at,
    }


def get_or_compute_issue_intelligence(db: Session, issue_id: str) -> dict[str, Any]:
    """Return full intelligence bundle (classification + duplicates + risk + SHAP) for an issue."""
    t0 = time.perf_counter()
    issue = db.get(Issue, issue_id)
    if issue is None:
        raise ResourceNotFoundError("Issue", issue_id)

    cls = run_classification(db, issue_id=issue.id, persist=True)
    dups = run_duplicate_retrieval(db, issue_id=issue.id, persist=True)
    risk = run_resolution_risk(db, issue_id=issue.id, persist=True)
    _ = time.perf_counter() - t0
    return {
        "issue_id": issue.id,
        "classification": cls,
        "duplicates": dups,
        "resolution_risk": risk,
    }
