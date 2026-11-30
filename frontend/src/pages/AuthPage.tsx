import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useAppContext } from "../context/AppContext";

export function AuthPage() {
  const { auth, refreshAuth } = useAppContext();
  const navigate = useNavigate();
  const [pat, setPat] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleOAuth = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.startOAuth("/repositories");
      if (res.authorization_url) {
        window.location.href = res.authorization_url;
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to initiate GitHub OAuth flow.");
    } finally {
      setLoading(false);
    }
  };

  const handlePatSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!pat.trim()) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.loginWithPat(pat.trim());
      if (res.access_token) {
        localStorage.setItem("maintaineros_token", res.access_token);
      }
      await refreshAuth();
      navigate("/repositories");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Token verification failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    await api.logout();
    localStorage.removeItem("maintaineros_token");
    await refreshAuth();
  };

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">GitHub Authentication</h1>
        <p className="mt-1 text-sm text-slate-400">
          Connect your GitHub identity using OAuth 2.0 or a least-privilege Personal Access Token. Tokens are encrypted
          with Fernet at rest and never exposed to the browser after authentication.
        </p>
      </div>

      {auth?.authenticated && auth.user && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <ShieldCheck className="h-6 w-6 text-emerald-400" />
              <div>
                <p className="font-semibold text-white">Signed in as @{auth.user.username}</p>
                <p className="text-xs text-slate-400">GitHub User ID: {auth.user.github_user_id}</p>
              </div>
            </div>
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200">{error}</div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-white">Option 1: GitHub OAuth 2.0</h2>
          <p className="mt-1 text-xs text-slate-400">
            Status: {auth?.oauth_configured ? "Configured on server" : "OAuth App client ID/secret not configured in .env"}
          </p>
          <button
            onClick={handleOAuth}
            disabled={loading}
            className="mt-3 w-full rounded-lg bg-slate-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-50"
          >
            Continue with GitHub OAuth
          </button>
        </div>

        <hr className="border-slate-800" />

        <form onSubmit={handlePatSubmit} className="space-y-3">
          <h2 className="text-base font-semibold text-white">Option 2: Least-Privilege Personal Access Token</h2>
          <p className="text-xs text-slate-400">
            Recommended scopes: <code className="text-indigo-300">read:user</code> and{" "}
            <code className="text-indigo-300">public_repo</code> (or read-only Issues metadata).
          </p>
          <div className="flex gap-2">
            <div className="relative flex-1">
              <KeyRound className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="password"
                value={pat}
                onChange={(e) => setPat(e.target.value)}
                placeholder="ghp_... or github_pat_..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-9 pr-3 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading || !pat.trim()}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              Verify & Sign In
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
