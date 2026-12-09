import React from "react";

export function KPICard({ title, value, subtitle, icon: Icon, accent = "navy", trend }) {
  const accentStyles = {
    navy: "bg-navy-900 text-white",
    emerald: "bg-emerald-50 text-emerald-700 border border-emerald-200",
    rose: "bg-rose-50 text-rose-700 border border-rose-200",
    amber: "bg-amber-50 text-amber-700 border border-amber-200",
    sky: "bg-sky-50 text-sky-700 border border-sky-200",
    indigo: "bg-indigo-50 text-indigo-700 border border-indigo-200",
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200/80 p-5 shadow-sm hover:shadow-md transition-shadow">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            {title}
          </p>
          <p className="mt-2 text-2xl font-bold tracking-tight text-slate-900">
            {value}
          </p>
          {subtitle && (
            <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
          )}
        </div>
        {Icon && (
          <div className={`p-2.5 rounded-lg shrink-0 ${accentStyles[accent] || accentStyles.navy}`}>
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
      {trend && (
        <div className="mt-3 pt-2.5 border-t border-slate-100 text-xs font-medium text-slate-600">
          {trend}
        </div>
      )}
    </div>
  );
}
