import { useEffect, useState } from "react";
import { ArrowUpCircle, RotateCcw } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { DriftReport, ExperimentRecord, ModelVersionRecord, MonitoringOverview } from "../api/types";
import { ErrorState, LoadingState } from "../components/States";

export function ModelMonitoringPage() {
  const [overview, setOverview] = useState<MonitoringOverview | null>(null);
  const [models, setModels] = useState<ModelVersionRecord[]>([]);
  const [experiments, setExperiments] = useState<ExperimentRecord[]>([]);
  const [drift, setDrift] = useState<DriftReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, modRes, dr] = await Promise.all([
        api.getMonitoringOverview(),
        api.getMonitoringModels(),
        api.getMonitoringDrift(),
      ]);
      setOverview(ov);
      setModels(modRes.models);
      setExperiments(modRes.experiments);
      setDrift(dr);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load monitoring telemetry.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handlePromote = async (id: string) => {
    try {
      await api.promoteModel(id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Promotion failed.");
    }
  };

  const handleRollback = async (id: string) => {
    try {
      await api.rollbackModel(id);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Rollback failed.");
    }
  };

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Model Monitoring, Drift & Registry</h1>
        <p className="mt-1 text-sm text-slate-400">
          Operational SLIs, MLflow experiment provenance, model promotion/rollback controls, and statistical drift
          diagnostics.
        </p>
      </div>

      {overview && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {[
            { label: "Total API Requests", value: overview.total_requests },
            { label: "p95 Latency", value: `${overview.p95_latency_ms} ms` },
            { label: "Error Rate", value: `${(overview.error_rate * 100).toFixed(2)}%` },
            { label: "Total Predictions", value: overview.total_predictions },
            {
              label: "Human Agreement",
              value:
                overview.feedback_agreement_rate != null
                  ? `${Math.round(overview.feedback_agreement_rate * 100)}%`
                  : "No reviews",
            },
          ].map((item) => (
            <div key={item.label} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <p className="text-xs text-slate-400">{item.label}</p>
              <p className="mt-2 text-xl font-bold text-white">{item.value}</p>
            </div>
          ))}
        </div>
      )}

      {drift && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white">Statistical Drift & Realized Performance</h2>
          <p className="text-xs text-slate-400">{drift.concept_drift_note}</p>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Data Drift (PSI)</h3>
              {drift.data_drift.length === 0 ? (
                <p className="text-xs text-slate-500">Need &ge; 10 risk predictions to compute reference vs current PSI.</p>
              ) : (
                drift.data_drift.map((d) => (
                  <div key={d.feature_or_target} className="rounded-lg bg-slate-950/60 p-3 text-xs">
                    <div className="flex justify-between font-medium text-white">
                      <span>{d.feature_or_target}</span>
                      <span className={d.is_drifted ? "text-amber-400" : "text-emerald-400"}>
                        PSI: {d.statistic_value} (thresh {d.threshold})
                      </span>
                    </div>
                    <p className="mt-1 text-slate-400">{d.interpretation}</p>
                  </div>
                ))
              )}
            </div>

            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Prediction Drift (KS Test)
              </h3>
              {drift.prediction_drift.length === 0 ? (
                <p className="text-xs text-slate-500">Need &ge; 10 predictions per window for KS test.</p>
              ) : (
                drift.prediction_drift.map((d) => (
                  <div key={d.feature_or_target} className="rounded-lg bg-slate-950/60 p-3 text-xs">
                    <div className="flex justify-between font-medium text-white">
                      <span>{d.feature_or_target}</span>
                      <span className={d.is_drifted ? "text-amber-400" : "text-emerald-400"}>
                        p={d.statistic_value} (alpha {d.threshold})
                      </span>
                    </div>
                    <p className="mt-1 text-slate-400">{d.interpretation}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <h2 className="text-base font-semibold text-white">Registered Model Versions</h2>
        {models.length === 0 ? (
          <p className="mt-4 text-sm text-slate-400">
            No model artifacts registered yet. Run <code className="text-indigo-300">scripts/train_all_models.py</code>.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Model</th>
                  <th className="py-2 pr-4">Type</th>
                  <th className="py-2 pr-4">Version</th>
                  <th className="py-2 pr-4">Stage</th>
                  <th className="py-2 pr-4">Dataset</th>
                  <th className="py-2 pr-4">Key Metrics</th>
                  <th className="py-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {models.map((m) => (
                  <tr key={m.id}>
                    <td className="py-2.5 pr-4 font-medium text-white">{m.model_name}</td>
                    <td className="py-2.5 pr-4 text-slate-300">{m.model_type}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">{m.version}</td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium ${
                          m.stage === "production"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : m.stage === "candidate"
                            ? "bg-indigo-500/15 text-indigo-300"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {m.stage}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-400">{m.dataset_version}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">
                      {Object.entries(m.metrics_json)
                        .filter(([, v]) => typeof v === "number")
                        .slice(0, 3)
                        .map(([k, v]) => `${k}=${v}`)
                        .join(", ")}
                    </td>
                    <td className="py-2.5 flex gap-2">
                      {m.stage === "candidate" && (
                        <button
                          onClick={() => handlePromote(m.id)}
                          className="inline-flex items-center gap-1 rounded bg-indigo-600/20 px-2 py-1 text-indigo-300 hover:bg-indigo-600/30"
                        >
                          <ArrowUpCircle className="h-3.5 w-3.5" /> Promote
                        </button>
                      )}
                      {m.stage === "archived" && (
                        <button
                          onClick={() => handleRollback(m.id)}
                          className="inline-flex items-center gap-1 rounded bg-amber-600/20 px-2 py-1 text-amber-300 hover:bg-amber-600/30"
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Rollback
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {experiments.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h2 className="text-base font-semibold text-white">MLflow Experiment Runs</h2>
          <div className="mt-3 space-y-2 text-xs">
            {experiments.slice(0, 8).map((exp) => (
              <div
                key={exp.id}
                className="flex flex-wrap items-center justify-between rounded-lg bg-slate-950/60 px-3 py-2"
              >
                <div>
                  <span className="font-medium text-white">{exp.experiment_name}</span>
                  <span className="ml-2 text-indigo-300">{exp.model_family}</span>
                  <span className="ml-2 text-slate-500">run:{exp.mlflow_run_id.slice(0, 8)}</span>
                </div>
                <div className="text-slate-400">
                  {exp.validation_strategy} · seed={exp.random_seed} · {exp.training_duration_sec.toFixed(2)}s
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
