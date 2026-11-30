import { useEffect, useState } from "react";
import { ExternalLink, Search, Sparkles } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { IssueIntelligenceBundle, IssueSummary } from "../api/types";
import { CategoryBadge, RiskBadge } from "../components/Badges";
import { EmptyRepoState, ErrorState, LoadingState } from "../components/States";
import { useAppContext } from "../context/AppContext";

const CATEGORIES = ["Bug", "Feature Request", "Documentation", "Question", "Support", "Other"];

export function IssueIntelligencePage() {
  const { selectedRepoId } = useAppContext();
  const [issues, setIssues] = useState<IssueSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [stateFilter, setStateFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedIssue, setSelectedIssue] = useState<IssueSummary | null>(null);
  const [intel, setIntel] = useState<IssueIntelligenceBundle | null>(null);
  const [loadingIntel, setLoadingIntel] = useState(false);
  const [correctedCat, setCorrectedCat] = useState("Bug");
  const [feedbackNotice, setFeedbackNotice] = useState<string | null>(null);

  const loadIssues = async () => {
    if (!selectedRepoId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listIssues(selectedRepoId, {
        state: stateFilter || undefined,
        search: search || undefined,
        page,
        page_size: 15,
      });
      setIssues(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load issues.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadIssues();
  }, [selectedRepoId, page, stateFilter]);

  const inspectIssue = async (issue: IssueSummary) => {
    setSelectedIssue(issue);
    setIntel(null);
    setFeedbackNotice(null);
    setLoadingIntel(true);
    try {
      const bundle = await api.getIssueIntelligence(issue.id);
      setIntel(bundle);
      setCorrectedCat(bundle.classification.predicted_category);
      await loadIssues();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to compute issue intelligence.");
    } finally {
      setLoadingIntel(false);
    }
  };

  const submitCorrection = async (isAccurate: boolean) => {
    if (!intel || !selectedIssue) return;
    await api.submitFeedback({
      prediction_id: intel.classification.prediction_id,
      issue_id: selectedIssue.id,
      feedback_type: "classification_correction",
      original_prediction: intel.classification.predicted_category,
      corrected_value: isAccurate ? intel.classification.predicted_category : correctedCat,
      is_accurate: isAccurate,
      notes: isAccurate ? "Maintainer confirmed predicted category." : `Corrected to ${correctedCat}`,
    });
    setFeedbackNotice("Human review feedback saved to audit log.");
  };

  if (!selectedRepoId) return <EmptyRepoState />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Issue Intelligence</h1>
          <p className="mt-1 text-sm text-slate-400">
            Select an issue to run live classification, candidate duplicate search, and SHAP-explained resolution risk.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadIssues()}
              placeholder="Search issue titles..."
              className="rounded-lg border border-slate-700 bg-slate-900 py-2 pl-9 pr-3 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <select
            value={stateFilter}
            onChange={(e) => {
              setPage(1);
              setStateFilter(e.target.value);
            }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200"
          >
            <option value="">All States</option>
            <option value="open">Open</option>
            <option value="closed">Closed</option>
          </select>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={loadIssues} />}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 space-y-3">
          {loading ? (
            <LoadingState />
          ) : issues.length === 0 ? (
            <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">
              No issues match your current filter.
            </div>
          ) : (
            issues.map((issue) => (
              <div
                key={issue.id}
                onClick={() => inspectIssue(issue)}
                className={`cursor-pointer rounded-xl border p-4 transition-colors ${
                  selectedIssue?.id === issue.id
                    ? "border-indigo-500/60 bg-indigo-950/15"
                    : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-xs text-slate-400">
                      <span>#{issue.issue_number}</span>
                      <span className={issue.state === "open" ? "text-emerald-400" : "text-purple-400"}>
                        {issue.state}
                      </span>
                      <span>by @{issue.author_login}</span>
                    </div>
                    <h3 className="mt-1 text-sm font-semibold text-white">{issue.title}</h3>
                  </div>
                  {issue.html_url && (
                    <a
                      href={issue.html_url}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="text-slate-400 hover:text-indigo-300"
                    >
                      <ExternalLink className="h-4 w-4" />
                    </a>
                  )}
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <CategoryBadge
                    category={issue.predicted_category}
                    confidence={issue.classification_confidence}
                    needsReview={issue.needs_review}
                  />
                  <RiskBadge level={issue.risk_level} probability={issue.risk_probability} />
                </div>
              </div>
            ))
          )}

          {total > 15 && (
            <div className="flex items-center justify-between pt-2 text-xs text-slate-400">
              <span>
                Page {page} · {total} issues
              </span>
              <div className="flex gap-2">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="rounded border border-slate-700 px-3 py-1 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  disabled={page * 15 >= total}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded border border-slate-700 px-3 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="lg:col-span-5">
          {!selectedIssue ? (
            <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/30 p-8 text-center text-sm text-slate-400">
              <Sparkles className="mx-auto h-7 w-7 text-indigo-400" />
              <p className="mt-3">Click any issue on the left to compute live ML predictions and SHAP explanations.</p>
            </div>
          ) : loadingIntel ? (
            <LoadingState label="Running classification, duplicate retrieval, and SHAP risk..." />
          ) : intel ? (
            <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div>
                <h2 className="text-base font-bold text-white">#{selectedIssue.issue_number} Intelligence Report</h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Classifier: {intel.classification.model_version} · Risk: {intel.resolution_risk.model_version}
                </p>
              </div>

              <div className="rounded-lg bg-slate-950/70 p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-300">Classification</span>
                  <CategoryBadge
                    category={intel.classification.predicted_category}
                    confidence={intel.classification.confidence}
                    needsReview={intel.classification.needs_review}
                  />
                </div>
                <div className="flex items-center gap-2 pt-2">
                  <select
                    value={correctedCat}
                    onChange={(e) => setCorrectedCat(e.target.value)}
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={() => submitCorrection(true)}
                    className="rounded bg-emerald-600/20 px-2.5 py-1 text-xs text-emerald-300 hover:bg-emerald-600/30"
                  >
                    Confirm
                  </button>
                  <button
                    onClick={() => submitCorrection(false)}
                    className="rounded bg-amber-600/20 px-2.5 py-1 text-xs text-amber-300 hover:bg-amber-600/30"
                  >
                    Save Correction
                  </button>
                </div>
                {feedbackNotice && <p className="text-xs text-emerald-400">{feedbackNotice}</p>}
              </div>

              <div className="rounded-lg bg-slate-950/70 p-3.5 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-300">
                    {intel.resolution_risk.horizon_days}-Day Unresolved Risk
                  </span>
                  <RiskBadge
                    level={intel.resolution_risk.risk_level}
                    probability={intel.resolution_risk.unresolved_probability}
                  />
                </div>
                <div className="space-y-1.5 pt-1">
                  {intel.resolution_risk.explanation.top_features.slice(0, 4).map((f) => (
                    <div key={f.feature_name} className="flex items-center justify-between text-xs">
                      <span className="text-slate-300 truncate pr-2">{f.display_name}</span>
                      <span className={f.shap_value >= 0 ? "text-rose-400 font-mono" : "text-emerald-400 font-mono"}>
                        {f.shap_value >= 0 ? "+" : ""}
                        {f.shap_value.toFixed(3)}
                      </span>
                    </div>
                  ))}
                </div>
                <p className="text-[11px] text-slate-500 pt-1">{intel.resolution_risk.explanation.disclaimer}</p>
              </div>

              <div className="rounded-lg bg-slate-950/70 p-3.5 space-y-2">
                <span className="text-xs font-semibold text-slate-300">Candidate Similar Issues</span>
                {intel.duplicates.candidates.length === 0 ? (
                  <p className="text-xs text-slate-500">No historical matches exceeded similarity threshold.</p>
                ) : (
                  intel.duplicates.candidates.slice(0, 3).map((c) => (
                    <div key={c.issue_id} className="flex items-center justify-between text-xs">
                      <span className="truncate pr-2 text-slate-300">
                        #{c.issue_number} {c.title}
                      </span>
                      <span className="font-mono text-indigo-300">{Math.round(c.similarity_score * 100)}%</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
