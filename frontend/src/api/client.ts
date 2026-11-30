import type {
  AnomalyRecord,
  AuthStatus,
  ClassificationResult,
  DriftReport,
  DuplicateSearchResult,
  ExperimentRecord,
  FeedbackRecord,
  GitHubAccountRepoItem,
  IssueDetail,
  IssueIntelligenceBundle,
  IssueSummary,
  ModelVersionRecord,
  MonitoringOverview,
  RepositoryDetail,
  RepositoryHealthData,
  RepositorySummary,
  RiskPredictionResult,
  SyncJob,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("maintaineros_token");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let errMsg = `Request failed (${res.status})`;
    let errCode = "api_error";
    try {
      const body = await res.json();
      errMsg = body.message || body.detail || errMsg;
      errCode = body.error || errCode;
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(errMsg, res.status, errCode);
  }
  return (await res.json()) as T;
}

export const api = {
  getAuthStatus: () => request<AuthStatus>("/auth/me"),
  loginWithPat: (personal_access_token: string) =>
    request<{ mode: string; access_token?: string; user?: AuthStatus["user"] }>("/auth/github", {
      method: "POST",
      body: JSON.stringify({ personal_access_token }),
    }),
  startOAuth: (redirect_to = "/repositories") =>
    request<{ mode: string; authorization_url?: string }>("/auth/github", {
      method: "POST",
      body: JSON.stringify({ redirect_to }),
    }),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),

  listMyGitHubRepos: (maxItems = 50) =>
    request<GitHubAccountRepoItem[]>(`/repositories/github/my-repos?max_items=${maxItems}`),
  listRepositories: (page = 1, pageSize = 25) =>
    request<{ items: RepositorySummary[]; total: number }>(`/repositories?page=${page}&page_size=${pageSize}`),
  connectRepository: (payload: {
    repo_url: string;
    max_issues?: number;
    verify_account_ownership?: boolean;
    run_full_workflow?: boolean;
  }) =>
    request<RepositoryDetail>("/repositories/connect", {
      method: "POST",
      body: JSON.stringify({
        repo_url: payload.repo_url,
        sync_immediately: true,
        max_issues: payload.max_issues ?? 100,
        verify_account_ownership: payload.verify_account_ownership ?? false,
        run_full_workflow: payload.run_full_workflow ?? true,
      }),
    }),
  seedDemoIssues: (payload: { repo_url: string; verify_account_ownership?: boolean }) =>
    request<RepositoryDetail>("/repositories/seed-demo-issues", {
      method: "POST",
      body: JSON.stringify({
        repo_url: payload.repo_url,
        verify_account_ownership: payload.verify_account_ownership ?? true,
      }),
    }),
  getRepositoryDetail: (repoId: string) => request<RepositoryDetail>(`/repositories/${repoId}`),
  syncRepository: (repoId: string, maxIssues = 100) =>
    request<SyncJob>(`/repositories/${repoId}/sync?max_issues=${maxIssues}`, { method: "POST" }),

  listIssues: (
    repoId: string,
    params: { state?: string; category?: string; risk_level?: string; search?: string; page?: number; page_size?: number } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.state) qs.set("state", params.state);
    if (params.category) qs.set("category", params.category);
    if (params.risk_level) qs.set("risk_level", params.risk_level);
    if (params.search) qs.set("search", params.search);
    qs.set("page", String(params.page || 1));
    qs.set("page_size", String(params.page_size || 25));
    return request<{ items: IssueSummary[]; total: number; page: number; page_size: number }>(
      `/repositories/${repoId}/issues?${qs.toString()}`
    );
  },
  getIssueDetail: (issueId: string) => request<IssueDetail>(`/issues/${issueId}`),
  getIssueIntelligence: (issueId: string) => request<IssueIntelligenceBundle>(`/issues/${issueId}/intelligence`),

  classifyIssue: (payload: { issue_id?: string; repository_id?: string; title?: string; body?: string; labels?: string[] }) =>
    request<ClassificationResult>("/intelligence/classify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  findDuplicates: (payload: { issue_id?: string; repository_id?: string; title?: string; body?: string; top_k?: number; min_similarity?: number }) =>
    request<DuplicateSearchResult>("/intelligence/duplicates", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  predictRisk: (payload: { issue_id?: string; repository_id?: string; title?: string; body?: string; horizon_days?: number }) =>
    request<RiskPredictionResult>("/intelligence/risk", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getHealth: (repoId: string, granularity: "weekly" | "daily" = "weekly") =>
    request<RepositoryHealthData>(`/repositories/${repoId}/health?granularity=${granularity}`),
  getAnomalies: (repoId: string) =>
    request<{ repository_id: string; items: AnomalyRecord[]; disclaimer: string }>(`/repositories/${repoId}/anomalies`),
  acknowledgeAnomaly: (anomalyId: string) =>
    request<AnomalyRecord>(`/anomalies/${anomalyId}/acknowledge`, { method: "POST" }),

  submitFeedback: (payload: {
    prediction_id?: string | null;
    issue_id?: string | null;
    feedback_type: string;
    original_prediction: string;
    corrected_value: string;
    is_accurate: boolean;
    notes?: string;
  }) =>
    request<FeedbackRecord>("/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listFeedback: () =>
    request<{ items: FeedbackRecord[]; total: number; agreement_rate: number | null }>("/feedback"),

  getMonitoringOverview: () => request<MonitoringOverview>("/monitoring/overview"),
  getMonitoringModels: () =>
    request<{ models: ModelVersionRecord[]; experiments: ExperimentRecord[] }>("/monitoring/models"),
  promoteModel: (modelVersionId: string) =>
    request<ModelVersionRecord>(`/monitoring/models/${modelVersionId}/promote`, { method: "POST" }),
  rollbackModel: (modelVersionId: string) =>
    request<ModelVersionRecord>(`/monitoring/models/${modelVersionId}/rollback`, { method: "POST" }),
  getMonitoringDrift: () => request<DriftReport>("/monitoring/drift"),

  getReadiness: async () => {
    const res = await fetch("/ready");
    return res.json();
  },
};
