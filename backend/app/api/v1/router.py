"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    feedback,
    health_analytics,
    intelligence,
    issues,
    monitoring,
    repositories,
    webhooks,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(repositories.router)
api_router.include_router(issues.router)
api_router.include_router(intelligence.router)
api_router.include_router(health_analytics.router)
api_router.include_router(feedback.router)
api_router.include_router(monitoring.router)
api_router.include_router(webhooks.router)
