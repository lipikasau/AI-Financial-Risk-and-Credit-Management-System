import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import {
  AlertCircle,
  IndianRupee,
  Info,
  RotateCcw,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";
import { api } from "../services/api";
import { KPICard } from "../components/KPICard";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { formatINR, formatINRCompact, formatPct } from "../utils/formatters";

const RISK_COLORS = { Low: "#10b981", Medium: "#f59e0b", High: "#ef4444" };
const PROB_TIERS = ["High", "Medium", "Low"];
const IMPACT_TIERS = ["Low", "Medium", "High", "Critical"];

const INITIAL_FILTERS = {
  date_from: "",
  date_to: "",
  loan_purpose: "All",
  employment_status: "All",
  risk_category: "All",
  application_status: "All",
};

function EmploymentTooltip({ active, payload, label, mode }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1.5">
      <p className="font-bold text-slate-900">{label}</p>
      <p className="text-slate-500">
        Total Applications: <strong className="text-slate-800">{row.total_count}</strong>{" "}
        (Scored: {row.scored_total}
        {row.unscored > 0 ? `, Unscored: ${row.unscored}` : ""})
      </p>
      <div className="space-y-1 pt-1 border-t border-slate-100">
        <div className="flex justify-between gap-4 text-emerald-700">
          <span>Low Risk:</span>
          <strong>
            {row.Low} apps ({formatPct(row.low_pct)})
          </strong>
        </div>
        <div className="flex justify-between gap-4 text-amber-700">
          <span>Medium Risk:</span>
          <strong>
            {row.Medium} apps ({formatPct(row.medium_pct)})
          </strong>
        </div>
        <div className="flex justify-between gap-4 text-rose-700">
          <span>High Risk:</span>
          <strong>
            {row.High} apps ({formatPct(row.high_pct)})
          </strong>
        </div>
        {row.unscored > 0 && mode === "count" && (
          <div className="flex justify-between gap-4 text-slate-500">
            <span>Missing Prediction:</span>
            <strong>{row.unscored} apps</strong>
          </div>
        )}
      </div>
      <p className="text-[11px] text-slate-500 pt-1 border-t border-slate-100">
        Avg Predicted PD: <strong>{formatPct(row.avg_default_prob)}</strong>
      </p>
    </div>
  );
}

function ScatterExposureTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const pt = payload[0]?.payload;
  if (!pt) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <div className="flex items-center justify-between gap-3">
        <span className="font-mono font-bold text-navy-900">{pt.applicant_id}</span>
        <span
          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
            pt.risk_category === "High"
              ? "bg-rose-100 text-rose-800"
              : pt.risk_category === "Medium"
              ? "bg-amber-100 text-amber-800"
              : "bg-emerald-100 text-emerald-800"
          }`}
        >
          {pt.risk_category} Risk
        </span>
      </div>
      <p className="text-slate-700 font-medium">{pt.applicant_name}</p>
      <div className="pt-1 border-t border-slate-100 space-y-0.5 text-slate-600">
        <p>
          Loan Amount: <strong className="text-slate-900">{formatINR(pt.loan_amount)}</strong>
        </p>
        <p>
          Predicted Default Prob:{" "}
          <strong className="text-slate-900">{formatPct(pt.default_probability)}</strong>
        </p>
        <p>
          Credit Score: <strong className="text-slate-900">{pt.credit_score}</strong>
        </p>
        {pt.highlight_group !== "Standard" && (
          <p className="text-[11px] font-semibold text-rose-700 pt-0.5">
            Flagged: {pt.highlight_group}
          </p>
        )}
      </div>
    </div>
  );
}

function CreditScoreTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{row.range_label}</p>
      <p className="text-slate-600">
        Applicants: <strong className="text-slate-900">{row.count}</strong> (Scored:{" "}
        {row.scored_count}
        {row.unscored_count > 0 ? `, Unscored: ${row.unscored_count}` : ""})
      </p>
      <p className="text-rose-700">
        Avg Predicted Default Prob: <strong>{formatPct(row.avg_default_prob)}</strong>
      </p>
    </div>
  );
}

function RegionalTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{row.region_label}</p>
      <p className="text-slate-600">
        Applications: <strong className="text-slate-900">{row.count}</strong>
        {row.unscored_count > 0 ? ` (${row.unscored_count} unscored)` : ""}
      </p>
      <p className="text-slate-600">
        Total Loan Exposure: <strong className="text-slate-900">{formatINR(row.exposure)}</strong>
      </p>
      <p className="text-rose-700">
        High-Risk Share: <strong>{formatPct(row.high_risk_pct)}</strong> ({row.high_risk_count} apps)
      </p>
      <p className="text-sky-700">
        Avg Predicted PD: <strong>{formatPct(row.avg_default_prob)}</strong>
      </p>
    </div>
  );
}

function ExposureByRiskTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{row.risk_category} Risk</p>
      <p className="text-slate-600">
        Total Exposure: <strong className="text-slate-900">{formatINR(row.exposure)}</strong>
      </p>
      <p className="text-slate-600">
        Portfolio Share: <strong className="text-slate-900">{formatPct(row.share_pct)}</strong>
      </p>
      <p className="text-slate-600">
        Applications: <strong className="text-slate-900">{row.count}</strong> (Avg{" "}
        {formatINR(row.avg_loan)})
      </p>
    </div>
  );
}

export function RiskAnalyticsPage() {
  const [filters, setFilters] = useState(INITIAL_FILTERS);
  const [data, setData] = useState(null);
  const [selectedCell, setSelectedCell] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchPortfolio = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.getPortfolioAnalytics(filters);
      setData(res);
      setSelectedCell(null);
    } catch (err) {
      setError(err.message || "Failed to load portfolio risk analytics.");
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    fetchPortfolio();
  }, [fetchPortfolio]);

  const scatterGroups = useMemo(() => {
    const pts = data?.loan_vs_probability || [];
    return {
      standard: pts.filter((p) => p.highlight_group === "Standard"),
      highExposure: pts.filter((p) => p.highlight_group === "High Exposure"),
      highRisk: pts.filter((p) => p.highlight_group === "High Risk"),
      highBoth: pts.filter((p) => p.highlight_group === "High Risk & High Exposure"),
    };
  }, [data]);

  const getCell = (prob, impact) =>
    data?.risk_matrix_heatmap?.find(
      (c) => c.probability_tier === prob && c.impact_tier === impact
    ) || { count: 0, exposure: 0 };

  const getCellStyle = (prob, impact) => {
    if (prob === "High" && (impact === "High" || impact === "Critical")) {
      return "bg-rose-600 text-white border-rose-700";
    }
    if (prob === "High" || (prob === "Medium" && (impact === "High" || impact === "Critical"))) {
      return "bg-amber-500 text-white border-amber-600";
    }
    if (prob === "Medium" || impact === "High" || impact === "Critical") {
      return "bg-amber-100 text-amber-900 border-amber-300";
    }
    return "bg-emerald-50 text-emerald-900 border-emerald-200";
  };

  const highRiskExposure =
    data?.exposure_by_risk?.find((r) => r.risk_category === "High") || {
      share_pct: 0,
      exposure: 0,
    };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Portfolio Risk Analytics</h2>
          <p className="text-sm text-slate-500">
            INR exposure concentration, employment & credit score segmentation, synthetic regional risk, and Probability × Impact matrix.
          </p>
        </div>
        <button
          onClick={() => setFilters(INITIAL_FILTERS)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 self-start"
        >
          <RotateCcw className="h-3.5 w-3.5" /> Reset Filters
        </button>
      </div>

      {/* Unified Filter Bar (updates every chart) */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Date From
          </label>
          <input
            type="date"
            value={filters.date_from}
            onChange={(e) => setFilters({ ...filters, date_from: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Date To
          </label>
          <input
            type="date"
            value={filters.date_to}
            onChange={(e) => setFilters({ ...filters, date_to: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Loan Category
          </label>
          <select
            value={filters.loan_purpose}
            onChange={(e) => setFilters({ ...filters, loan_purpose: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
          >
            <option value="All">All Loan Categories</option>
            <option value="Debt Consolidation">Debt Consolidation</option>
            <option value="Home Improvement">Home Improvement</option>
            <option value="Business">Business</option>
            <option value="Education">Education</option>
            <option value="Personal">Personal</option>
            <option value="Auto">Auto</option>
            <option value="Medical">Medical</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Employment Type
          </label>
          <select
            value={filters.employment_status}
            onChange={(e) => setFilters({ ...filters, employment_status: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
          >
            <option value="All">All Employment Types</option>
            <option value="Employed">Employed</option>
            <option value="Self-Employed">Self-Employed</option>
            <option value="Contract">Contract</option>
            <option value="Retired">Retired</option>
            <option value="Unemployed">Unemployed</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Risk Category
          </label>
          <select
            value={filters.risk_category}
            onChange={(e) => setFilters({ ...filters, risk_category: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
          >
            <option value="All">All Risk Tiers</option>
            <option value="Low">Low Risk</option>
            <option value="Medium">Medium Risk</option>
            <option value="High">High Risk</option>
            <option value="Unscored">Unscored (Missing Prediction)</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Application Status
          </label>
          <select
            value={filters.application_status}
            onChange={(e) => setFilters({ ...filters, application_status: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
          >
            <option value="All">All Statuses</option>
            <option value="Approved">Approved</option>
            <option value="Rejected">Rejected</option>
            <option value="Pending Review">Pending Review</option>
            <option value="Under Review">Under Review</option>
          </select>
        </div>
      </div>

      <ErrorBanner message={error} onRetry={fetchPortfolio} />

      {loading ? (
        <LoadingSpinner label="Aggregating portfolio risk analytics..." />
      ) : data ? (
        <>
          {/* Missing Predictions Handling Banner */}
          {data.missing_predictions_count > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 flex items-start gap-3 text-xs text-amber-900">
              <AlertCircle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <strong>Missing Predictions Isolated:</strong>{" "}
                {data.missing_predictions_count} application(s) (exposure{" "}
                {formatINR(data.missing_predictions_exposure)}) do not yet have a completed ML risk prediction and are excluded from Low/Medium/High scored risk buckets rather than misclassified.
              </div>
            </div>
          )}

          {/* KPI Summary Cards (INR) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KPICard
              title="Total Loan Exposure (INR)"
              value={formatINR(data.total_exposure)}
              subtitle={`${data.total_applications.toLocaleString()} applications (${data.scored_applications.toLocaleString()} scored)`}
              icon={IndianRupee}
              accent="navy"
            />
            <KPICard
              title="High-Risk Loan Exposure (INR)"
              value={formatINR(data.high_risk_exposure)}
              subtitle={`${formatPct(highRiskExposure.share_pct)} of scored exposure`}
              icon={ShieldAlert}
              accent="rose"
            />
            <KPICard
              title="Average Loan Amount (INR)"
              value={formatINR(data.average_loan_amount)}
              subtitle="Mean requested principal"
              icon={TrendingUp}
              accent="sky"
            />
            <KPICard
              title="Illustrative Expected Loss (INR)"
              value={formatINR(data.expected_loss_estimate)}
              subtitle="Sum(Exposure × PD × 45% LGD proxy)"
              icon={AlertCircle}
              accent="amber"
            />
          </div>

          {/* Interactive Risk Matrix Heatmap (INR) */}
          <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Interactive Credit Risk Matrix (Probability × Financial Impact in INR)
                </h3>
                <p className="text-xs text-slate-500">
                  Impact assumes 45% LGD proxy on scored applications. Click any cell to inspect INR exposure and count.
                </p>
              </div>
              {selectedCell && (
                <div className="px-3.5 py-2 rounded-xl bg-navy-900 text-white text-xs">
                  <strong>
                    {selectedCell.probability_tier} Prob × {selectedCell.impact_tier} Impact:
                  </strong>{" "}
                  {selectedCell.count} apps ({formatINR(selectedCell.exposure)})
                </div>
              )}
            </div>

            <div className="overflow-x-auto">
              <div className="min-w-[600px]">
                <div className="grid grid-cols-5 gap-2 text-center text-xs font-semibold text-slate-600 mb-2">
                  <div className="text-left pl-2">Probability \ Impact (INR)</div>
                  <div>Low (&lt;₹1 L)</div>
                  <div>Medium (₹1 L–₹2.5 L)</div>
                  <div>High (₹2.5 L–₹5 L)</div>
                  <div>Critical (≥₹5 L)</div>
                </div>
                {PROB_TIERS.map((prob) => (
                  <div key={prob} className="grid grid-cols-5 gap-2 mb-2 items-center">
                    <div className="text-xs font-bold text-slate-800 pl-2">
                      {prob} Probability
                    </div>
                    {IMPACT_TIERS.map((imp) => {
                      const cell = getCell(prob, imp);
                      const isSel =
                        selectedCell?.probability_tier === prob &&
                        selectedCell?.impact_tier === imp;
                      return (
                        <button
                          key={`${prob}-${imp}`}
                          onClick={() => setSelectedCell(cell)}
                          className={`p-3 rounded-xl border text-left transition transform hover:scale-[1.02] ${getCellStyle(
                            prob,
                            imp
                          )} ${isSel ? "ring-2 ring-navy-900 ring-offset-2" : ""}`}
                        >
                          <p className="text-base font-bold">{cell.count}</p>
                          <p className="text-[11px] opacity-90">
                            {formatINRCompact(cell.exposure)} exp
                          </p>
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* 1. EMPLOYMENT RISK ANALYSIS (100% Stacked % + Retained Application Count) */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Employment Risk Distribution (100% Stacked Share)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Normalized Low, Medium & High risk proportions (%) across employment types; hover for exact application counts
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.employment_risk_analysis}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="employment_status" tick={{ fontSize: 11 }} />
                    <YAxis
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip content={<EmploymentTooltip mode="pct" />} />
                    <Legend />
                    <Bar dataKey="low_pct" name="Low Risk (%)" stackId="pct" fill="#10b981" />
                    <Bar dataKey="medium_pct" name="Medium Risk (%)" stackId="pct" fill="#f59e0b" />
                    <Bar
                      dataKey="high_pct"
                      name="High Risk (%)"
                      stackId="pct"
                      fill="#ef4444"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Employment Application Counts by Risk Tier
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Application volume by employment status and risk category (unscored tracked separately)
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.employment_risk_analysis}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="employment_status" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip content={<EmploymentTooltip mode="count" />} />
                    <Legend />
                    <Bar dataKey="Low" name="Low Risk" stackId="cnt" fill="#10b981" />
                    <Bar dataKey="Medium" name="Medium Risk" stackId="cnt" fill="#f59e0b" />
                    <Bar dataKey="High" name="High Risk" stackId="cnt" fill="#ef4444" />
                    {data.missing_predictions_count > 0 && (
                      <Bar
                        dataKey="unscored"
                        name="Missing Prediction"
                        stackId="cnt"
                        fill="#94a3b8"
                      />
                    )}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* 2. LOAN EXPOSURE ANALYSIS & 5. PORTFOLIO RISK EXPOSURE BY CATEGORY */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Loan Amount (INR) vs Predicted Default Probability (%)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Highlights High-Risk (PD ≥ 65%) and High-Exposure (≥{" "}
                {formatINR(data.high_exposure_threshold)}, 75th pct) applications
              </p>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis
                      type="number"
                      dataKey="loan_amount"
                      name="Loan Amount (INR)"
                      tickFormatter={(v) => formatINRCompact(v)}
                      tick={{ fontSize: 11 }}
                    />
                    <YAxis
                      type="number"
                      dataKey="default_probability"
                      name="Predicted PD (%)"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <ZAxis range={[40, 110]} />
                    {data.high_exposure_threshold > 0 && (
                      <ReferenceLine
                        x={data.high_exposure_threshold}
                        stroke="#6366f1"
                        strokeDasharray="4 4"
                      />
                    )}
                    <ReferenceLine y={65} stroke="#ef4444" strokeDasharray="4 4" />
                    <Tooltip content={<ScatterExposureTooltip />} />
                    <Legend />
                    <Scatter
                      name="Standard"
                      data={scatterGroups.standard}
                      fill="#0284c7"
                      fillOpacity={0.55}
                    />
                    <Scatter
                      name="High Exposure"
                      data={scatterGroups.highExposure}
                      fill="#6366f1"
                      fillOpacity={0.8}
                    />
                    <Scatter
                      name="High Risk"
                      data={scatterGroups.highRisk}
                      fill="#f97316"
                      fillOpacity={0.85}
                    />
                    <Scatter
                      name="High Risk & High Exposure"
                      data={scatterGroups.highBoth}
                      fill="#dc2626"
                      fillOpacity={0.95}
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Portfolio Risk Exposure by Category
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Total scored loan exposure (INR ₹) across Low, Medium, and High risk categories
              </p>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.exposure_by_risk}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="risk_category" tick={{ fontSize: 12 }} />
                    <YAxis
                      tickFormatter={(v) => formatINRCompact(v)}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip content={<ExposureByRiskTooltip />} />
                    <Bar dataKey="exposure" name="Total Exposure (INR)" radius={[8, 8, 0, 0]}>
                      {data.exposure_by_risk.map((e) => (
                        <Cell
                          key={e.risk_category}
                          fill={RISK_COLORS[e.risk_category] || "#1e293b"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* 3. CREDIT SCORE ANALYSIS & 4. SYNTHETIC REGIONAL RISK COMPARISON */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-900 mb-1">
                  Credit Score Analysis by Range
                </h3>
                <p className="text-xs text-slate-500 mb-4">
                  Applicant count (bars) vs average predicted default probability % (secondary axis)
                </p>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={data.credit_score_distribution}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="range" tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        domain={[0, 100]}
                        tickFormatter={(v) => `${v}%`}
                        tick={{ fontSize: 11 }}
                      />
                      <Tooltip content={<CreditScoreTooltip />} />
                      <Legend />
                      <Bar
                        yAxisId="left"
                        dataKey="count"
                        name="Applicant Count"
                        fill="#1C2541"
                        radius={[4, 4, 0, 0]}
                      />
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="avg_default_prob"
                        name="Avg Predicted PD (%)"
                        stroke="#ef4444"
                        strokeWidth={2.5}
                        dot={{ r: 4 }}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
              <div className="mt-3 p-3 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-slate-600 flex items-start gap-2">
                <Info className="h-4 w-4 text-sky-600 shrink-0 mt-0.5" />
                <span>
                  <strong>Statistical Relationship (Non-Causal):</strong> Lower credit score bands
                  exhibit higher average predicted default probabilities across this portfolio. This
                  reflects statistical correlation learned from historical and synthetic risk factors
                  rather than direct causation.
                </span>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <h3 className="text-sm font-bold text-slate-900">
                    Regional Risk Comparison (Synthetic Regions)
                  </h3>
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[10px] font-semibold text-slate-600">
                    100% Synthetic Data
                  </span>
                </div>
                <p className="text-xs text-slate-500 mb-4">
                  Application count, total loan exposure (INR ₹), and high-risk share (%) across synthetic regions
                </p>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={data.regional_comparison}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="region" tick={{ fontSize: 11 }} />
                      <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                      <YAxis
                        yAxisId="right"
                        orientation="right"
                        domain={[0, 100]}
                        tickFormatter={(v) => `${v}%`}
                        tick={{ fontSize: 11 }}
                      />
                      <Tooltip content={<RegionalTooltip />} />
                      <Legend />
                      <Bar
                        yAxisId="left"
                        dataKey="count"
                        name="Applications"
                        fill="#0B132B"
                        radius={[4, 4, 0, 0]}
                      />
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="high_risk_pct"
                        name="High-Risk Share (%)"
                        stroke="#ef4444"
                        strokeWidth={2.5}
                        dot={{ r: 4 }}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-[11px] border-t border-slate-200">
                  <thead>
                    <tr className="text-slate-500 uppercase">
                      <th className="py-1.5">Synthetic Region</th>
                      <th className="py-1.5 text-right">Apps</th>
                      <th className="py-1.5 text-right">Total Exposure (INR)</th>
                      <th className="py-1.5 text-right">High-Risk %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.regional_comparison.map((r) => (
                      <tr key={r.region}>
                        <td className="py-1 font-medium text-slate-800">{r.region_label}</td>
                        <td className="py-1 text-right font-mono">{r.count}</td>
                        <td className="py-1 text-right font-mono">{formatINR(r.exposure)}</td>
                        <td className="py-1 text-right font-mono font-semibold text-rose-700">
                          {formatPct(r.high_risk_pct)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Retained Portfolio Charts (Consistent INR & Percentage Formatting) */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Default Probability Distribution
              </h3>
              <p className="text-xs text-slate-500 mb-4">Scored portfolio PD histogram (10% bins)</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.probability_histogram}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="bucket" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Applications" fill="#0B132B" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Income-Wise Default Trends (INR)
              </h3>
              <p className="text-xs text-slate-500 mb-4">Avg PD (%) & count across INR income bands</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.income_bracket_trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="bracket" tick={{ fontSize: 9 }} />
                    <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip
                      formatter={(val, name) =>
                        name.includes("%") ? formatPct(val) : val
                      }
                    />
                    <Legend />
                    <Bar
                      yAxisId="left"
                      dataKey="count"
                      name="Applications"
                      fill="#334155"
                      radius={[4, 4, 0, 0]}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="avg_default_prob"
                      name="Avg PD (%)"
                      stroke="#ef4444"
                      strokeWidth={2.5}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900 mb-1">
                Loan Purpose Risk Analysis
              </h3>
              <p className="text-xs text-slate-500 mb-4">Mean PD (%) by stated borrowing purpose</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={data.loan_purpose_analysis}
                    layout="vertical"
                    margin={{ left: 24 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis
                      type="number"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 10 }}
                    />
                    <YAxis
                      type="category"
                      dataKey="loan_purpose"
                      width={118}
                      tick={{ fontSize: 10 }}
                    />
                    <Tooltip formatter={(val) => formatPct(val)} />
                    <Bar
                      dataKey="avg_default_prob"
                      name="Avg PD (%)"
                      fill="#0284c7"
                      radius={[0, 6, 6, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
