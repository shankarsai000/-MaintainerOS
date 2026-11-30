"""Data quality validation checks for training and inference datasets."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class DataQualityReport:
    total_rows: int
    valid_rows: int
    duplicate_issue_ids: int
    missing_title_count: int
    invalid_timestamp_count: int
    future_closed_before_created_count: int
    nan_feature_count: int
    passed: bool
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_rows": self.total_rows,
            "valid_rows": self.valid_rows,
            "duplicate_issue_ids": self.duplicate_issue_ids,
            "missing_title_count": self.missing_title_count,
            "invalid_timestamp_count": self.invalid_timestamp_count,
            "future_closed_before_created_count": self.future_closed_before_created_count,
            "nan_feature_count": self.nan_feature_count,
            "passed": self.passed,
            "warnings": self.warnings,
        }


def validate_issue_dataframe(df: pd.DataFrame) -> DataQualityReport:
    """Run strict schema, completeness, and temporal consistency checks."""
    total = len(df)
    warnings: list[str] = []
    if total == 0:
        return DataQualityReport(
            total_rows=0,
            valid_rows=0,
            duplicate_issue_ids=0,
            missing_title_count=0,
            invalid_timestamp_count=0,
            future_closed_before_created_count=0,
            nan_feature_count=0,
            passed=False,
            warnings=["Dataset is empty."],
        )

    required_cols = {"github_issue_id", "title", "github_created_at", "state"}
    missing_cols = required_cols - set(df.columns)
    if missing_cols:
        raise ValueError(f"Missing required issue columns: {sorted(missing_cols)}")

    dup_ids = int(df["github_issue_id"].duplicated().sum())
    missing_titles = int((df["title"].isna() | (df["title"].astype(str).str.strip() == "")).sum())

    created_ts = pd.to_datetime(df["github_created_at"], errors="coerce", utc=True)
    invalid_ts = int(created_ts.isna().sum())

    inconsistent_close = 0
    if "github_closed_at" in df.columns:
        closed_ts = pd.to_datetime(df["github_closed_at"], errors="coerce", utc=True)
        mask = closed_ts.notna() & created_ts.notna() & (closed_ts < created_ts)
        inconsistent_close = int(mask.sum())

    if dup_ids > 0:
        warnings.append(f"Detected {dup_ids} duplicate github_issue_id rows.")
    if missing_titles > 0:
        warnings.append(f"Detected {missing_titles} rows with empty titles.")
    if inconsistent_close > 0:
        warnings.append(f"Detected {inconsistent_close} rows where closed_at < created_at.")

    valid_rows = total - max(dup_ids, missing_titles, invalid_ts, inconsistent_close)
    passed = invalid_ts == 0 and inconsistent_close == 0 and valid_rows > 0

    return DataQualityReport(
        total_rows=total,
        valid_rows=max(0, valid_rows),
        duplicate_issue_ids=dup_ids,
        missing_title_count=missing_titles,
        invalid_timestamp_count=invalid_ts,
        future_closed_before_created_count=inconsistent_close,
        nan_feature_count=0,
        passed=passed,
        warnings=warnings,
    )
