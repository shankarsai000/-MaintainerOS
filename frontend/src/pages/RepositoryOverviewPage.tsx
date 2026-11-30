import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { RefreshCw } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { RepositoryDetail } from "../api/types";
import { EmptyRepoState, ErrorState, LoadingState } from "../components/States";
import { useAppContext } from "../context/AppContext";

export function RepositoryOverviewPage() {
  const { selectedRepoId } = useAppContext();
  const [detail, setDetail] = useState<RepositoryDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (!selectedRepoId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getRepositoryDetail(selectedRepoId);
      setDetail(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load repository overview.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedRepoId]);

  if (!selectedRepoId) return <EmptyRepoState />;
  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!detail) return null;

  const categoryData = Object.entries(detail.category_breakdown).map(([name, count]) => ({
    category: name,
    count,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">{detail.full_name}</h1>
          <p className="mt-1 text-sm text-slate-400">{detail.description || "Repository intelligence summary"}</p>
        </div>
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Ingested Issues", value: detail.total_ingested_issues },
          { label: "Open Ingested Issues", value: detail.open_ingested_issues },
          { label: "High-Risk Issues Flagged", value: detail.high_risk_count },
          {
            label: "Last Synced",
            value: detail.last_synced_at ? new Date(detail.last_synced_at).toLocaleString() : "Never",
          },
        ].map((card) => (
          <div key={card.label} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs font-medium text-slate-400">{card.label}</p>
            <p className="mt-2 text-xl font-bold text-white">{card.value}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-base font-semibold text-white">Predicted Issue Categories</h2>
          {categoryData.length === 0 ? (
            <p className="mt-6 text-sm text-slate-400">
              No issue classifications recorded yet for this repository. Inspect issues in Issue Intelligence to run
              model predictions.
            </p>
          ) : (
            <div className="mt-4 h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="category" stroke="#94a3b8" fontSize={12} />
                  <YAxis stroke="#94a3b8" fontSize={12} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155" }} />
                  <Bar dataKey="count" fill="#6366f1" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-base font-semibold text-white">Recent Sync Jobs</h2>
          {detail.recent_sync_jobs.length === 0 ? (
            <p className="mt-4 text-sm text-slate-400">No synchronization jobs recorded yet.</p>
          ) : (
            <div className="mt-4 space-y-2.5">
              {detail.recent_sync_jobs.slice(0, 6).map((job) => (
                <div
                  key={job.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-medium text-slate-200">{job.job_type}</span>
                    <span className="ml-2 text-slate-500">
                      {new Date(job.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-slate-400">
                      {job.issues_fetched} fetched / {job.issues_created} new
                    </span>
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">{job.status}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
