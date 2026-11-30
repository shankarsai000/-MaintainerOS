import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FolderGit2, Plus, RefreshCw, Star } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useAppContext } from "../context/AppContext";

export function RepositoriesPage() {
  const { repositories, selectedRepoId, setSelectedRepoId, refreshRepositories } = useAppContext();
  const navigate = useNavigate();
  const [owner, setOwner] = useState("");
  const [name, setName] = useState("");
  const [maxIssues, setMaxIssues] = useState(100);
  const [connecting, setConnecting] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleConnect = async (e: FormEvent) => {
    e.preventDefault();
    if (!owner.trim() || !name.trim()) return;
    setError(null);
    setConnecting(true);
    try {
      const repo = await api.connectRepository(owner.trim(), name.trim(), maxIssues);
      await refreshRepositories();
      setSelectedRepoId(repo.id);
      setOwner("");
      setName("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to connect repository.");
    } finally {
      setConnecting(false);
    }
  };

  const handleSync = async (repoId: string) => {
    setError(null);
    setSyncingId(repoId);
    try {
      await api.syncRepository(repoId, 100);
      await refreshRepositories();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Repository sync failed.");
    } finally {
      setSyncingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Repositories</h1>
        <p className="mt-1 text-sm text-slate-400">
          Connect real GitHub repositories, inspect sync status, and trigger incremental issue ingestion.
        </p>
      </div>

      <form
        onSubmit={handleConnect}
        className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 grid gap-4 sm:grid-cols-4 items-end"
      >
        <div>
          <label className="block text-xs font-medium text-slate-400">GitHub Owner / Org</label>
          <input
            type="text"
            value={owner}
            onChange={(e) => setOwner(e.target.value)}
            placeholder="e.g. tiangolo"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-400">Repository Name</label>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. fastapi"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-400">Initial Issues Limit</label>
          <input
            type="number"
            min={10}
            max={500}
            value={maxIssues}
            onChange={(e) => setMaxIssues(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={connecting || !owner.trim() || !name.trim()}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          {connecting ? "Connecting & Syncing..." : "Connect Repository"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</div>
      )}

      {repositories.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/30 p-10 text-center text-slate-400">
          <FolderGit2 className="mx-auto h-9 w-9 text-slate-500" />
          <p className="mt-3 text-sm">
            No repositories connected yet. Enter a GitHub owner and repository name above to start syncing.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {repositories.map((repo) => (
            <div
              key={repo.id}
              className={`rounded-xl border p-5 transition-colors ${
                repo.id === selectedRepoId
                  ? "border-indigo-500/50 bg-indigo-950/10"
                  : "border-slate-800 bg-slate-900/60"
              }`}
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h3 className="text-base font-semibold text-white">{repo.full_name}</h3>
                  <p className="mt-1 text-xs text-slate-400 line-clamp-2">
                    {repo.description || "No repository description."}
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
                  <Star className="h-3 w-3 text-amber-400" />
                  {repo.stars_count.toLocaleString()}
                </span>
              </div>

              <div className="mt-4 grid grid-cols-3 gap-2 text-center rounded-lg bg-slate-950/60 p-3">
                <div>
                  <p className="text-xs text-slate-400">Ingested</p>
                  <p className="text-sm font-semibold text-white">{repo.total_ingested_issues}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-400">Open</p>
                  <p className="text-sm font-semibold text-amber-300">{repo.open_ingested_issues}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-400">Sync Status</p>
                  <p className="text-sm font-semibold text-emerald-300">{repo.latest_sync_status || "ready"}</p>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2">
                <button
                  onClick={() => {
                    setSelectedRepoId(repo.id);
                    navigate("/overview");
                  }}
                  className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700"
                >
                  Inspect Overview
                </button>
                <button
                  onClick={() => handleSync(repo.id)}
                  disabled={syncingId === repo.id}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncingId === repo.id ? "animate-spin" : ""}`} />
                  {syncingId === repo.id ? "Syncing..." : "Sync Issues"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
