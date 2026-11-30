import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  CopyCheck,
  FolderGit2,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  MessageSquarePlus,
  Settings,
  ShieldAlert,
} from "lucide-react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { useAppContext } from "../context/AppContext";

const NAV_ITEMS = [
  { to: "/overview", label: "Repository Overview", icon: LayoutDashboard },
  { to: "/repositories", label: "Repositories", icon: FolderGit2 },
  { to: "/issues", label: "Issue Intelligence", icon: Bot },
  { to: "/duplicates", label: "Duplicate Explorer", icon: CopyCheck },
  { to: "/risk", label: "Resolution Risk", icon: ShieldAlert },
  { to: "/health", label: "Health Analytics", icon: BarChart3 },
  { to: "/anomalies", label: "Anomaly Alerts", icon: AlertTriangle },
  { to: "/monitoring", label: "Model Monitoring", icon: Activity },
  { to: "/feedback", label: "Feedback & Review", icon: MessageSquarePlus },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppLayout() {
  const { auth, repositories, selectedRepoId, setSelectedRepoId } = useAppContext();

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-slate-900/50 md:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-slate-800 px-5">
          <GitBranch className="h-6 w-6 text-indigo-400" />
          <Link to="/" className="text-lg font-bold tracking-tight text-white">
            Maintainer<span className="text-indigo-400">OS</span>
          </Link>
        </div>

        <div className="border-b border-slate-800/70 p-4">
          <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Active Repository
          </label>
          <select
            value={selectedRepoId || ""}
            onChange={(e) => setSelectedRepoId(e.target.value || null)}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            {repositories.length === 0 ? (
              <option value="">No repository connected</option>
            ) : (
              repositories.map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.full_name} ({repo.total_ingested_issues})
                </option>
              ))
            )}
          </select>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800 p-4">
          {auth?.authenticated && auth.user ? (
            <div className="flex items-center gap-2.5">
              {auth.user.avatar_url ? (
                <img src={auth.user.avatar_url} alt={auth.user.username} className="h-8 w-8 rounded-full" />
              ) : (
                <div className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold">
                  {auth.user.username.slice(0, 2).toUpperCase()}
                </div>
              )}
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-slate-200">@{auth.user.username}</p>
                <p className="text-[11px] text-emerald-400">Authenticated</p>
              </div>
            </div>
          ) : (
            <Link
              to="/auth"
              className="flex items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Sign in with GitHub
            </Link>
          )}
        </div>
      </aside>

      <div className="flex flex-1 flex-col min-w-0">
        <header className="flex h-14 items-center justify-between border-b border-slate-800/80 bg-slate-900/30 px-6 md:hidden">
          <Link to="/" className="font-bold text-white">
            Maintainer<span className="text-indigo-400">OS</span>
          </Link>
          <Link to="/repositories" className="text-xs text-indigo-400">
            Repositories
          </Link>
        </header>
        <main className="flex-1 p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
