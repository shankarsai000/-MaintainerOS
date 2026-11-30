import { AlertTriangle, CheckCircle2, HelpCircle, ShieldAlert } from "lucide-react";

export function RiskBadge({ level, probability }: { level: string | null; probability?: number | null }) {
  if (!level) return <span className="text-xs text-slate-500">Unscored</span>;
  const styles: Record<string, string> = {
    high: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    low: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${styles[level] || "bg-slate-800 text-slate-300 border-slate-700"}`}>
      <ShieldAlert className="h-3 w-3" />
      {level.toUpperCase()}
      {probability != null ? ` (${Math.round(probability * 100)}%)` : ""}
    </span>
  );
}

export function CategoryBadge({
  category,
  confidence,
  needsReview,
}: {
  category: string | null;
  confidence?: number | null;
  needsReview?: boolean;
}) {
  if (!category) return <span className="text-xs text-slate-500">Unclassified</span>;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
        needsReview
          ? "bg-amber-500/15 text-amber-200 border-amber-500/30"
          : "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
      }`}
    >
      {needsReview ? <HelpCircle className="h-3 w-3" /> : <CheckCircle2 className="h-3 w-3" />}
      {category}
      {confidence != null ? ` · ${Math.round(confidence * 100)}%` : ""}
      {needsReview ? " (Review)" : ""}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const map: Record<string, string> = {
    critical: "bg-rose-600/20 text-rose-300 border-rose-500/40",
    high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
    medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    low: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${map[severity] || map.medium}`}>
      <AlertTriangle className="h-3 w-3" />
      {severity.toUpperCase()}
    </span>
  );
}
