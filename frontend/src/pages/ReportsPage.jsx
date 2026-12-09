import React, { useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileText, ShieldCheck } from "lucide-react";
import { api } from "../services/api";
import { useToast } from "../hooks/useToast";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { formatINR } from "../utils/formatters";

export function ReportsPage() {
  const { addToast } = useToast();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        const res = await api.getReportSummary();
        setSummary(res);
      } catch (err) {
        setError(err.message || "Failed to load executive report summary.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const handleExport = async (format) => {
    setExporting(format);
    try {
      await api.exportReport(format);
      addToast(`Downloaded ${format.toUpperCase()} risk report.`, "success");
    } catch (err) {
      addToast(err.message || `Failed to export ${format.toUpperCase()}`, "error");
    } finally {
      setExporting("");
    }
  };

  if (loading) return <LoadingSpinner label="Preparing executive risk report..." />;

  const kpis = summary?.kpis || {};
  const evalM = summary?.model_evaluation || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Executive Risk Reports</h2>
          <p className="text-sm text-slate-500">
            Generate audited PDF executive briefings and full portfolio CSV extracts.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={() => handleExport("csv")}
            disabled={Boolean(exporting)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-xs font-semibold shadow-sm"
          >
            <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
            {exporting === "csv" ? "Exporting..." : "Download CSV"}
          </button>
          <button
            onClick={() => handleExport("pdf")}
            disabled={Boolean(exporting)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-navy-900 hover:bg-navy-800 text-white text-xs font-semibold shadow-sm"
          >
            <Download className="h-4 w-4" />
            {exporting === "pdf" ? "Generating PDF..." : "Download Executive PDF"}
          </button>
        </div>
      </div>

      <ErrorBanner message={error} />

      {summary && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="bg-navy-900 text-white p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <FileText className="h-7 w-7 text-sky-400" />
              <div>
                <h3 className="text-lg font-bold">
                  CreditGuard AI — Portfolio Risk & Control Report
                </h3>
                <p className="text-xs text-slate-300">
                  Generated UTC: {new Date(summary.generated_at).toLocaleString()} • Model:{" "}
                  {summary.model_algorithm} ({summary.model_version})
                </p>
              </div>
            </div>
            <span className="px-3 py-1 rounded-full bg-white/10 text-xs font-medium">
              Synthetic Portfolio Demonstration
            </span>
          </div>

          <div className="p-6 space-y-6">
            {/* Executive Summary */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-xs text-slate-500">Applications Analysed</p>
                <p className="text-2xl font-bold text-slate-900">
                  {kpis.total_applications?.toLocaleString()}
                </p>
              </div>
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-xs text-slate-500">Portfolio Exposure (INR)</p>
                <p className="text-2xl font-bold text-slate-900">
                  {formatINR(summary.total_exposure)}
                </p>
              </div>
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-xs text-slate-500">Avg Predicted PD</p>
                <p className="text-2xl font-bold text-slate-900">
                  {((kpis.average_default_probability || 0) * 100).toFixed(2)}%
                </p>
              </div>
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-xs text-slate-500">Potential Anomalies</p>
                <p className="text-2xl font-bold text-rose-600">
                  {summary.anomaly_summary?.total_flagged}
                </p>
              </div>
            </div>

            {/* Risk Distribution + Model Evaluation */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="p-4 rounded-xl border border-slate-200">
                <h4 className="text-sm font-bold text-slate-900 mb-3">Risk Distribution</h4>
                <div className="space-y-2 text-sm">
                  {summary.risk_distribution?.map((r) => (
                    <div key={r.risk_category} className="flex justify-between">
                      <span className="text-slate-600">{r.risk_category} Risk</span>
                      <span className="font-bold text-slate-900">{r.count.toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              </div>
              <div className="p-4 rounded-xl border border-slate-200">
                <h4 className="text-sm font-bold text-slate-900 mb-3">
                  Model Evaluation (Held-Out Validation)
                </h4>
                <div className="grid grid-cols-3 gap-2 text-xs">
                  <div>Accuracy: <strong>{(evalM.accuracy * 100).toFixed(1)}%</strong></div>
                  <div>Precision: <strong>{(evalM.precision * 100).toFixed(1)}%</strong></div>
                  <div>Recall: <strong>{(evalM.recall * 100).toFixed(1)}%</strong></div>
                  <div>F1-Score: <strong>{(evalM.f1_score * 100).toFixed(1)}%</strong></div>
                  <div>ROC-AUC: <strong>{evalM.roc_auc}</strong></div>
                  <div>PR-AUC: <strong>{evalM.pr_auc}</strong></div>
                </div>
              </div>
            </div>

            {/* High-Risk Sample Table */}
            <div>
              <h4 className="text-sm font-bold text-slate-900 mb-2">
                Top High-Risk Applications Summary
              </h4>
              <div className="overflow-x-auto border border-slate-200 rounded-xl">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 uppercase text-slate-500">
                      <th className="px-3 py-2">Applicant ID</th>
                      <th className="px-3 py-2">Name</th>
                      <th className="px-3 py-2">Loan Amount</th>
                      <th className="px-3 py-2">Credit Score</th>
                      <th className="px-3 py-2">Predicted PD</th>
                      <th className="px-3 py-2">Review Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {summary.high_risk_summary?.slice(0, 8).map((item) => (
                      <tr key={item.applicant_id}>
                        <td className="px-3 py-2 font-mono">{item.applicant_id}</td>
                        <td className="px-3 py-2 font-medium">{item.applicant_name}</td>
                        <td className="px-3 py-2">{formatINR(item.loan_amount)}</td>
                        <td className="px-3 py-2">{item.credit_score}</td>
                        <td className="px-3 py-2 font-bold text-rose-600">
                          {(item.predicted_prob * 100).toFixed(1)}%
                        </td>
                        <td className="px-3 py-2">{item.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Recommended Controls & Disclaimers */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-xs">
              <div className="p-4 rounded-xl bg-emerald-50/60 border border-emerald-200 space-y-2">
                <h4 className="font-bold text-emerald-950 flex items-center gap-1.5">
                  <ShieldCheck className="h-4 w-4 text-emerald-700" />
                  Recommended Internal Control Improvements
                </h4>
                <ul className="list-disc pl-4 space-y-1 text-emerald-900">
                  {summary.recommended_controls?.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              </div>
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
                <h4 className="font-bold text-slate-900">Limitations & Governance Disclaimers</h4>
                <ul className="list-disc pl-4 space-y-1 text-slate-600">
                  {summary.disclaimers?.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
