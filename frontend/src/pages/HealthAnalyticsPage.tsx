import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, ApiError } from "../api/client";
import type { RepositoryHealthData } from "../api/types";
import { EmptyRepoState, ErrorState, LoadingState } from "../components/States";
import { useAppContext } from "../context/AppContext";

export function HealthAnalyticsPage() {
  const { selectedRepoId } = useAppContext();
  const [granularity, setGranularity] = useState<"weekly" | "daily">("weekly");
  const [data, setData] = useState<RepositoryHealthData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (!selectedRepoId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getHealth(selectedRepoId, granularity);
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load repository health analytics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedRepoId, granularity]);

  if (!selectedRepoId) return <EmptyRepoState />;
  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return null;

  const chartData = data.timeseries.map((pt) => ({
    period: new Date(pt.period_start).toLocaleDateString(),
    opened: pt.opened_issues_count,
    closed: pt.closed_issues_count,
    backlog: pt.backlog_size,
    bugs: pt.bug_report_count,
    medianHours: pt.median_resolution_hours ?? 0,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Repository Health Analytics</h1>
          <p className="mt-1 text-sm text-slate-400">
            Time-series issue throughput, backlog trajectory, and median resolution time derived from persisted snapshots.
          </p>
        </div>
        <select
          value={granularity}
          onChange={(e) => setGranularity(e.target.value as "weekly" | "daily")}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200"
        >
          <option value="weekly">Weekly Granularity</option>
          <option value="daily">Daily Granularity</option>
        </select>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Ingested Issues", value: data.summary.total_ingested_issues },
          { label: "Current Open Issues", value: data.summary.current_open_issues },
          { label: "Latest Backlog Size", value: data.summary.latest_backlog_size },
          {
            label: "Avg Median Resolution",
            value:
              data.summary.average_median_resolution_hours != null
                ? `${data.summary.average_median_resolution_hours} hrs`
                : "N/A",
          },
        ].map((kpi) => (
          <div key={kpi.label} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs text-slate-400">{kpi.label}</p>
            <p className="mt-2 text-xl font-bold text-white">{kpi.value}</p>
          </div>
        ))}
      </div>

      {chartData.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
          Not enough historical issue timestamps to chart repository health yet. Sync more issues first.
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <h2 className="text-base font-semibold text-white">Opened vs. Closed Issues</h2>
            <div className="mt-4 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="period" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155" }} />
                  <Legend />
                  <Line type="monotone" dataKey="opened" stroke="#6366f1" strokeWidth={2} name="Opened" />
                  <Line type="monotone" dataKey="closed" stroke="#10b981" strokeWidth={2} name="Closed" />
                  <Line type="monotone" dataKey="bugs" stroke="#f43f5e" strokeWidth={2} name="Bugs" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <h2 className="text-base font-semibold text-white">Cumulative Backlog Size</h2>
            <div className="mt-4 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="period" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155" }} />
                  <Area type="monotone" dataKey="backlog" stroke="#f59e0b" fill="#f59e0b" fillOpacity={0.18} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
