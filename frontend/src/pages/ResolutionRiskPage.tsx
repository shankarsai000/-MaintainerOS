import { FormEvent, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ShieldAlert } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { RiskPredictionResult } from "../api/types";
import { RiskBadge } from "../components/Badges";
import { EmptyRepoState, ErrorState } from "../components/States";
import { useAppContext } from "../context/AppContext";

export function ResolutionRiskPage() {
  const { selectedRepoId } = useAppContext();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [horizonDays, setHorizonDays] = useState(30);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<RiskPredictionResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!selectedRepoId) return <EmptyRepoState />;

  const handlePredict = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.predictRisk({
        repository_id: selectedRepoId,
        title: title.trim(),
        body,
        horizon_days: horizonDays,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Resolution risk scoring failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Resolution Risk Dashboard</h1>
        <p className="mt-1 text-sm text-slate-400">
          Predict the probability an issue remains unresolved past the horizon using point-in-time leak-free features and
          inspect real SHAP feature attributions.
        </p>
      </div>

      <form onSubmit={handlePredict} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div className="grid gap-4 sm:grid-cols-4">
          <div className="sm:col-span-3">
            <label className="block text-xs font-medium text-slate-400">Candidate Issue Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Intermittent memory leak in async worker pool under high concurrency"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400">Horizon (Days)</label>
            <input
              type="number"
              min={7}
              max={90}
              value={horizonDays}
              onChange={(e) => setHorizonDays(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
        </div>
        <textarea
          rows={3}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          placeholder="Issue body or diagnostic trace..."
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <button
          type="submit"
          disabled={loading || !title.trim()}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <ShieldAlert className="h-4 w-4" />
          {loading ? "Computing Risk & SHAP..." : "Score Resolution Risk"}
        </button>
      </form>

      {error && <ErrorState message={error} />}

      {result && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">Local SHAP Feature Attribution</h2>
              <RiskBadge level={result.risk_level} probability={result.unresolved_probability} />
            </div>
            <p className="text-xs text-slate-400">
              Model: {result.model_version} ({result.model_type}) · Method: {result.explanation.method} ·{" "}
              {result.latency_ms} ms
            </p>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={result.explanation.top_features} layout="vertical" margin={{ left: 30 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" stroke="#94a3b8" fontSize={11} />
                  <YAxis dataKey="display_name" type="category" width={160} stroke="#cbd5e1" fontSize={11} />
                  <Tooltip contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155" }} />
                  <Bar dataKey="shap_value" radius={[0, 4, 4, 0]}>
                    {result.explanation.top_features.map((entry) => (
                      <Cell key={entry.feature_name} fill={entry.shap_value >= 0 ? "#fb7185" : "#34d399"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="text-xs text-slate-400">{result.explanation.disclaimer}</p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
            <h2 className="text-base font-semibold text-white">Global Model Feature Importance (Mean |SHAP|)</h2>
            {result.explanation.global_top_features.length === 0 ? (
              <p className="text-sm text-slate-400">No global SHAP summary recorded for this model version.</p>
            ) : (
              <div className="space-y-2.5">
                {result.explanation.global_top_features.slice(0, 8).map((gf) => (
                  <div
                    key={gf.feature_name}
                    className="flex items-center justify-between rounded-lg bg-slate-950/60 px-3 py-2 text-xs"
                  >
                    <span className="text-slate-200">{gf.display_name}</span>
                    <span className="font-mono text-indigo-300">{gf.mean_abs_shap.toFixed(4)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
