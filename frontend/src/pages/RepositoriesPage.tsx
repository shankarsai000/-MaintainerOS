import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, FolderGit2, Link2, Plus, RefreshCw, ShieldCheck, Star } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { GitHubAccountRepoItem, RepositoryDetail } from "../api/types";
import { useAppContext } from "../context/AppContext";

export function RepositoriesPage() {
  const { auth, repositories, selectedRepoId, setSelectedRepoId, refreshRepositories } = useAppContext();
  const navigate = useNavigate();

  const [repoUrl, setRepoUrl] = useState("");
  const [maxIssues, setMaxIssues] = useState(100);
  const [verifyOwnership, setVerifyOwnership] = useState(Boolean(auth?.authenticated));
  const [runFullWorkflow, setRunFullWorkflow] = useState(true);
  const [myRepos, setMyRepos] = useState<GitHubAccountRepoItem[]>([]);
  const [loadingMyRepos, setLoadingMyRepos] = useState(false);

  const [connecting, setConnecting] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [connectedResult, setConnectedResult] = useState<RepositoryDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (auth?.authenticated) {
      setVerifyOwnership(true);
      setLoadingMyRepos(true);
      api
        .listMyGitHubRepos(50)
        .then(setMyRepos)
        .catch(() => setMyRepos([]))
        .finally(() => setLoadingMyRepos(false));
    } else {
      setVerifyOwnership(false);
      setMyRepos([]);
    }
  }, [auth?.authenticated]);

  const handleConnect = async (e: FormEvent) => {
    e.preventDefault();
    if (!repoUrl.trim()) return;
    setError(null);
    setConnectedResult(null);
    setConnecting(true);
    try {
      const repo = await api.connectRepository({
        repo_url: repoUrl.trim(),
        max_issues: maxIssues,
        verify_account_ownership: verifyOwnership,
        run_full_workflow: runFullWorkflow,
      });
      await refreshRepositories();
      setSelectedRepoId(repo.id);
      setConnectedResult(repo);
      setRepoUrl("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to connect repository.");
    } finally {
      setConnecting(false);
    }
  };

  const handleSeedDemo = async () => {
    if (!repoUrl.trim()) return;
    setError(null);
    setConnectedResult(null);
    setSeeding(true);
    try {
      const repo = await api.seedDemoIssues({
        repo_url: repoUrl.trim(),
        verify_account_ownership: verifyOwnership,
      });
      await refreshRepositories();
      setSelectedRepoId(repo.id);
      setConnectedResult(repo);
      setRepoUrl("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to populate sample issues.");
    } finally {
      setSeeding(false);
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
          Paste a GitHub repository link or select one from your logged-in GitHub account to ingest issues, verify
          account ownership, train/load ML models, and run the complete intelligence workflow.
        </p>
      </div>

      <form onSubmit={handleConnect} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        {auth?.authenticated && (
          <div>
            <label className="block text-xs font-medium text-slate-400">
              Quick-Select from Your GitHub Account (@{auth.user?.username})
            </label>
            <select
              value=""
              onChange={(e) => {
                if (e.target.value) setRepoUrl(e.target.value);
              }}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-200 focus:border-indigo-500 focus:outline-none"
            >
              <option value="">
                {loadingMyRepos
                  ? "Loading your GitHub repositories..."
                  : myRepos.length > 0
                  ? "Choose a repository belonging to your GitHub account..."
                  : "No repositories returned from GitHub API (paste link below)"}
              </option>
              {myRepos.map((r) => (
                <option key={r.github_repo_id} value={r.html_url}>
                  {r.full_name} {r.private ? "(private)" : "(public)"} — {r.open_issues_count} open issues
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-4 items-end">
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-400">GitHub Repository Link (URL or owner/name)</label>
            <div className="relative mt-1">
              <Link2 className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                placeholder="https://github.com/username/repository"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-sm text-white focus:border-indigo-500 focus:outline-none"
              />
            </div>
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
          <div className="flex flex-col sm:flex-row gap-2">
            <button
              type="submit"
              disabled={connecting || seeding || !repoUrl.trim()}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              {connecting ? "Running Workflow..." : "Connect & Run Workflow"}
            </button>
            {auth?.authenticated && (
              <button
                type="button"
                onClick={handleSeedDemo}
                disabled={connecting || seeding || !repoUrl.trim()}
                title="Creates 20 diverse sample issues (all categories, duplicates, risk profiles, comments & state changes) without pushing code"
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-3 py-2 text-xs font-medium text-indigo-200 hover:bg-indigo-500/20 disabled:opacity-50"
              >
                {seeding ? "Seeding 20 Issues..." : "Seed 20 Sample Issues"}
              </button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-6 pt-1 text-xs text-slate-300">
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={verifyOwnership}
              onChange={(e) => setVerifyOwnership(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            <span>
              Verify repository belongs to logged-in GitHub account
              {auth?.authenticated && auth.user ? ` (@${auth.user.username})` : " (requires sign-in)"}
            </span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={runFullWorkflow}
              onChange={(e) => setRunFullWorkflow(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            <span>Automatically execute full ML workflow (classify, embed, SHAP risk, health &amp; anomalies)</span>
          </label>
        </div>
      </form>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</div>
      )}

      {connectedResult && connectedResult.workflow_summary && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <CheckCircle2 className="h-5 w-5 text-emerald-400" />
              <h2 className="text-sm font-semibold text-white">
                Workflow Completed for {connectedResult.full_name}
              </h2>
              {connectedResult.ownership_verified && (
                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                  <ShieldCheck className="h-3 w-3" /> Account Ownership Verified
                </span>
              )}
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => navigate("/overview")}
                className="rounded-lg bg-emerald-600/20 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-600/30"
              >
                Open Overview
              </button>
              <button
                onClick={() => navigate("/issues")}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
              >
                Explore Issue Intelligence
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 text-xs">
            {connectedResult.seed_summary && (
              <div className="col-span-2 sm:col-span-5 rounded-lg border border-indigo-500/30 bg-indigo-950/20 px-3 py-2 text-indigo-200">
                GitHub Issues Populated: <strong>{connectedResult.seed_summary.issues_created_on_github}</strong> created
                ({connectedResult.seed_summary.skipped_existing} existing skipped,{" "}
                {connectedResult.seed_summary.comments_added} comments,{" "}
                {connectedResult.seed_summary.closed_count} closed,{" "}
                {connectedResult.seed_summary.reopened_count} reopened)
              </div>
            )}
            <div className="rounded-lg bg-slate-950/60 p-2.5">
              <p className="text-slate-400">Issues Analyzed</p>
              <p className="mt-1 text-base font-bold text-white">
                {connectedResult.workflow_summary.issues_analyzed}
              </p>
            </div>
            <div className="rounded-lg bg-slate-950/60 p-2.5">
              <p className="text-slate-400">Classifications</p>
              <p className="mt-1 text-base font-bold text-indigo-300">
                {connectedResult.workflow_summary.classifications_created}
              </p>
            </div>
            <div className="rounded-lg bg-slate-950/60 p-2.5">
              <p className="text-slate-400">Embeddings Indexed</p>
              <p className="mt-1 text-base font-bold text-sky-300">
                {connectedResult.workflow_summary.embeddings_indexed}
              </p>
            </div>
            <div className="rounded-lg bg-slate-950/60 p-2.5">
              <p className="text-slate-400">SHAP Risk Scores</p>
              <p className="mt-1 text-base font-bold text-amber-300">
                {connectedResult.workflow_summary.risk_explanations_created}
              </p>
            </div>
            <div className="rounded-lg bg-slate-950/60 p-2.5">
              <p className="text-slate-400">Health Periods / Anomalies</p>
              <p className="mt-1 text-base font-bold text-emerald-300">
                {connectedResult.workflow_summary.health_periods_computed} /{" "}
                {connectedResult.workflow_summary.anomalies_detected}
              </p>
            </div>
          </div>
        </div>
      )}

      {repositories.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/30 p-10 text-center text-slate-400">
          <FolderGit2 className="mx-auto h-9 w-9 text-slate-500" />
          <p className="mt-3 text-sm">
            No repositories connected yet. Paste a GitHub repository link above to verify ownership and run the ML
            workflow.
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
                  {syncingId === repo.id ? "Syncing & Analyzing..." : "Sync & Re-run Workflow"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
