import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BrainCircuit, Info } from "lucide-react";
import { api } from "../services/api";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { RiskBadge } from "../components/RiskBadge";

export function ExplainabilityPage() {
  const [globalImp, setGlobalImp] = useState([]);
  const [predictions, setPredictions] = useState([]);
  const [selectedPred, setSelectedPred] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        const [perfRes, predRes] = await Promise.all([
          api.getModelPerformance(),
          api.listPredictions({ page: 1, page_size: 25 }),
        ]);
        setGlobalImp(perfRes.active_model?.global_feature_importance || []);
        setPredictions(predRes.items || []);
        if (predRes.items?.length) {
          setSelectedPred(predRes.items[0]);
        }
      } catch (err) {
        setError(err.message || "Failed to load SHAP explainability data.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  if (loading) return <LoadingSpinner label="Loading global and local SHAP explanations..." />;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">AI Explainability (SHAP)</h2>
        <p className="text-sm text-slate-500">
          Global feature importance summary and individual applicant SHAP risk attributions.
        </p>
      </div>

      <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 flex items-start gap-3 text-xs text-indigo-950">
        <Info className="h-4 w-4 text-indigo-600 shrink-0 mt-0.5" />
        <div>
          <strong>Correlation vs. Causation:</strong> SHAP (SHapley Additive exPlanations)
          quantifies how each input feature contributed to the statistical model's predicted
          probability relative to the portfolio baseline. It does <strong>not</strong> prove
          that a feature causes default.
        </div>
      </div>

      <ErrorBanner message={error} />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Global Feature Importance */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <div className="flex items-center gap-2 mb-1">
            <BrainCircuit className="h-4 w-4 text-navy-900" />
            <h3 className="text-sm font-bold text-slate-900">
              Global SHAP Feature Importance (Summary)
            </h3>
          </div>
          <p className="text-xs text-slate-500 mb-4">
            Mean absolute SHAP impact across held-out validation records
          </p>
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                layout="vertical"
                data={globalImp}
                margin={{ left: 35, right: 20 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis
                  type="category"
                  dataKey="display_name"
                  width={155}
                  tick={{ fontSize: 11 }}
                />
                <Tooltip />
                <Bar dataKey="mean_abs_shap" name="Mean |SHAP|" fill="#0B132B" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Individual Applicant Explanation */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Individual Applicant SHAP Breakdown
              </h3>
              <p className="text-xs text-slate-500">
                Red bars increase predicted default risk; green bars reduce it
              </p>
            </div>
            <select
              value={selectedPred?.id || ""}
              onChange={(e) => {
                const found = predictions.find((p) => String(p.id) === e.target.value);
                setSelectedPred(found || null);
              }}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white max-w-xs"
            >
              {predictions.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.applicant_id} — {p.applicant_name} ({(p.predicted_default_probability * 100).toFixed(1)}%)
                </option>
              ))}
            </select>
          </div>

          {selectedPred && (
            <>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between">
                <div>
                  <p className="text-xs text-slate-500">
                    {selectedPred.applicant_id} • {selectedPred.applicant_name}
                  </p>
                  <p className="text-lg font-bold text-navy-900">
                    Predicted PD: {(selectedPred.predicted_default_probability * 100).toFixed(2)}%
                  </p>
                </div>
                <RiskBadge label={selectedPred.risk_category} />
              </div>

              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    layout="vertical"
                    data={selectedPred.top_contributing_features}
                    margin={{ left: 30, right: 20 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis type="number" tick={{ fontSize: 10 }} />
                    <YAxis
                      type="category"
                      dataKey="display_name"
                      width={145}
                      tick={{ fontSize: 10 }}
                    />
                    <ReferenceLine x={0} stroke="#475569" />
                    <Tooltip />
                    <Bar dataKey="shap_value" name="SHAP Value" radius={[4, 4, 4, 4]}>
                      {selectedPred.top_contributing_features.map((f) => (
                        <Cell
                          key={f.feature}
                          fill={f.shap_value >= 0 ? "#ef4444" : "#10b981"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="space-y-1.5">
                {selectedPred.top_contributing_features.map((f) => (
                  <p
                    key={f.feature}
                    className="text-xs px-3 py-1.5 rounded-lg bg-slate-50 border border-slate-100 text-slate-700"
                  >
                    {f.explanation}
                  </p>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
