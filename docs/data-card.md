# MaintainerOS — Data Card

## Provenance & Sources
MaintainerOS ingests issue, label, comment, and pull-request metadata from GitHub REST API v3 (`/repos/{owner}/{name}/issues`, `/pulls`, `/comments`) and real-time GitHub Webhook events (`issues.*`, `issue_comment.created`, `pull_request.*`).

## Snapshot & Historical Limitations
1. **Post-Creation Mutation Bias in Historical Backfills**: When backfilling historical issues from GitHub's REST API, the returned JSON reflects the *current* state of labels, edited titles/bodies, and closed timestamps—not necessarily what existed at issue creation time $t_0$. MaintainerOS explicitly marks these records with `is_historical_backfill=True` and preserves `issue_snapshots` on every webhook arrival going forward.
2. **Label Stripping During Classifier Training**: To prevent trivial label leakage during supervised classification training (`build_classification_dataset`), GitHub labels are mapped only to construct the target `target_category` and are **excluded** from `model_text` (`title` + `body` only).

## Target Leakage Prevention (30-Day Unresolved Risk)
- **Observation Window Completeness**: Issues created less than `horizon_days` (default 30) before `reference_now` that are still `open` are **excluded** (`incomplete_observation_window`) rather than mislabeled as resolved or unresolved.
- **Reopened Issues**: Reopened issues currently `open` with a past `closed_at` timestamp are evaluated against the horizon end; if past the horizon, they are labeled `1` (`reopened_unresolved_at_horizon`).
- **Forbidden Features**: `leakage_guard.assert_no_forbidden_features()` explicitly blocks `github_closed_at`, `comments_count`, `final_state`, `reopened_count`, and `github_updated_at`.
- **Point-in-Time Repository History**: Backlog size, 30-day open/close counts, and median historical resolution hours at $t_0$ are computed strictly from issues created before $t_0$ and closures occurring before $t_0$.

## Intended Use & Out-of-Scope Use
- **Intended Use**: Decision support for open-source maintainers triaging incoming issues, surfacing potential duplicates, and prioritizing high-risk backlog items.
- **Out-of-Scope**: Automated issue closing, contributor performance scoring, or causal attribution.
