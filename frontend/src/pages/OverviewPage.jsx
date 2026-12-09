import React, { useCallback, useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertCircle,
  AlertOctagon,
  CheckCircle2,
  FileSpreadsheet,
  IndianRupee,
  Percent,
  RotateCcw,
  ShieldAlert,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { api } from "../services/api";
import { KPICard } from "../components/KPICard";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { formatINR, formatINRCompact, formatPct } from "../utils/formatters";

const RISK_COLORS = { Low: "#10b981", Medium: "#f59e0b", High: "#ef4444" };
const STATUS_COLORS = {
  Approved: "#10b981",
  "Pending Review": "#64748b",
  "Under Review": "#0284c7",
  Rejected: "#ef4444",
};

const INITIAL_FILTERS = {
  date_from: "",
  date_to: "",
  loan_purpose: "All",
  employment_status: "All",
  risk_category: "All",
  application_status: "All",
};

function MonthlyTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{label}</p>
      <p className="text-slate-600">
        Total Applications: <strong className="text-slate-900">{row.total}</strong>
      </p>
      <p className="text-emerald-700">
        Approved: <strong>{row.approved}</strong>
      </p>
      <p className="text-rose-700">
        Rejected: <strong>{row.rejected}</strong> ({formatPct(row.rejection_rate)} rejection rate)
      </p>
      <p className="text-amber-700">
        High-Risk: <strong>{row.high_risk}</strong> ({formatPct(row.high_risk_pct)} of{" "}
        {row.scored} scored)
      </p>
    </div>
  );
}

function EmploymentTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{label}</p>
      <p className="text-slate-500">
        Total: <strong className="text-slate-800">{row.total}</strong> (Scored: {row.scored_total}
        {row.unscored > 0 ? `, Unscored: ${row.unscored}` : ""})
      </p>
      <div className="pt-1 border-t border-slate-100 space-y-0.5">
        <p className="text-emerald-700">
          Low: <strong>{row.Low}</strong> ({formatPct(row.low_pct)})
        </p>
        <p className="text-amber-700">
          Medium: <strong>{row.Medium}</strong> ({formatPct(row.medium_pct)})
        </p>
        <p className="text-rose-700">
          High: <strong>{row.High}</strong> ({formatPct(row.high_pct)})
        </p>
      </div>
    </div>
  );
}

function OverviewScatterTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const pt = payload[0]?.payload;
  if (!pt) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-mono font-bold text-navy-900">
        {pt.applicant_id} — {pt.applicant_name}
      </p>
      <p className="text-slate-600">
        Loan Amount: <strong className="text-slate-900">{formatINR(pt.loan_amount)}</strong>
      </p>
      <p className="text-slate-600">
        Predicted PD: <strong className="text-slate-900">{formatPct(pt.default_probability)}</strong>
      </p>
      <p className="text-slate-600">
        Risk Category: <strong>{pt.risk_category}</strong>
      </p>
    </div>
  );
}

function RegionalOverviewTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const r = payload[0]?.payload;
  if (!r) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs space-y-1">
      <p className="font-bold text-slate-900">{r.region_label}</p>
      <p className="text-slate-600">
        Applications: <strong className="text-slate-900">{r.applications}</strong>
      </p>
      <p className="text-slate-600">
        Total Exposure: <strong className="text-slate-900">{formatINR(r.total_exposure)}</strong>
      </p>
      <p className="text-sky-700">
        Avg Predicted PD: <strong>{formatPct(r.avg_default_prob)}</strong>
      </p>
      <p className="text-rose-700">
        High-Risk Share: <strong>{formatPct(r.high_risk_rate)}</strong> ({r.high_risk_count} apps)
      </p>
    </div>
  );
}

export function OverviewPage() {
  const [filters, setFilters] = useState(INITIAL_FILTERS);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchOverview = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.getOverviewAnalytics(filters);
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load dashboard overview.");
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    fetchOverview();
  }, [fetchOverview]);

  const kpis = data?.kpis;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Portfolio Risk Overview</h2>
          <p className="text-sm text-slate-500">
            Real-time metrics derived from synthetic INR (₹) database applications and validated ML risk scores.
          </p>
        </div>
        <button
          onClick={() => setFilters(INITIAL_FILTERS)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 transition self-start"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Filters
        </button>
      </div>

      {/* Filters Bar */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Date From
          </label>
          <input
            type="date"
            value={filters.date_from}
            onChange={(e) => setFilters({ ...filters, date_from: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs focus:ring-2 focus:ring-navy-800 focus:outline-none"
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
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs focus:ring-2 focus:ring-navy-800 focus:outline-none"
          />
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-slate-500 uppercase mb-1">
            Loan Type
          </label>
          <select
            value={filters.loan_purpose}
            onChange={(e) => setFilters({ ...filters, loan_purpose: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white focus:ring-2 focus:ring-navy-800"
          >
            <option value="All">All Purposes</option>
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
            Employment
          </label>
          <select
            value={filters.employment_status}
            onChange={(e) => setFilters({ ...filters, employment_status: e.target.value })}
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white focus:ring-2 focus:ring-navy-800"
          >
            <option value="All">All Statuses</option>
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
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white focus:ring-2 focus:ring-navy-800"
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
            className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white focus:ring-2 focus:ring-navy-800"
          >
            <option value="All">All Statuses</option>
            <option value="Approved">Approved</option>
            <option value="Rejected">Rejected</option>
            <option value="Pending Review">Pending Review</option>
            <option value="Under Review">Under Review</option>
          </select>
        </div>
      </div>

      <ErrorBanner message={error} onRetry={fetchOverview} />

      {loading ? (
        <LoadingSpinner label="Computing portfolio metrics from database..." />
      ) : kpis ? (
        <>
          {kpis.unscored_applications > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 flex items-start gap-3 text-xs text-amber-900">
              <AlertCircle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <strong>Missing Predictions Isolated:</strong> {kpis.unscored_applications}{" "}
                application(s) have no completed ML prediction yet and are excluded from risk-tier counts and average PD (never treated as zero-risk).
              </div>
            </div>
          )}

          {/* 6 Operational KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
            <KPICard
              title="Total Applications"
              value={kpis.total_applications.toLocaleString()}
              subtitle={`${kpis.pending_review_applications} awaiting review`}
              icon={FileSpreadsheet}
              accent="navy"
            />
            <KPICard
              title="Approved"
              value={kpis.approved_applications.toLocaleString()}
              subtitle={
                kpis.total_applications
                  ? `${((kpis.approved_applications / kpis.total_applications) * 100).toFixed(1)}% of portfolio`
                  : "0%"
              }
              icon={CheckCircle2}
              accent="emerald"
            />
            <KPICard
              title="Rejected"
              value={kpis.rejected_applications.toLocaleString()}
              subtitle={
                kpis.total_applications
                  ? `${((kpis.rejected_applications / kpis.total_applications) * 100).toFixed(1)}% of portfolio`
                  : "0%"
              }
              icon={XCircle}
              accent="rose"
            />
            <KPICard
              title="High-Risk Flagged"
              value={kpis.high_risk_applications.toLocaleString()}
              subtitle={`${kpis.open_anomaly_alerts} open anomaly alerts`}
              icon={AlertOctagon}
              accent="amber"
            />
            <KPICard
              title="Avg Predicted PD"
              value={`${(kpis.average_default_probability * 100).toFixed(1)}%`}
              subtitle={`Across ${kpis.scored_applications.toLocaleString()} scored apps`}
              icon={Percent}
              accent="sky"
            />
            <KPICard
              title="Model Accuracy"
              value={`${(kpis.model_accuracy * 100).toFixed(1)}%`}
              subtitle={`AUC ${(kpis.model_roc_auc * 100).toFixed(1)}% • Recall ${(kpis.model_default_recall * 100).toFixed(1)}%`}
              icon={Activity}
              accent="indigo"
            />
          </div>

          {/* 3 Financial Exposure KPI Cards (INR) */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <KPICard
              title="Total Loan Exposure (INR)"
              value={formatINR(kpis.total_loan_exposure)}
              subtitle={`Aggregate synthetic principal (${formatINRCompact(kpis.total_loan_exposure)})`}
              icon={IndianRupee}
              accent="navy"
            />
            <KPICard
              title="High-Risk Loan Exposure (INR)"
              value={formatINR(kpis.high_risk_loan_exposure)}
              subtitle={
                kpis.total_loan_exposure
                  ? `${((kpis.high_risk_loan_exposure / kpis.total_loan_exposure) * 100).toFixed(1)}% of total exposure`
                  : "0% of total exposure"
              }
              icon={ShieldAlert}
              accent="rose"
            />
            <KPICard
              title="Average Loan Amount (INR)"
              value={formatINR(kpis.average_loan_amount)}
              subtitle="Mean requested principal per application"
              icon={TrendingUp}
              accent="sky"
            />
          </div>

          {/* Charts Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* 1. Approval vs Rejection Distribution */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Application Review Status Distribution
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Human-reviewed outcomes vs pending triage queue
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.approval_distribution}
                      dataKey="count"
                      nameKey="status"
                      cx="50%"
                      cy="50%"
                      innerRadius={55}
                      outerRadius={90}
                      paddingAngle={3}
                    >
                      {data.approval_distribution.map((entry) => (
                        <Cell
                          key={entry.status}
                          fill={STATUS_COLORS[entry.status] || "#94a3b8"}
                        />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 2. Credit Risk Distribution */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Credit Risk Distribution
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Configurable thresholds: Low (&lt;30%), Medium (30-65%), High (≥65%)
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.risk_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="risk_category" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Applications" radius={[8, 8, 0, 0]}>
                      {data.risk_distribution.map((entry) => (
                        <Cell
                          key={entry.risk_category}
                          fill={RISK_COLORS[entry.risk_category] || "#1e293b"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 3. Monthly Loan Application Trends (Exactly 12 Months) */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm lg:col-span-2">
              <h3 className="text-sm font-bold text-slate-900">
                Monthly Loan Application Trends (Past 12 Months)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                12-month application volume, approvals, rejection rate (%), and high-risk share (%)
              </p>
              <div className="h-72">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.monthly_trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip content={<MonthlyTooltip />} />
                    <Legend />
                    <Bar
                      yAxisId="left"
                      dataKey="total"
                      name="Total Applications"
                      fill="#0B132B"
                      radius={[4, 4, 0, 0]}
                    />
                    <Bar
                      yAxisId="left"
                      dataKey="approved"
                      name="Approved"
                      fill="#10b981"
                      radius={[4, 4, 0, 0]}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="rejection_rate"
                      name="Rejection Rate (%)"
                      stroke="#f59e0b"
                      strokeWidth={2.5}
                      dot={{ r: 3 }}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="high_risk_pct"
                      name="High-Risk (%)"
                      stroke="#ef4444"
                      strokeWidth={2.5}
                      dot={{ r: 3 }}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 4A. Risk Distribution by Employment Type (Retained Stacked Count Chart) */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Risk Distribution by Employment Type (Counts)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Stacked application counts across borrower employment categories
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.risk_by_employment}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="employment_status" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip content={<EmploymentTooltip />} />
                    <Legend />
                    <Bar dataKey="Low" stackId="a" fill="#10b981" />
                    <Bar dataKey="Medium" stackId="a" fill="#f59e0b" />
                    <Bar dataKey="High" stackId="a" fill="#ef4444" radius={[4, 4, 0, 0]} />
                    {kpis.unscored_applications > 0 && (
                      <Bar dataKey="unscored" name="Unscored" stackId="a" fill="#94a3b8" />
                    )}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 4B. Risk Distribution by Employment Type (100% Stacked Percentage Chart) */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Employment Risk Mix (100% Stacked %)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Low, Medium, and High risk percentages across employment categories (hover for counts)
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.risk_by_employment}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="employment_status" tick={{ fontSize: 11 }} />
                    <YAxis
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip content={<EmploymentTooltip />} />
                    <Legend />
                    <Bar dataKey="low_pct" name="Low (%)" stackId="pct" fill="#10b981" />
                    <Bar dataKey="medium_pct" name="Medium (%)" stackId="pct" fill="#f59e0b" />
                    <Bar
                      dataKey="high_pct"
                      name="High (%)"
                      stackId="pct"
                      fill="#ef4444"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 5. Loan Amount vs Default Probability (INR) */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Loan Amount (INR) vs Predicted Default Probability (%)
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Sampled portfolio scatter showing INR exposure concentration vs PD
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart>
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
                      name="PD %"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip cursor={{ strokeDasharray: "3 3" }} content={<OverviewScatterTooltip />} />
                    <Scatter
                      name="Applications"
                      data={data.loan_vs_probability}
                      fill="#0284c7"
                      fillOpacity={0.65}
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* 6. Credit Score Distribution */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
              <h3 className="text-sm font-bold text-slate-900">
                Credit Score Distribution & Average Default Probability
              </h3>
              <p className="text-xs text-slate-500 mb-4">
                Applicant volume vs mean predicted PD (%) across score bands (non-causal)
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
                    <Tooltip
                      formatter={(val, name) =>
                        name.includes("%") ? formatPct(val) : val
                      }
                    />
                    <Legend />
                    <Bar
                      yAxisId="left"
                      dataKey="count"
                      name="Applicants"
                      fill="#1C2541"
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

            {/* 7. Regional Risk Comparison (Synthetic Regions with Count & INR Exposure) */}
            <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm lg:col-span-2">
              <div className="flex items-center justify-between gap-2 mb-1">
                <h3 className="text-sm font-bold text-slate-900">
                  Regional Risk Comparison (Synthetic Regions)
                </h3>
                <span className="px-2 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[10px] font-semibold text-slate-600">
                  100% Synthetic Regional Data (INR ₹)
                </span>
              </div>
              <p className="text-xs text-slate-500 mb-4">
                Application count, total loan exposure (INR ₹), average predicted PD (%), and high-risk percentage (%)
              </p>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={data.regional_risk}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="region" tick={{ fontSize: 12 }} />
                    <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={[0, 100]}
                      tickFormatter={(v) => `${v}%`}
                      tick={{ fontSize: 11 }}
                    />
                    <Tooltip content={<RegionalOverviewTooltip />} />
                    <Legend />
                    <Bar
                      yAxisId="left"
                      dataKey="applications"
                      name="Applications"
                      fill="#0B132B"
                      radius={[4, 4, 0, 0]}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="avg_default_prob"
                      name="Avg PD (%)"
                      stroke="#0284c7"
                      strokeWidth={2.5}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="high_risk_rate"
                      name="High-Risk Rate (%)"
                      stroke="#ef4444"
                      strokeWidth={2.5}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs border-t border-slate-200">
                  <thead>
                    <tr className="text-slate-500 uppercase">
                      <th className="py-2">Synthetic Region</th>
                      <th className="py-2 text-right">Applications</th>
                      <th className="py-2 text-right">Total Exposure (INR)</th>
                      <th className="py-2 text-right">Avg Predicted PD</th>
                      <th className="py-2 text-right">High-Risk %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.regional_risk.map((r) => (
                      <tr key={r.region}>
                        <td className="py-1.5 font-medium text-slate-800">{r.region_label}</td>
                        <td className="py-1.5 text-right font-mono">{r.applications}</td>
                        <td className="py-1.5 text-right font-mono">{formatINR(r.total_exposure)}</td>
                        <td className="py-1.5 text-right font-mono text-sky-700">
                          {formatPct(r.avg_default_prob)}
                        </td>
                        <td className="py-1.5 text-right font-mono font-semibold text-rose-700">
                          {formatPct(r.high_risk_rate)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
