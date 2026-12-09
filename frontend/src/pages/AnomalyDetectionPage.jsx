import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Eye, Info } from "lucide-react";
import { api } from "../services/api";
import { useToast } from "../hooks/useToast";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { Modal } from "../components/Modal";
import { RiskBadge } from "../components/RiskBadge";
import { formatINR } from "../utils/formatters";

export function AnomalyDetectionPage() {
  const { addToast } = useToast();
  const [data, setData] = useState(null);
  const [statusFilter, setStatusFilter] = useState("All");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [reviewTarget, setReviewTarget] = useState(null);
  const [newStatus, setNewStatus] = useState("Under Review");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const fetchAnomalies = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.listAnomalies({
        review_status: statusFilter,
        page,
        page_size: 15,
      });
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load anomaly alerts.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, page]);

  useEffect(() => {
    fetchAnomalies();
  }, [fetchAnomalies]);

  const openReview = (alert) => {
    setReviewTarget(alert);
    setNewStatus(alert.review_status === "Open" ? "Under Review" : alert.review_status);
    setNotes(alert.reviewer_notes || "");
  };

  const handleUpdateStatus = async (e) => {
    e.preventDefault();
    if (!reviewTarget) return;
    setSaving(true);
    try {
      await api.updateAnomalyStatus(reviewTarget.id, {
        review_status: newStatus,
        reviewer_notes: notes,
      });
      addToast(`Alert #${reviewTarget.id} updated to '${newStatus}'.`, "success");
      setReviewTarget(null);
      fetchAnomalies();
    } catch (err) {
      addToast(err.message || "Status update failed.", "error");
    } finally {
      setSaving(false);
    }
  };

  const counts = data?.summary_counts || {};

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">
          Fraud & Anomaly Detection (Potential Anomalies)
        </h2>
        <p className="text-sm text-slate-500">
          Isolation Forest + statistical Z-score + financial consistency screening for unusual applications.
        </p>
      </div>

      {/* Limitations Notice */}
      <div className="rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 flex items-start gap-3 text-xs text-sky-900">
        <Info className="h-4 w-4 text-sky-600 shrink-0 mt-0.5" />
        <div>
          <strong>Methodology & Limitations:</strong> Alerts indicate{" "}
          <strong>Potential Anomaly</strong> patterns (extreme loan-to-income ratios,
          attribute inconsistencies, or multivariate outliers). Statistical anomalies are{" "}
          <strong>not confirmed fraud</strong> and require analyst verification before adverse action.
        </div>
      </div>

      {/* Status Summary Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {["Open", "Under Review", "Resolved", "False Positive"].map((st) => (
          <button
            key={st}
            onClick={() => {
              setStatusFilter(statusFilter === st ? "All" : st);
              setPage(1);
            }}
            className={`text-left p-4 rounded-xl border transition shadow-sm ${
              statusFilter === st
                ? "bg-navy-900 text-white border-navy-900"
                : "bg-white text-slate-900 border-slate-200 hover:border-navy-700"
            }`}
          >
            <p className="text-xs font-semibold uppercase opacity-75">{st}</p>
            <p className="text-2xl font-bold mt-1">{counts[st] ?? 0}</p>
          </button>
        ))}
      </div>

      <ErrorBanner message={error} onRetry={fetchAnomalies} />

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50">
          <span className="text-sm font-bold text-slate-900">
            Flagged Applications ({data?.total || 0})
          </span>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs bg-white font-medium"
          >
            <option value="All">All Alert Statuses</option>
            <option value="Open">Open</option>
            <option value="Under Review">Under Review</option>
            <option value="Resolved">Resolved</option>
            <option value="False Positive">False Positive</option>
          </select>
        </div>

        {loading ? (
          <LoadingSpinner label="Scanning potential anomaly queue..." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500">
                  <th className="px-4 py-3">Applicant</th>
                  <th className="px-4 py-3">Anomaly Score</th>
                  <th className="px-4 py-3">Reasons for Flagging</th>
                  <th className="px-4 py-3">Review Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data?.items?.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <p className="font-semibold text-slate-900">{a.applicant_name}</p>
                      <p className="text-xs font-mono text-slate-500">{a.applicant_id}</p>
                      <p className="text-[11px] text-slate-500">
                        Loan {formatINR(a.loan_amount)} • Inc {formatINR(a.annual_income)}
                      </p>
                    </td>
                    <td className="px-4 py-3 w-40">
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-2 rounded-full bg-slate-200 overflow-hidden">
                          <div
                            className="h-full bg-rose-500 rounded-full"
                            style={{ width: `${Math.min(100, Math.round(a.anomaly_score * 100))}%` }}
                          />
                        </div>
                        <span className="text-xs font-mono font-bold text-slate-800">
                          {(a.anomaly_score * 100).toFixed(0)}%
                        </span>
                      </div>
                      <span className="text-[10px] text-slate-400">Potential Anomaly</span>
                    </td>
                    <td className="px-4 py-3 max-w-md">
                      <ul className="space-y-1 text-xs text-slate-700">
                        {a.flag_reasons.map((r, i) => (
                          <li key={i} className="flex items-start gap-1.5">
                            <AlertTriangle className="h-3.5 w-3.5 text-amber-500 shrink-0 mt-0.5" />
                            <span>{r}</span>
                          </li>
                        ))}
                      </ul>
                    </td>
                    <td className="px-4 py-3">
                      <RiskBadge label={a.review_status} />
                      {a.reviewer_notes && (
                        <p className="text-[11px] text-slate-500 mt-1 max-w-[180px] truncate">
                          {a.reviewer_notes}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => openReview(a)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-900 hover:bg-navy-800 text-white text-xs font-semibold"
                      >
                        <Eye className="h-3.5 w-3.5" /> Review
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Review Modal */}
      <Modal
        isOpen={Boolean(reviewTarget)}
        onClose={() => setReviewTarget(null)}
        title={`Review Potential Anomaly #${reviewTarget?.id}`}
        subtitle={`${reviewTarget?.applicant_name} (${reviewTarget?.applicant_id})`}
        size="md"
      >
        {reviewTarget && (
          <form onSubmit={handleUpdateStatus} className="space-y-4">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1">
              <p className="font-semibold text-slate-800">Detected Signals:</p>
              {reviewTarget.flag_reasons.map((r, idx) => (
                <p key={idx} className="text-slate-600">• {r}</p>
              ))}
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Review Status
              </label>
              <select
                value={newStatus}
                onChange={(e) => setNewStatus(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="Under Review">Under Review</option>
                <option value="Resolved">Resolved</option>
                <option value="False Positive">False Positive</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Analyst Investigation Notes
              </label>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Document verification steps (e.g., paystub check, duplicate reconciliation)..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setReviewTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-navy-900 text-white text-sm font-semibold"
              >
                <CheckCircle2 className="h-4 w-4" />
                {saving ? "Updating..." : "Save Review Decision"}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
