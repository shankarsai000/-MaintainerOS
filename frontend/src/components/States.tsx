import { AlertCircle, FolderGit2, Loader2 } from "lucide-react";
import { Link } from "react-router-dom";

export function LoadingState({ label = "Loading live backend data..." }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-slate-800 bg-slate-900/60 p-12 text-slate-400">
      <Loader2 className="h-7 w-7 animate-spin text-indigo-400" />
      <p className="mt-3 text-sm">{label}</p>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-6 text-rose-200">
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
        <div className="flex-1">
          <h3 className="text-sm font-semibold">Unable to load data</h3>
          <p className="mt-1 text-sm text-rose-300/90">{message}</p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/20"
            >
              Retry request
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function EmptyRepoState() {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-12 text-center">
      <FolderGit2 className="h-10 w-10 text-indigo-400" />
      <h3 className="mt-4 text-lg font-semibold text-slate-100">No GitHub repository connected yet</h3>
      <p className="mt-2 max-w-md text-sm text-slate-400">
        MaintainerOS never generates fake charts or synthetic repositories. Connect a real GitHub repository to ingest
        issues, compute health metrics, and run explainable ML predictions.
      </p>
      <Link
        to="/repositories"
        className="mt-5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
      >
        Connect a Repository
      </Link>
    </div>
  );
}
