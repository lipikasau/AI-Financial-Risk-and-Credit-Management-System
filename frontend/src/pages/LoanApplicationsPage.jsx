import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Eye,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { Modal } from "../components/Modal";
import { RiskBadge } from "../components/RiskBadge";
import { formatINR } from "../utils/formatters";

const EMPTY_FORM = {
  applicant_id: "",
  applicant_name: "",
  age: 34,
  annual_income: 850000,
  employment_status: "Employed",
  employment_duration: 5.0,
  loan_amount: 320000,
  loan_purpose: "Debt Consolidation",
  existing_debt: 180000,
  credit_history_length: 8.5,
  previous_defaults: 0,
  existing_loans_count: 2,
  debt_to_income_ratio: 0.28,
  credit_score: 690,
  region: "Central",
  application_status: "Pending Review",
  decision_rationale: "",
  override_model_risk: false,
};

export function LoanApplicationsPage() {
  const { isAdmin } = useAuth();
  const { addToast } = useToast();

  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [empFilter, setEmpFilter] = useState("All");
  const [riskFilter, setRiskFilter] = useState("All");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState("desc");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const [detailApp, setDetailApp] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);

  const fetchApps = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.listApplications({
        search: search || undefined,
        application_status: statusFilter,
        employment_status: empFilter,
        risk_category: riskFilter,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: 12,
      });
      setRows(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err) {
      setError(err.message || "Failed to load loan applications.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, empFilter, riskFilter, sortBy, sortOrder, page]);

  useEffect(() => {
    fetchApps();
  }, [fetchApps]);

  const toggleSort = (col) => {
    if (sortBy === col) {
      setSortOrder((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortOrder("desc");
    }
    setPage(1);
  };

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  };

  const openEdit = (app) => {
    setEditingId(app.id);
    setForm({
      applicant_id: app.applicant_id,
      applicant_name: app.applicant_name,
      age: app.age,
      annual_income: app.annual_income,
      employment_status: app.employment_status,
      employment_duration: app.employment_duration,
      loan_amount: app.loan_amount,
      loan_purpose: app.loan_purpose,
      existing_debt: app.existing_debt,
      credit_history_length: app.credit_history_length,
      previous_defaults: app.previous_defaults,
      existing_loans_count: app.existing_loans_count,
      debt_to_income_ratio: app.debt_to_income_ratio,
      credit_score: app.credit_score,
      region: app.region,
      application_status: app.application_status,
      decision_rationale: "",
      override_model_risk: false,
    });
    setFormOpen(true);
  };

  const openDetail = async (id) => {
    try {
      const detail = await api.getApplication(id);
      setDetailApp(detail);
    } catch (err) {
      addToast(err.message || "Failed to load details", "error");
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const numericPayload = {
        applicant_name: form.applicant_name,
        age: Number(form.age),
        annual_income: Number(form.annual_income),
        employment_status: form.employment_status,
        employment_duration: Number(form.employment_duration),
        loan_amount: Number(form.loan_amount),
        loan_purpose: form.loan_purpose,
        existing_debt: Number(form.existing_debt),
        credit_history_length: Number(form.credit_history_length),
        previous_defaults: Number(form.previous_defaults),
        existing_loans_count: Number(form.existing_loans_count),
        debt_to_income_ratio: Number(form.debt_to_income_ratio),
        credit_score: Number(form.credit_score),
        region: form.region,
        application_status: form.application_status,
      };
      if (editingId) {
        await api.updateApplication(editingId, {
          ...numericPayload,
          decision_rationale: form.decision_rationale || undefined,
          override_model_risk: form.override_model_risk,
        });
        addToast("Application updated & audited.", "success");
      } else {
        if (form.applicant_id.trim()) {
          numericPayload.applicant_id = form.applicant_id.trim();
        }
        await api.createApplication(numericPayload, true);
        addToast("Synthetic application created & scored by ML model.", "success");
      }
      setFormOpen(false);
      fetchApps();
    } catch (err) {
      addToast(err.message || "Validation failed.", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.deleteApplication(deleteTarget.id);
      addToast(`Deleted test record ${deleteTarget.applicant_id}.`, "success");
      setDeleteTarget(null);
      fetchApps();
    } catch (err) {
      addToast(err.message || "Delete failed.", "error");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Loan Applications</h2>
          <p className="text-sm text-slate-500">
            Manage synthetic credit applications, inspect risk triage, and log human analyst reviews.
          </p>
        </div>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-navy-900 hover:bg-navy-800 text-white text-sm font-semibold shadow-sm transition self-start"
        >
          <Plus className="h-4 w-4" />
          New Synthetic Application
        </button>
      </div>

      {/* Search & Filters */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by Applicant ID or Name..."
            className="w-full rounded-lg border border-slate-200 pl-9 pr-3 py-2 text-sm focus:ring-2 focus:ring-navy-800 focus:outline-none"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium bg-white"
        >
          <option value="All">All Statuses</option>
          <option value="Pending Review">Pending Review</option>
          <option value="Under Review">Under Review</option>
          <option value="Approved">Approved</option>
          <option value="Rejected">Rejected</option>
        </select>
        <select
          value={empFilter}
          onChange={(e) => {
            setEmpFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium bg-white"
        >
          <option value="All">All Employment</option>
          <option value="Employed">Employed</option>
          <option value="Self-Employed">Self-Employed</option>
          <option value="Contract">Contract</option>
          <option value="Retired">Retired</option>
          <option value="Unemployed">Unemployed</option>
        </select>
        <select
          value={riskFilter}
          onChange={(e) => {
            setRiskFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium bg-white"
        >
          <option value="All">All Risk Tiers</option>
          <option value="Low">Low Risk</option>
          <option value="Medium">Medium Risk</option>
          <option value="High">High Risk</option>
        </select>
      </div>

      <ErrorBanner message={error} onRetry={fetchApps} />

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSpinner label="Loading loan applications..." />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    <th className="px-4 py-3 cursor-pointer" onClick={() => toggleSort("applicant_id")}>
                      <span className="inline-flex items-center gap-1">
                        Applicant <ArrowUpDown className="h-3 w-3" />
                      </span>
                    </th>
                    <th className="px-4 py-3">Employment & Purpose</th>
                    <th className="px-4 py-3 cursor-pointer" onClick={() => toggleSort("loan_amount")}>
                      <span className="inline-flex items-center gap-1">
                        Loan / Income <ArrowUpDown className="h-3 w-3" />
                      </span>
                    </th>
                    <th className="px-4 py-3 cursor-pointer" onClick={() => toggleSort("credit_score")}>
                      <span className="inline-flex items-center gap-1">
                        Score / DTI <ArrowUpDown className="h-3 w-3" />
                      </span>
                    </th>
                    <th className="px-4 py-3">Model Risk</th>
                    <th className="px-4 py-3">Review Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-sm">
                  {rows.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-12 text-center text-slate-500">
                        No applications match your current search or filter criteria.
                      </td>
                    </tr>
                  ) : (
                    rows.map((app) => (
                      <tr key={app.id} className="hover:bg-slate-50/80 transition">
                        <td className="px-4 py-3">
                          <p className="font-semibold text-slate-900">{app.applicant_name}</p>
                          <p className="text-xs text-slate-500 font-mono">{app.applicant_id}</p>
                        </td>
                        <td className="px-4 py-3">
                          <p className="text-slate-800 font-medium">{app.employment_status}</p>
                          <p className="text-xs text-slate-500">{app.loan_purpose}</p>
                        </td>
                        <td className="px-4 py-3">
                          <p className="font-semibold text-slate-900">
                            {formatINR(app.loan_amount)}
                          </p>
                          <p className="text-xs text-slate-500">
                            Inc: {formatINR(app.annual_income)}
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          <p className="font-semibold text-slate-900">{app.credit_score}</p>
                          <p className="text-xs text-slate-500">
                            DTI: {(app.debt_to_income_ratio * 100).toFixed(1)}%
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-col gap-1 items-start">
                            <RiskBadge label={app.latest_risk_category} />
                            {app.latest_default_probability !== null && (
                              <span className="text-[11px] text-slate-500 font-mono">
                                PD {(app.latest_default_probability * 100).toFixed(1)}%
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <RiskBadge label={app.application_status} />
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1">
                            <button
                              onClick={() => openDetail(app.id)}
                              title="View Details"
                              className="p-1.5 rounded-lg text-slate-500 hover:text-navy-900 hover:bg-slate-100"
                            >
                              <Eye className="h-4 w-4" />
                            </button>
                            <button
                              onClick={() => openEdit(app)}
                              title="Edit / Review"
                              className="p-1.5 rounded-lg text-slate-500 hover:text-sky-700 hover:bg-sky-50"
                            >
                              <Edit3 className="h-4 w-4" />
                            </button>
                            {isAdmin && (
                              <button
                                onClick={() => setDeleteTarget(app)}
                                title="Delete Test Record"
                                className="p-1.5 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50"
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="px-4 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
              <span>
                Showing page <strong>{page}</strong> of <strong>{totalPages}</strong> ({total.toLocaleString()} records)
              </span>
              <div className="flex items-center gap-2">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 hover:bg-slate-100"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </button>
                <button
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white disabled:opacity-40 hover:bg-slate-100"
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Create / Edit Modal */}
      <Modal
        isOpen={formOpen}
        onClose={() => setFormOpen(false)}
        title={editingId ? `Edit & Review ${form.applicant_id}` : "New Synthetic Loan Application"}
        subtitle="All fields are validated; saving a new record triggers decision-support risk & anomaly scoring."
        size="xl"
      >
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {!editingId && (
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Applicant ID (optional)
                </label>
                <input
                  type="text"
                  value={form.applicant_id}
                  onChange={(e) => setForm({ ...form, applicant_id: e.target.value })}
                  placeholder="Auto-generated if blank"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            )}
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Applicant Name *
              </label>
              <input
                type="text"
                required
                value={form.applicant_name}
                onChange={(e) => setForm({ ...form, applicant_name: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Age (18-100) *</label>
              <input
                type="number"
                required
                min={18}
                max={100}
                value={form.age}
                onChange={(e) => setForm({ ...form, age: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Annual Income (INR ₹) *
              </label>
              <input
                type="number"
                required
                min={1}
                step="100"
                value={form.annual_income}
                onChange={(e) => setForm({ ...form, annual_income: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Employment Status *
              </label>
              <select
                value={form.employment_status}
                onChange={(e) => setForm({ ...form, employment_status: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="Employed">Employed</option>
                <option value="Self-Employed">Self-Employed</option>
                <option value="Contract">Contract</option>
                <option value="Retired">Retired</option>
                <option value="Unemployed">Unemployed</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Employment Duration (yrs) *
              </label>
              <input
                type="number"
                required
                min={0}
                max={60}
                step="0.5"
                value={form.employment_duration}
                onChange={(e) => setForm({ ...form, employment_duration: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Loan Amount (INR ₹) *
              </label>
              <input
                type="number"
                required
                min={100}
                step="100"
                value={form.loan_amount}
                onChange={(e) => setForm({ ...form, loan_amount: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Loan Purpose *
              </label>
              <select
                value={form.loan_purpose}
                onChange={(e) => setForm({ ...form, loan_purpose: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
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
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Existing Debt (INR ₹) *
              </label>
              <input
                type="number"
                required
                min={0}
                step="100"
                value={form.existing_debt}
                onChange={(e) => setForm({ ...form, existing_debt: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Credit History Length (yrs) *
              </label>
              <input
                type="number"
                required
                min={0}
                max={70}
                step="0.5"
                value={form.credit_history_length}
                onChange={(e) => setForm({ ...form, credit_history_length: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Previous Defaults *
              </label>
              <input
                type="number"
                required
                min={0}
                max={30}
                value={form.previous_defaults}
                onChange={(e) => setForm({ ...form, previous_defaults: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Existing Loans Count *
              </label>
              <input
                type="number"
                required
                min={0}
                max={50}
                value={form.existing_loans_count}
                onChange={(e) => setForm({ ...form, existing_loans_count: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Debt-to-Income Ratio (0-5) *
              </label>
              <input
                type="number"
                required
                min={0}
                max={5}
                step="0.01"
                value={form.debt_to_income_ratio}
                onChange={(e) => setForm({ ...form, debt_to_income_ratio: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Credit Score (300-850) *
              </label>
              <input
                type="number"
                required
                min={300}
                max={850}
                value={form.credit_score}
                onChange={(e) => setForm({ ...form, credit_score: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Synthetic Region *
              </label>
              <select
                value={form.region}
                onChange={(e) => setForm({ ...form, region: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="North">North</option>
                <option value="South">South</option>
                <option value="East">East</option>
                <option value="West">West</option>
                <option value="Central">Central</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Human Review Status
              </label>
              <select
                value={form.application_status}
                onChange={(e) => setForm({ ...form, application_status: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="Pending Review">Pending Review</option>
                <option value="Under Review">Under Review</option>
                <option value="Approved">Approved</option>
                <option value="Rejected">Rejected</option>
              </select>
            </div>
          </div>

          {editingId && (
            <div className="pt-2 border-t border-slate-200 space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Analyst Review Rationale (Recorded in Audit Trail)
                </label>
                <textarea
                  rows={2}
                  value={form.decision_rationale}
                  onChange={(e) => setForm({ ...form, decision_rationale: e.target.value })}
                  placeholder="Document rationale for any status change or risk override..."
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={form.override_model_risk}
                  onChange={(e) => setForm({ ...form, override_model_risk: e.target.checked })}
                  className="rounded border-slate-300"
                />
                Flag as manual override of model risk recommendation
              </label>
            </div>
          )}

          <div className="flex justify-end gap-3 pt-4 border-t border-slate-200">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="px-4 py-2 rounded-xl border border-slate-200 text-sm font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2 rounded-xl bg-navy-900 hover:bg-navy-800 text-white text-sm font-semibold disabled:opacity-60"
            >
              {saving ? "Saving..." : editingId ? "Update Application" : "Create & Score"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Detail Modal */}
      <Modal
        isOpen={Boolean(detailApp)}
        onClose={() => setDetailApp(null)}
        title={detailApp ? `${detailApp.applicant_name} (${detailApp.applicant_id})` : ""}
        subtitle="Synthetic Applicant Profile & Review Audit History"
        size="lg"
      >
        {detailApp && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[11px] text-slate-500">Loan Amount (INR)</p>
                <p className="text-sm font-bold">{formatINR(detailApp.loan_amount)}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[11px] text-slate-500">Annual Income (INR)</p>
                <p className="text-sm font-bold">{formatINR(detailApp.annual_income)}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[11px] text-slate-500">Credit Score</p>
                <p className="text-sm font-bold">{detailApp.credit_score}</p>
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <p className="text-[11px] text-slate-500">Model Risk</p>
                <div className="mt-0.5 flex items-center gap-2">
                  <RiskBadge label={detailApp.latest_risk_category} />
                  {detailApp.latest_default_probability !== null && (
                    <span className="text-xs font-mono">
                      {(detailApp.latest_default_probability * 100).toFixed(1)}%
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
              <div><span className="text-slate-500">Age:</span> <strong>{detailApp.age}</strong></div>
              <div><span className="text-slate-500">Employment:</span> <strong>{detailApp.employment_status} ({detailApp.employment_duration} yrs)</strong></div>
              <div><span className="text-slate-500">Purpose:</span> <strong>{detailApp.loan_purpose}</strong></div>
              <div><span className="text-slate-500">Existing Debt:</span> <strong>{formatINR(detailApp.existing_debt)}</strong></div>
              <div><span className="text-slate-500">DTI Ratio:</span> <strong>{(detailApp.debt_to_income_ratio * 100).toFixed(1)}%</strong></div>
              <div><span className="text-slate-500">Credit History:</span> <strong>{detailApp.credit_history_length} yrs</strong></div>
              <div><span className="text-slate-500">Prev Defaults:</span> <strong>{detailApp.previous_defaults}</strong></div>
              <div><span className="text-slate-500">Existing Loans:</span> <strong>{detailApp.existing_loans_count}</strong></div>
              <div><span className="text-slate-500">Region:</span> <strong>{detailApp.region}</strong></div>
            </div>

            <div className="border-t border-slate-200 pt-4">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                Application Review History
              </h4>
              {detailApp.reviews?.length ? (
                <div className="space-y-2">
                  {detailApp.reviews.map((rev) => (
                    <div key={rev.id} className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">
                          {rev.previous_status} → {rev.new_status}
                          {rev.override_model_risk && (
                            <span className="ml-2 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800">
                              Risk Override
                            </span>
                          )}
                        </span>
                        <span className="text-slate-400">
                          {new Date(rev.reviewed_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="text-slate-600 mt-1">{rev.decision_rationale}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">No review transitions recorded yet.</p>
              )}
            </div>
          </div>
        )}
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Confirm Test Record Deletion"
        size="sm"
      >
        <p className="text-sm text-slate-600 mb-5">
          Are you sure you want to permanently delete synthetic record{" "}
          <strong>{deleteTarget?.applicant_id}</strong> ({deleteTarget?.applicant_name})?
          This action is logged in the immutable audit trail.
        </p>
        <div className="flex justify-end gap-3">
          <button
            onClick={() => setDeleteTarget(null)}
            className="px-4 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
          >
            Cancel
          </button>
          <button
            onClick={handleDelete}
            className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-sm font-semibold"
          >
            Delete Record
          </button>
        </div>
      </Modal>
    </div>
  );
}
