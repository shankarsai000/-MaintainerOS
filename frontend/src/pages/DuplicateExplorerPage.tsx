import { FormEvent, useState } from "react";
import { CopyCheck, ExternalLink, Search } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { DuplicateSearchResult } from "../api/types";
import { EmptyRepoState, ErrorState } from "../components/States";
import { useAppContext } from "../context/AppContext";

export function DuplicateExplorerPage() {
  const { selectedRepoId } = useAppContext();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [topK, setTopK] = useState(5);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<DuplicateSearchResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  if (!selectedRepoId) return <EmptyRepoState />;

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setLoading(true);
    setError(null);
    setSavedMsg(null);
    try {
      const res = await api.findDuplicates({
        repository_id: selectedRepoId,
        title: title.trim(),
        body,
        top_k: topK,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to run duplicate retrieval.");
    } finally {
      setLoading(false);
    }
  };

  const handleFeedback = async (candidateNumber: number, confirmed: boolean) => {
    if (!result) return;
    await api.submitFeedback({
      prediction_id: result.prediction_id,
      feedback_type: confirmed ? "duplicate_confirmation" : "duplicate_rejection",
      original_prediction: `#${candidateNumber}`,
      corrected_value: confirmed ? "confirmed_duplicate" : "not_duplicate",
      is_accurate: confirmed,
    });
    setSavedMsg(`Recorded human review for candidate #${candidateNumber}.`);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Duplicate Issue Explorer</h1>
        <p className="mt-1 text-sm text-slate-400">
          Retrieve semantically similar historical issues using L2-normalized embeddings and cosine similarity. Candidate
          matches require maintainer verification and never auto-close issues.
        </p>
      </div>

      <form onSubmit={handleSearch} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div className="grid gap-4 sm:grid-cols-4">
          <div className="sm:col-span-3">
            <label className="block text-xs font-medium text-slate-400">Issue Title Query</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Enter an issue title or symptom description..."
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400">Top-K Candidates</label>
            <input
              type="number"
              min={1}
              max={20}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-400">Issue Body / Error Details (Optional)</label>
          <textarea
            rows={3}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Paste stack trace or steps to reproduce..."
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={loading || !title.trim()}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <Search className="h-4 w-4" />
          {loading ? "Searching Vector Index..." : "Retrieve Candidate Matches"}
        </button>
      </form>

      {error && <ErrorState message={error} />}
      {savedMsg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-3 text-xs text-emerald-300">
          {savedMsg}
        </div>
      )}

      {result && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <CopyCheck className="h-4 w-4 text-indigo-400" />
              Top {result.candidates.length} Candidate Matches
            </div>
            <span className="text-xs text-slate-400">
              Model: {result.model_version} · {result.latency_ms} ms
            </span>
          </div>

          <p className="rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            {result.disclaimer}
          </p>

          {result.candidates.length === 0 ? (
            <p className="text-sm text-slate-400">No historical issues exceeded the minimum similarity threshold.</p>
          ) : (
            <div className="space-y-3">
              {result.candidates.map((cand) => (
                <div
                  key={cand.issue_id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-xs text-slate-400">
                      <span>#{cand.issue_number}</span>
                      <span>{cand.state}</span>
                      <span>{new Date(cand.github_created_at).toLocaleDateString()}</span>
                    </div>
                    <p className="mt-1 text-sm font-medium text-white">{cand.title}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-indigo-500/15 px-3 py-1 text-xs font-semibold text-indigo-300">
                      {Math.round(cand.similarity_score * 100)}% similarity
                    </span>
                    <button
                      onClick={() => handleFeedback(cand.issue_number, true)}
                      className="rounded border border-emerald-500/30 px-2.5 py-1 text-xs text-emerald-300 hover:bg-emerald-500/10"
                    >
                      Confirm
                    </button>
                    <button
                      onClick={() => handleFeedback(cand.issue_number, false)}
                      className="rounded border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
                    >
                      Reject
                    </button>
                    {cand.html_url && (
                      <a
                        href={cand.html_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-slate-400 hover:text-white"
                      >
                        <ExternalLink className="h-4 w-4" />
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
