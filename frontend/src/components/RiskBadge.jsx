import React from "react";

const STYLES = {
  // Risk categories
  Low: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Medium: "bg-amber-50 text-amber-700 border-amber-200",
  High: "bg-rose-50 text-rose-700 border-rose-200",

  // Application statuses
  Approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Rejected: "bg-rose-50 text-rose-700 border-rose-200",
  "Pending Review": "bg-slate-100 text-slate-700 border-slate-200",
  "Under Review": "bg-sky-50 text-sky-700 border-sky-200",

  // Assessment review statuses (separated from application status)
  "Pending Human Review": "bg-amber-50 text-amber-800 border-amber-200",
  "Reviewed-Agreed": "bg-emerald-50 text-emerald-700 border-emerald-200",
  "Reviewed-Overridden": "bg-indigo-50 text-indigo-700 border-indigo-200",
  "N/A - Simulation": "bg-slate-100 text-slate-600 border-slate-300",

  // Anomaly statuses
  Open: "bg-rose-50 text-rose-700 border-rose-200",
  Resolved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  "False Positive": "bg-slate-100 text-slate-600 border-slate-200",

  // Drift / Health
  Healthy: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Stable: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Warning: "bg-amber-50 text-amber-700 border-amber-200",
  "Drift Alert": "bg-rose-50 text-rose-700 border-rose-200",
};

const COMPACT_LABELS = {
  "Pending Human Review": "Pending",
  "Reviewed-Agreed": "Agreed",
  "Reviewed-Overridden": "Overridden",
  "Pending Review": "Pending",
  "Under Review": "In Review",
  "N/A - Simulation": "N/A - Sim",
  "False Positive": "False Pos.",
};

export function RiskBadge({ label, compact = false }) {
  if (!label) {
    return (
      <span className="inline-flex items-center whitespace-nowrap px-2.5 py-0.5 rounded-full text-xs font-medium border bg-slate-50 text-slate-400 border-slate-200">
        Unscored
      </span>
    );
  }
  const cls = STYLES[label] || "bg-slate-100 text-slate-700 border-slate-200";
  const displayLabel = compact ? COMPACT_LABELS[label] || label : label;
  return (
    <span
      title={label}
      className={`inline-flex items-center whitespace-nowrap px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}
    >
      {displayLabel}
    </span>
  );
}
