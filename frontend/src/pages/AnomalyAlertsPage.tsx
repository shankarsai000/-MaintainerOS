import { useEffect, useState } from "react";
import { Check, RefreshCw } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { AnomalyRecord } from "../api/types";
import { SeverityBadge } from "../components/Badges";
import { EmptyRepoState, ErrorState, LoadingState } from "../components/States";
import { useAppContext } from "../context/AppContext";

export function AnomalyAlertsPage() {
  const { selectedRepoId } = useAppContext();
  const [anomalies, setAnomalies] = useState<AnomalyRecord[]>([]);
  const [disclaimer, setDisclaimer] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (!selectedRepoId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAnomalies(selectedRepoId);
      setAnomalies(res.items);
      setDisclaimer(res.disclaimer);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to run anomaly detection.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [selectedRepoId]);

  const acknowledge = async (id: string) => {
    await api.acknowledgeAnomaly(id);
    await load();
  };

  if (!selectedRepoId) return <EmptyRepoState />;
  if (loading) return <LoadingState label="Running Statistical MAD, Isolation Forest & VAE anomaly checks..." />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Repository Health Anomaly Alerts</h1>
          <p className="mt-1 text-sm text-slate-400">
            Detects statistical and multivariate deviations using Rolling MAD, Isolation Forest, and VAE reconstruction
            scoring.
          </p>
        </div>
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Re-evaluate
        </button>
      </div>

      {disclaimer && (
        <p className="rounded-lg border border-amber-500/20 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {disclaimer}
        </p>
      )}

      {anomalies.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
          No statistical or multivariate health anomalies detected across the repository's tracked periods.
        </div>
      ) : (
        <div className="space-y-3">
          {anomalies.map((a) => (
            <div key={a.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <SeverityBadge severity={a.severity} />
                  <span className="font-semibold text-white">{a.metric_name}</span>
                  <span className="text-xs text-slate-400">{new Date(a.detected_at).toLocaleDateString()}</span>
                </div>
                {a.is_acknowledged ? (
                  <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
                    <Check className="h-3.5 w-3.5" /> Acknowledged
                  </span>
                ) : (
                  <button
                    onClick={() => acknowledge(a.id)}
                    className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 text-xs text-slate-200 hover:bg-slate-700"
                  >
                    Acknowledge Alert
                  </button>
                )}
              </div>
              <p className="mt-3 text-sm text-slate-300">{a.diagnostic_context}</p>
              <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-400">
                <span>Observed: {a.observed_value}</span>
                <span>Baseline Median: {a.baseline_median}</span>
                <span>
                  Expected Range: [{a.expected_min}, {a.expected_max}]
                </span>
                <span>Score: {a.anomaly_score}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
