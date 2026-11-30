import { ArrowRight, Bot, CopyCheck, GitBranch, LineChart, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { useAppContext } from "../context/AppContext";

export function LandingPage() {
  const { auth, repositories } = useAppContext();

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-2.5">
          <GitBranch className="h-6 w-6 text-indigo-400" />
          <span className="text-xl font-bold tracking-tight">
            Maintainer<span className="text-indigo-400">OS</span>
          </span>
        </div>
        <div className="flex items-center gap-4">
          <Link to="/overview" className="text-sm font-medium text-slate-300 hover:text-white">
            Dashboard
          </Link>
          <Link
            to={auth?.authenticated ? "/repositories" : "/auth"}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
          >
            {auth?.authenticated ? "Manage Repositories" : "Sign in with GitHub"}
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-16">
        <div className="max-w-3xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300">
            Explainable ML Repository Intelligence
          </span>
          <h1 className="mt-5 text-4xl font-extrabold tracking-tight text-white sm:text-5xl">
            Understand incoming GitHub issues with calibrated, explainable machine learning.
          </h1>
          <p className="mt-5 text-lg leading-relaxed text-slate-400">
            MaintainerOS ingests real GitHub issues and webhook events, classifies triage categories with uncertainty
            thresholds, retrieves semantic duplicate candidates, estimates 30-day resolution risk with SHAP feature
            attributions, and monitors repository health anomalies.
          </p>

          <div className="mt-8 flex flex-wrap gap-4">
            <Link
              to="/repositories"
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-3 text-sm font-semibold text-white hover:bg-indigo-500"
            >
              {repositories.length > 0 ? "Open Connected Repositories" : "Connect Your First Repository"}
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to="/monitoring"
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-5 py-3 text-sm font-semibold text-slate-200 hover:bg-slate-800"
            >
              Inspect Model Registry & Drift
            </Link>
          </div>
        </div>

        <div className="mt-16 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              icon: Bot,
              title: "Confidence-Aware Classification",
              desc: "TF-IDF + Optuna Multi-View classifiers route low-confidence issues to human review.",
            },
            {
              icon: CopyCheck,
              title: "Semantic Duplicate Retrieval",
              desc: "L2-normalized embeddings retrieve historical candidates with similarity scores — never auto-closing.",
            },
            {
              icon: ShieldCheck,
              title: "SHAP Resolution Risk",
              desc: "Leak-free point-in-time LightGBM risk scoring backed by per-issue SHAP feature attributions.",
            },
            {
              icon: LineChart,
              title: "Health & Anomaly Detection",
              desc: "Rolling MAD, Isolation Forest, and VAE ensembles surface unusual backlog and bug shifts.",
            },
          ].map(({ icon: Icon, title, desc }) => (
            <div key={title} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <Icon className="h-6 w-6 text-indigo-400" />
              <h3 className="mt-4 text-base font-semibold text-white">{title}</h3>
              <p className="mt-2 text-sm text-slate-400">{desc}</p>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
