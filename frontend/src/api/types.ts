export interface UserProfile {
  id: string;
  github_user_id: number;
  username: string;
  email: string | null;
  avatar_url: string | null;
  role: string;
  created_at: string;
}

export interface AuthStatus {
  authenticated: boolean;
  oauth_configured: boolean;
  user: UserProfile | null;
}

export interface SyncJob {
  id: string;
  repository_id: string;
  job_type: string;
  status: string;
  issues_fetched: number;
  issues_created: number;
  issues_updated: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface RepositorySummary {
  id: string;
  github_repo_id: number;
  owner: string;
  name: string;
  full_name: string;
  description: string | null;
  default_branch: string;
  language: string | null;
  stars_count: number;
  open_issues_count: number;
  is_private: boolean;
  last_synced_at: string | null;
  created_at: string;
  total_ingested_issues: number;
  open_ingested_issues: number;
  latest_sync_status: string | null;
}

export interface WorkflowSummary {
  models_ready: boolean;
  trained_models_during_onboarding: boolean;
  active_model_versions: Record<string, string | null>;
  issues_analyzed: number;
  embeddings_indexed: number;
  classifications_created: number;
  duplicates_evaluated: number;
  risk_explanations_created: number;
  health_periods_computed: number;
  anomalies_detected: number;
}

export interface GitHubAccountRepoItem {
  github_repo_id: number;
  owner_login: string;
  name: string;
  full_name: string;
  html_url: string;
  description: string | null;
  private: boolean;
  open_issues_count: number;
  stargazers_count: number;
  permissions: Record<string, boolean>;
}

export interface RepositoryDetail extends RepositorySummary {
  recent_sync_jobs: SyncJob[];
  category_breakdown: Record<string, number>;
  high_risk_count: number;
  latest_health: {
    period_start: string;
    opened_issues_count: number;
    closed_issues_count: number;
    backlog_size: number;
    median_resolution_hours: number | null;
  } | null;
  ownership_verified?: boolean;
  workflow_summary?: WorkflowSummary | null;
  seed_summary?: {
    issues_created_on_github: number;
    skipped_existing: number;
    comments_added: number;
    closed_count: number;
    reopened_count: number;
  } | null;
}

export interface IssueSummary {
  id: string;
  repository_id: string;
  github_issue_id: number;
  issue_number: number;
  title: string;
  state: "open" | "closed";
  author_login: string;
  author_association: string;
  labels_json: string[];
  comments_count: number;
  reopened_count: number;
  is_historical_backfill: boolean;
  html_url: string | null;
  github_created_at: string;
  github_updated_at: string;
  github_closed_at: string | null;
  predicted_category: string | null;
  classification_confidence: number | null;
  needs_review: boolean;
  risk_probability: number | null;
  risk_level: string | null;
}

export interface IssueDetail extends IssueSummary {
  body: string;
  snapshots: Array<{
    id: string;
    snapshot_type: string;
    title: string;
    state: string;
    labels_json: string[];
    captured_at: string;
    source_event_id: string | null;
  }>;
  comments: Array<{
    id: string;
    github_comment_id: number;
    author_login: string;
    author_association: string;
    body: string;
    github_created_at: string;
  }>;
  provenance_note: string;
}

export interface ClassificationResult {
  prediction_id: string | null;
  issue_id: string | null;
  predicted_category: string;
  confidence: number;
  needs_review: boolean;
  uncertainty_threshold: number;
  class_probabilities: Record<string, number>;
  model_version: string;
  model_type: string;
  latency_ms: number;
  created_at: string;
}

export interface DuplicateCandidate {
  issue_id: string;
  repository_id: string;
  issue_number: number;
  title: string;
  state: string;
  similarity_score: number;
  html_url: string | null;
  github_created_at: string;
  labels: string[];
}

export interface DuplicateSearchResult {
  prediction_id: string | null;
  issue_id: string | null;
  candidates: DuplicateCandidate[];
  model_version: string;
  latency_ms: number;
  disclaimer: string;
  created_at: string;
}

export interface ShapContribution {
  feature_name: string;
  display_name: string;
  feature_value: number | string;
  shap_value: number;
  direction: "increases_risk" | "decreases_risk";
}

export interface RiskPredictionResult {
  prediction_id: string | null;
  issue_id: string | null;
  horizon_days: number;
  unresolved_probability: number;
  risk_level: "low" | "medium" | "high";
  risk_threshold: number;
  predicted_unresolved: boolean;
  model_version: string;
  model_type: string;
  explanation: {
    method: string;
    base_value: number | null;
    top_features: ShapContribution[];
    global_top_features: Array<{
      feature_name: string;
      display_name: string;
      mean_abs_shap: number;
    }>;
    disclaimer: string;
  };
  latency_ms: number;
  created_at: string;
}

export interface IssueIntelligenceBundle {
  issue_id: string;
  classification: ClassificationResult;
  duplicates: DuplicateSearchResult;
  resolution_risk: RiskPredictionResult;
}

export interface HealthMetricPoint {
  id: string;
  period_start: string;
  period_end: string;
  granularity: string;
  opened_issues_count: number;
  closed_issues_count: number;
  reopened_issues_count: number;
  pr_opened_count: number;
  pr_merged_count: number;
  backlog_size: number;
  median_resolution_hours: number | null;
  bug_report_count: number;
  category_distribution_json: Record<string, number>;
}

export interface RepositoryHealthData {
  repository_id: string;
  full_name: string;
  granularity: string;
  summary: {
    total_ingested_issues: number;
    current_open_issues: number;
    periods_tracked: number;
    latest_backlog_size: number;
    latest_opened_count: number;
    latest_closed_count: number;
    average_median_resolution_hours: number | null;
  };
  timeseries: HealthMetricPoint[];
}

export interface AnomalyRecord {
  id: string;
  repository_id: string;
  detected_at: string;
  metric_name: string;
  observed_value: number;
  expected_min: number;
  expected_max: number;
  baseline_median: number;
  anomaly_score: number;
  severity: string;
  diagnostic_context: string;
  model_version_id: string | null;
  model_name: string | null;
  is_acknowledged: boolean;
  created_at: string;
}

export interface FeedbackRecord {
  id: string;
  prediction_id: string | null;
  issue_id: string | null;
  user_id: string | null;
  feedback_type: string;
  original_prediction: string;
  corrected_value: string;
  is_accurate: boolean;
  notes: string | null;
  created_at: string;
}

export interface ModelVersionRecord {
  id: string;
  model_name: string;
  model_type: string;
  version: string;
  stage: string;
  artifact_sha256: string;
  metrics_json: Record<string, unknown>;
  hyperparameters_json: Record<string, unknown>;
  dataset_version: string;
  promoted_at: string | null;
  created_at: string;
}

export interface ExperimentRecord {
  id: string;
  mlflow_run_id: string;
  experiment_name: string;
  model_family: string;
  dataset_version: string;
  validation_strategy: string;
  random_seed: number;
  parameters_json: Record<string, unknown>;
  metrics_json: Record<string, unknown>;
  training_duration_sec: number;
  status: string;
  created_at: string;
}

export interface MonitoringOverview {
  service_status: string;
  total_requests: number;
  error_rate: number;
  p95_latency_ms: number;
  queue_depth: number;
  worker_failures: number;
  total_predictions: number;
  predictions_by_type: Record<string, number>;
  average_confidence: number | null;
  needs_review_rate: number | null;
  feedback_count: number;
  feedback_agreement_rate: number | null;
}

export interface DriftReport {
  reference_window: string;
  current_window: string;
  sample_sizes: Record<string, number>;
  data_drift: Array<{
    feature_or_target: string;
    drift_category: string;
    statistic_name: string;
    statistic_value: number;
    threshold: number;
    is_drifted: boolean;
    interpretation: string;
  }>;
  prediction_drift: Array<{
    feature_or_target: string;
    drift_category: string;
    statistic_name: string;
    statistic_value: number;
    threshold: number;
    is_drifted: boolean;
    interpretation: string;
  }>;
  concept_drift_note: string;
  realized_performance: {
    delayed_ground_truth_evaluated: number;
    delayed_ground_truth_accuracy: number | null;
    human_feedback_count: number;
    human_feedback_agreement: number | null;
  };
}
