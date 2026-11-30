import { useEffect, useState } from "react";
import { Server } from "lucide-react";
import { api } from "../api/client";
import { useAppContext } from "../context/AppContext";

export function SettingsPage() {
  const { auth } = useAppContext();
  const [readiness, setReadiness] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    api.getReadiness().then(setReadiness).catch(() => setReadiness(null));
  }, []);

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-white">Platform Settings & Readiness</h1>
        <p className="mt-1 text-sm text-slate-400">
          Inspect live backend readiness, active production model versions, and security configuration status.
        </p>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Server className="h-4 w-4 text-indigo-400" />
          Backend Readiness & Active Production Models
        </div>
        {readiness ? (
          <pre className="overflow-x-auto rounded-lg bg-slate-950 p-4 text-xs text-emerald-300">
            {JSON.stringify(readiness, null, 2)}
          </pre>
        ) : (
          <p className="text-xs text-rose-300">Unable to reach /ready endpoint.</p>
        )}
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-2 text-xs text-slate-300">
        <h2 className="text-sm font-semibold text-white">Security & Governance Policies</h2>
        <p>OAuth Configured: {auth?.oauth_configured ? "Yes" : "No (Using PAT or public mode)"}</p>
        <p>Authenticated Session: {auth?.authenticated ? `@${auth.user?.username}` : "Not signed in"}</p>
        <p>
          Automated Action Policy: MaintainerOS never closes, labels, or modifies GitHub issues automatically based
          solely on ML predictions.
        </p>
      </div>
    </div>
  );
}
