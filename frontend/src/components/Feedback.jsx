import React from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

export function LoadingSpinner({ label = "Loading data..." }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-slate-500 gap-3">
      <Loader2 className="h-8 w-8 animate-spin text-navy-800" />
      <p className="text-sm font-medium">{label}</p>
    </div>
  );
}

export function ErrorBanner({ message, onRetry }) {
  if (!message) return null;
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 flex items-center justify-between gap-4 text-rose-800">
      <div className="flex items-center gap-3">
        <AlertTriangle className="h-5 w-5 text-rose-600 shrink-0" />
        <p className="text-sm font-medium">{message}</p>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-rose-600 text-white hover:bg-rose-700 transition shrink-0"
        >
          Retry
        </button>
      )}
    </div>
  );
}
