import { FormEvent, useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { FeedbackRecord } from "../api/types";
import { ErrorState, LoadingState } from "../components/States";

export function FeedbackReviewPage() {
  const [items, setItems] = useState<FeedbackRecord[]>([]);
  const [agreementRate, setAgreementRate] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [feedbackType, setFeedbackType] = useState("classification_correction");
  const [originalPred, setOriginalPred] = useState("");
  const [correctedVal, setCorrectedVal] = useState("");
  const [isAccurate, setIsAccurate] = useState(true);
  const [notes, setNotes] = useState("");

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listFeedback();
      setItems(res.items);
      setAgreementRate(res.agreement_rate);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load feedback history.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!originalPred.trim() || !correctedVal.trim()) return;
    await api.submitFeedback({
      feedback_type: feedbackType,
      original_prediction: originalPred.trim(),
      corrected_value: correctedVal.trim(),
      is_accurate: isAccurate,
      notes: notes || undefined,
    });
    setOriginalPred("");
    setCorrectedVal("");
    setNotes("");
    await load();
  };

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Human Feedback & Review</h1>
          <p className="mt-1 text-sm text-slate-400">
            Track maintainer confirmations and corrections to measure model agreement and guide future retraining.
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-2 text-sm">
          <span className="text-slate-400">Agreement Rate: </span>
          <span className="font-bold text-white">
            {agreementRate != null ? `${Math.round(agreementRate * 100)}%` : "N/A"}
          </span>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 grid gap-4 sm:grid-cols-5 items-end">
        <div>
          <label className="block text-xs text-slate-400">Feedback Type</label>
          <select
            value={feedbackType}
            onChange={(e) => setFeedbackType(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
          >
            <option value="classification_correction">Classification Correction</option>
            <option value="duplicate_confirmation">Duplicate Confirmation</option>
            <option value="duplicate_rejection">Duplicate Rejection</option>
            <option value="risk_assessment_review">Risk Assessment Review</option>
            <option value="anomaly_review">Anomaly Review</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400">Original Prediction</label>
          <input
            type="text"
            value={originalPred}
            onChange={(e) => setOriginalPred(e.target.value)}
            placeholder="e.g. Bug"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400">Reviewed / Corrected Value</label>
          <input
            type="text"
            value={correctedVal}
            onChange={(e) => setCorrectedVal(e.target.value)}
            placeholder="e.g. Support"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400">Accurate?</label>
          <select
            value={String(isAccurate)}
            onChange={(e) => setIsAccurate(e.target.value === "true")}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
          >
            <option value="true">Yes (Confirmed)</option>
            <option value="false">No (Corrected)</option>
          </select>
        </div>
        <button
          type="submit"
          className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
        >
          Submit Review
        </button>
      </form>

      <div className="space-y-2.5">
        {items.length === 0 ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-8 text-center text-sm text-slate-400">
            No human review feedback recorded yet.
          </div>
        ) : (
          items.map((fb) => (
            <div
              key={fb.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3 text-xs"
            >
              <div className="flex items-center gap-3">
                {fb.is_accurate ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                ) : (
                  <XCircle className="h-4 w-4 text-amber-400" />
                )}
                <span className="font-medium text-white">{fb.feedback_type}</span>
                <span className="text-slate-400">
                  {fb.original_prediction} &rarr; <strong className="text-slate-200">{fb.corrected_value}</strong>
                </span>
                {fb.notes && <span className="text-slate-500">({fb.notes})</span>}
              </div>
              <span className="text-slate-500">{new Date(fb.created_at).toLocaleString()}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
