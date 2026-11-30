"""GitHub webhook receiver endpoint with signature verification and idempotent async dispatch."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.integrations.github.webhooks import record_webhook_delivery
from app.workers.queue import submit_background_task
from app.workers.tasks import process_webhook_task

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.post("/github")
async def receive_github_webhook(
    request: Request,
    x_github_event: str = Header(default="unknown"),
    x_github_delivery: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> JSONResponse:
    settings = get_settings()
    raw_body = await request.body()
    delivery_id = x_github_delivery or str(uuid.uuid4())

    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except json.JSONDecodeError:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "invalid_json", "message": "Webhook body must be valid JSON."},
        )

    event, is_duplicate = record_webhook_delivery(
        db,
        delivery_id=delivery_id,
        event_type=x_github_event,
        raw_body=raw_body,
        payload=payload,
        signature_header=x_hub_signature_256,
        webhook_secret=settings.github_webhook_secret,
    )
    db.commit()

    if not event.signature_valid:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "error": "invalid_webhook_signature",
                "message": "Webhook signature verification failed.",
                "delivery_id": delivery_id,
            },
        )

    if is_duplicate:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "duplicate_ignored",
                "delivery_id": delivery_id,
                "processing_status": event.processing_status,
            },
        )

    task_id = submit_background_task(process_webhook_task, event.id)
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "status": "accepted",
            "delivery_id": delivery_id,
            "event_id": event.id,
            "task_id": task_id,
        },
    )
