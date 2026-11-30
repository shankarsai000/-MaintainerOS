"""Unit tests for text preprocessing and dataset quality validation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd

from app.ml.data.preprocessor import build_model_text, extract_text_signals, normalize_text
from app.ml.data.quality import validate_issue_dataframe


def test_text_normalization_and_signal_extraction() -> None:
    title = "Crash on startup?"
    body = (
        "<p>See https://example.com/log</p>\n"
        "```python\nraise RuntimeError('boom')\n```\n"
        "- [x] Reproduced locally\n"
        "Traceback (most recent call last): `foo()`"
    )
    cleaned = normalize_text(body)
    assert "<p>" not in cleaned
    assert "[URL]" in cleaned

    signals = extract_text_signals(title, body)
    assert signals["code_block_count"] == 1
    assert signals["inline_code_count"] == 1
    assert signals["url_count"] == 1
    assert signals["has_traceback"] == 1
    assert signals["has_checklist"] == 1
    assert signals["question_mark_count"] == 1

    model_txt = build_model_text(title, body)
    assert "Title: Crash on startup?" in model_txt
    assert "[CODE_BLOCK]" in model_txt


def test_data_quality_validation_detects_anomalies() -> None:
    now = datetime.now(UTC)
    df = pd.DataFrame(
        [
            {
                "github_issue_id": 101,
                "title": "Valid issue",
                "github_created_at": now - timedelta(days=5),
                "github_closed_at": now - timedelta(days=2),
                "state": "closed",
            },
            {
                "github_issue_id": 101,
                "title": "",
                "github_created_at": now - timedelta(days=1),
                "github_closed_at": now - timedelta(days=4),  # Invalid: closed before created!
                "state": "closed",
            },
        ]
    )
    report = validate_issue_dataframe(df)
    assert report.duplicate_issue_ids == 1
    assert report.missing_title_count == 1
    assert report.future_closed_before_created_count == 1
    assert report.passed is False
