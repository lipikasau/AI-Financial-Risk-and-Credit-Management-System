import React, { useCallback, useEffect, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, AlertCircle, CheckCircle2, ShieldCheck } from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";
import { KPICard } from "../components/KPICard";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { RiskBadge } from "../components/RiskBadge";

export function ModelPerformancePage() {
  const { isAdmin } = useAuth();
  const { addToast } = useToast();
  const [perf, setPerf] = useState(null);
  const [drift, setDrift] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [pRes, dRes] = await Promise.all([
        api.getModelPerformance(),
        api.getModelDrift(),
      ]);
      setPerf(pRes);
      setDrift(dRes);
    } catch (err) {
      setError(err.message || "Failed to load model governance metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleActivate = async (version) => {
    try {
      await api.activateModel(version);
      addToast(`Activated model version ${version}`, "success");
      fetchData();
    } catch (err) {
      addToast(err.message || "Activation failed", "error");
    }
  };

  if (loading) return <LoadingSpinner label="Loading model governance & drift telemetry..." />;

  const active = perf?.active_model;
  const metrics = active?.metrics || {};
  const cm = metrics.confusion_matrix || {};
  const mon = perf?.runtime_monitoring || {};
  const doc = active?.documentation || {};

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">
          Model Governance & Performance Monitoring
        </h2>
        <p className="text-sm text-slate-500">
          Algorithm benchmarking, false-negative focus, statistical data drift (PSI/KS), and model card controls.
        </p>
      </div>

      {/* Live Accuracy Disclosure */}
      <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 flex items-start gap-3 text-xs text-amber-900">
        <AlertCircle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
        <div>
          <strong>Outcome Verification Notice:</strong> {mon.live_accuracy_notice}
        </div>
      </div>

      <ErrorBanner message={error} onRetry={fetchData} />

      {active && (
        <>
          {/* Runtime Monitoring KPIs */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KPICard
              title="Active Model"
              value={active.version}
              subtitle={active.algorithm}
              icon={ShieldCheck}
              accent="navy"
              trend={`Dataset: ${active.dataset_version}`}
            />
            <KPICard
              title="Model Health & Drift"
              value={drift?.overall_drift_status || active.health_status}
              subtitle={`Sampled ${drift?.sample_size || 0} recent records`}
              icon={Activity}
              accent={drift?.overall_drift_status === "Healthy" ? "emerald" : "amber"}
            />
            <KPICard
              title="Prediction Count"
              value={(mon.prediction_count || 0).toLocaleString()}
              subtitle={`${mon.prediction_failures || 0} failures • ${mon.missing_input_values_observed || 0} missing inputs`}
              icon={CheckCircle2}
              accent="sky"
            />
            <KPICard
              title="Default-Class Recall"
              value={`${((metrics.recall || 0) * 100).toFixed(1)}%`}
              subtitle={`ROC-AUC ${(metrics.roc_auc || 0).toFixed(3)} • Threshold ${metrics.decision_threshold || 0.5}`}
              icon={AlertCircle}
              accent="indigo"
            />
          </div>

          {/* Model Comparison Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50">
              <h3 className="text-sm font-bold text-slate-900">
                Candidate Algorithm Comparison (5-Fold Stratified CV + Held-Out Test Set)
              </h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                    <th className="px-4 py-3">Algorithm</th>
                    <th className="px-4 py-3">Threshold</th>
                    <th className="px-4 py-3">Accuracy</th>
                    <th className="px-4 py-3">Precision</th>
                    <th className="px-4 py-3">Recall (Default)</th>
                    <th className="px-4 py-3">F1-Score</th>
                    <th className="px-4 py-3">ROC-AUC</th>
                    <th className="px-4 py-3">PR-AUC</th>
                    <th className="px-4 py-3">CV AUC</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(metrics.comparison_table || []).map((m) => (
                    <tr
                      key={m.name}
                      className={m.name === active.algorithm ? "bg-sky-50/60 font-semibold" : ""}
                    >
                      <td className="px-4 py-3">
                        {m.name}
                        {m.name === active.algorithm && (
                          <span className="ml-2 px-2 py-0.5 rounded-full text-[10px] bg-navy-900 text-white">
                            Selected
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">{m.decision_threshold ?? 0.5}</td>
                      <td className="px-4 py-3 font-mono">{(m.accuracy * 100).toFixed(1)}%</td>
                      <td className="px-4 py-3 font-mono">{(m.precision * 100).toFixed(1)}%</td>
                      <td className="px-4 py-3 font-mono text-navy-900">{(m.recall * 100).toFixed(1)}%</td>
                      <td className="px-4 py-3 font-mono">{(m.f1_score * 100).toFixed(1)}%</td>
                      <td className="px-4 py-3 font-mono">{m.roc_auc.toFixed(4)}</td>
                      <td className="px-4 py-3 font-mono">{m.pr_auc.toFixed(4)}</td>
                      <td className="px-4 py-3 font-mono">{m.cv_roc_auc.toFixed(4)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* ROC Curve, PR Curve, Confusion Matrix */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">ROC Curve</h3>
              <p className="text-xs text-slate-500 mb-3">ROC-AUC = {metrics.roc_auc}</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={metrics.roc_curve || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="x" type="number" domain={[0, 1]} tick={{ fontSize: 10 }} />
                    <YAxis dataKey="y" type="number" domain={[0, 1]} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="y" name="TPR" stroke="#0B132B" strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">Precision-Recall Curve</h3>
              <p className="text-xs text-slate-500 mb-3">PR-AUC = {metrics.pr_auc}</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={metrics.pr_curve || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="x" type="number" domain={[0, 1]} tick={{ fontSize: 10 }} />
                    <YAxis dataKey="y" type="number" domain={[0, 1]} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="y" name="Precision" stroke="#0284c7" strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900 mb-1">Confusion Matrix (Test Set)</h3>
                <p className="text-xs text-slate-500 mb-4">
                  Minimizing False Negatives (missed defaults) protects credit capital.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-3 text-center">
                <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200">
                  <p className="text-[11px] font-semibold text-emerald-700">True Negative</p>
                  <p className="text-2xl font-bold text-emerald-900 mt-1">{cm.tn ?? 0}</p>
                </div>
                <div className="p-4 rounded-xl bg-amber-50 border border-amber-200">
                  <p className="text-[11px] font-semibold text-amber-700">False Positive</p>
                  <p className="text-2xl font-bold text-amber-900 mt-1">{cm.fp ?? 0}</p>
                </div>
                <div className="p-4 rounded-xl bg-rose-50 border border-rose-200">
                  <p className="text-[11px] font-semibold text-rose-700">False Negative (Costly)</p>
                  <p className="text-2xl font-bold text-rose-900 mt-1">{cm.fn ?? 0}</p>
                </div>
                <div className="p-4 rounded-xl bg-sky-50 border border-sky-200">
                  <p className="text-[11px] font-semibold text-sky-700">True Positive</p>
                  <p className="text-2xl font-bold text-sky-900 mt-1">{cm.tp ?? 0}</p>
                </div>
              </div>
            </div>
          </div>

          {/* Data Drift Monitoring */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900">
                  Feature Data Drift Monitoring (PSI & Kolmogorov-Smirnov)
                </h3>
                <p className="text-xs text-slate-500">
                  PSI Warning ≥ {drift?.psi_thresholds?.warning} • Drift Alert ≥ {drift?.psi_thresholds?.alert}
                </p>
              </div>
              <RiskBadge label={drift?.overall_drift_status} />
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                    <th className="px-4 py-2.5">Feature</th>
                    <th className="px-4 py-2.5">Baseline Mean</th>
                    <th className="px-4 py-2.5">Incoming Mean</th>
                    <th className="px-4 py-2.5">PSI</th>
                    <th className="px-4 py-2.5">KS Stat (p-val)</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(drift?.features || []).map((f) => (
                    <tr key={f.feature}>
                      <td className="px-4 py-2.5 font-medium text-slate-900">{f.feature}</td>
                      <td className="px-4 py-2.5 font-mono text-xs">{f.baseline_mean}</td>
                      <td className="px-4 py-2.5 font-mono text-xs">{f.current_mean}</td>
                      <td className="px-4 py-2.5 font-mono text-xs font-semibold">{f.psi}</td>
                      <td className="px-4 py-2.5 font-mono text-xs">
                        {f.ks_statistic ?? "-"} ({f.ks_p_value ?? "-"})
                      </td>
                      <td className="px-4 py-2.5">
                        <RiskBadge label={f.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Model Version History & Model Documentation */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Model Version Registry</h3>
              <div className="space-y-2">
                {(perf.version_history || []).map((mv) => (
                  <div
                    key={mv.version}
                    className="p-3 rounded-xl border border-slate-200 flex items-center justify-between text-xs"
                  >
                    <div>
                      <p className="font-bold text-slate-900">
                        {mv.version} — {mv.algorithm}
                      </p>
                      <p className="text-slate-500">
                        Dataset: {mv.dataset_version} • AUC: {mv.roc_auc} • Recall: {mv.recall}
                      </p>
                    </div>
                    {mv.is_active ? (
                      <RiskBadge label="Healthy" />
                    ) : (
                      isAdmin && (
                        <button
                          onClick={() => handleActivate(mv.version)}
                          className="px-3 py-1 rounded-lg bg-navy-900 text-white font-semibold"
                        >
                          Activate
                        </button>
                      )
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3 text-xs">
              <h3 className="text-sm font-bold text-slate-900">Model Card & Governance Documentation</h3>
              <div>
                <p className="font-semibold text-slate-700">Purpose & Intended Use</p>
                <p className="text-slate-600 mt-0.5">{doc.purpose}</p>
              </div>
              <div>
                <p className="font-semibold text-slate-700">Training Data</p>
                <p className="text-slate-600 mt-0.5">{doc.training_data}</p>
              </div>
              <div>
                <p className="font-semibold text-slate-700">Human Oversight Requirement</p>
                <p className="text-slate-600 mt-0.5">{doc.human_oversight}</p>
              </div>
              <div>
                <p className="font-semibold text-slate-700">Key Limitations & Known Biases</p>
                <ul className="list-disc pl-4 text-slate-600 space-y-0.5 mt-0.5">
                  {[...(doc.limitations || []), ...(doc.known_biases || [])].map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
