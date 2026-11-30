"""ML Intelligence endpoints: issue classification, duplicate retrieval, resolution risk + SHAP."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.intelligence import (
    ClassificationResponse,
    ClassifyRequest,
    DuplicateSearchRequest,
    DuplicateSearchResponse,
    IssueIntelligenceBundle,
    RiskPredictionRequest,
    RiskPredictionResponse,
)
from app.services.intelligence_service import (
    get_or_compute_issue_intelligence,
    run_classification,
    run_duplicate_retrieval,
    run_resolution_risk,
)

router = APIRouter(tags=["Intelligence"])


@router.post("/intelligence/classify", response_model=ClassificationResponse)
def classify_issue(
    payload: ClassifyRequest,
    db: Session = Depends(get_db),
) -> ClassificationResponse:
    res = run_classification(
        db,
        issue_id=payload.issue_id,
        repository_id=payload.repository_id,
        title=payload.title,
        body=payload.body,
        labels=payload.labels,
        persist=True,
    )
    db.commit()
    return ClassificationResponse(**res)


@router.post("/intelligence/duplicates", response_model=DuplicateSearchResponse)
def find_duplicate_issues(
    payload: DuplicateSearchRequest,
    db: Session = Depends(get_db),
) -> DuplicateSearchResponse:
    res = run_duplicate_retrieval(
        db,
        issue_id=payload.issue_id,
        repository_id=payload.repository_id,
        title=payload.title,
        body=payload.body,
        top_k=payload.top_k,
        min_similarity=payload.min_similarity,
        persist=True,
    )
    db.commit()
    return DuplicateSearchResponse(**res)


@router.post("/intelligence/risk", response_model=RiskPredictionResponse)
def predict_resolution_risk(
    payload: RiskPredictionRequest,
    db: Session = Depends(get_db),
) -> RiskPredictionResponse:
    res = run_resolution_risk(
        db,
        issue_id=payload.issue_id,
        repository_id=payload.repository_id,
        title=payload.title,
        body=payload.body,
        labels=payload.labels,
        author_association=payload.author_association,
        horizon_days=payload.horizon_days,
        persist=True,
    )
    db.commit()
    return RiskPredictionResponse(**res)


@router.get("/issues/{issue_id}/intelligence", response_model=IssueIntelligenceBundle)
def get_issue_intelligence(
    issue_id: str,
    db: Session = Depends(get_db),
) -> IssueIntelligenceBundle:
    bundle = get_or_compute_issue_intelligence(db, issue_id)
    db.commit()
    return IssueIntelligenceBundle(**bundle)
