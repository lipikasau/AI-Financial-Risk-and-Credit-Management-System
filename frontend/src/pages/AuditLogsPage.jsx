import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Lock, Search, ShieldCheck, ShieldAlert } from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { formatIST } from "../utils/formatters";

const formatDiffValue = (val) => {
  if (val === undefined) return "—";
  if (val === null) return "null";
  if (typeof val === "object") return JSON.stringify(val);
  return String(val);
};

export function AuditLogsPage() {
  const { isAdmin } = useAuth();
  const [data, setData] = useState(null);
  const [actionFilter, setActionFilter] = useState("All");
  const [entityTypeFilter, setEntityTypeFilter] = useState("All");
  const [usernameFilter, setUsernameFilter] = useState("");
  const [searchIdFilter, setSearchIdFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [expandedRawIds, setExpandedRawIds] = useState({});
  const [chainResult, setChainResult] = useState(null);
  const [verifyingChain, setVerifyingChain] = useState(false);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchLogs = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await api.listAuditLogs({
        action: actionFilter,
        entity_type: entityTypeFilter,
        username: usernameFilter || undefined,
        search_id: searchIdFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        page,
        page_size: 20,
      });
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [isAdmin, actionFilter, entityTypeFilter, usernameFilter, searchIdFilter, dateFrom, dateTo, page]);

  useEffect(() => {
    fetchLogs();
  }, [fetchLogs]);

  const handleVerifyChain = async () => {
    setVerifyingChain(true);
    try {
      const res = await api.verifyAuditChain();
      setChainResult(res);
    } catch (err) {
      setError(err.message || "Failed to verify audit log hash chain.");
    } finally {
      setVerifyingChain(false);
    }
  };

  const toggleRawJson = (id) => {
    setExpandedRawIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  if (!isAdmin) {
    return (
      <div className="bg-white rounded-2xl border border-slate-200 p-12 text-center max-w-lg mx-auto mt-10 shadow-sm">
        <div className="h-12 w-12 rounded-full bg-amber-50 border border-amber-200 text-amber-600 flex items-center justify-center mx-auto mb-4">
          <Lock className="h-6 w-6" />
        </div>
        <h3 className="text-lg font-bold text-slate-900">Administrator Access Required</h3>
        <p className="text-sm text-slate-500 mt-2">
          In accordance with internal control segregation of duties, immutable system audit
          logs are restricted to <strong>Admin</strong> accounts (enforced by backend RBAC).
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900">Internal Controls &amp; Audit Logs</h2>
          <p className="text-sm text-slate-500">
            Immutable hash-chained trail of authentication events, application edits, predictions, reviews, model activations, and report exports.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {chainResult && (
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                chainResult.valid
                  ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                  : "bg-rose-50 text-rose-800 border-rose-200"
              }`}
            >
              {chainResult.valid ? (
                <ShieldCheck className="h-4 w-4 text-emerald-600" />
              ) : (
                <ShieldAlert className="h-4 w-4 text-rose-600" />
              )}
              {chainResult.valid
                ? `Hash Chain Verified (${chainResult.entries_checked ?? chainResult.checked_entries} entries)`
                : `Tampering Detected (seq #${chainResult.first_broken_sequence_no ?? "?"})`}
            </span>
          )}
          <button
            type="button"
            onClick={handleVerifyChain}
            disabled={verifyingChain}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-navy-900 bg-navy-900 hover:bg-navy-800 text-white text-xs font-semibold disabled:opacity-60"
          >
            <ShieldCheck className="h-4 w-4" />
            {verifyingChain ? "Verifying..." : "Verify Hash Chain"}
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[160px]">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={usernameFilter}
            onChange={(e) => {
              setUsernameFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Filter by username..."
            className="w-full rounded-lg border border-slate-200 pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <div className="relative flex-1 min-w-[180px]">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchIdFilter}
            onChange={(e) => {
              setSearchIdFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Applicant / Assessment / Entity ID..."
            className="w-full rounded-lg border border-slate-200 pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <select
          value={actionFilter}
          onChange={(e) => {
            setActionFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-3 py-2 text-xs bg-white font-medium"
        >
          <option value="All">All Actions</option>
          <option value="USER_LOGIN">USER_LOGIN</option>
          <option value="USER_LOGIN_FAILED">USER_LOGIN_FAILED</option>
          <option value="USER_REGISTERED">USER_REGISTERED</option>
          <option value="USER_CREATED_BY_ADMIN">USER_CREATED_BY_ADMIN</option>
          <option value="USER_ROLE_UPDATED">USER_ROLE_UPDATED</option>
          <option value="APPLICATION_CREATED">APPLICATION_CREATED</option>
          <option value="APPLICATION_MODIFIED">APPLICATION_MODIFIED</option>
          <option value="APPLICATION_REVIEWED">APPLICATION_REVIEWED</option>
          <option value="APPLICATION_DELETED">APPLICATION_DELETED</option>
          <option value="RISK_PREDICTION_GENERATED">RISK_PREDICTION_GENERATED</option>
          <option value="WHAT_IF_SIMULATION_EVALUATED">WHAT_IF_SIMULATION_EVALUATED</option>
          <option value="ASSESSMENT_REVIEWED">ASSESSMENT_REVIEWED</option>
          <option value="ANOMALY_STATUS_UPDATED">ANOMALY_STATUS_UPDATED</option>
          <option value="MODEL_VERSION_REGISTERED">MODEL_VERSION_REGISTERED</option>
          <option value="MODEL_VERSION_ACTIVATED">MODEL_VERSION_ACTIVATED</option>
          <option value="PORTFOLIO_RESCORED">PORTFOLIO_RESCORED</option>
          <option value="SYNTHETIC_PORTFOLIO_SEEDED">SYNTHETIC_PORTFOLIO_SEEDED</option>
          <option value="REPORT_GENERATED">REPORT_GENERATED</option>
        </select>
        <select
          value={entityTypeFilter}
          onChange={(e) => {
            setEntityTypeFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-3 py-2 text-xs bg-white font-medium"
        >
          <option value="All">All Entity Types</option>
          <option value="user">user</option>
          <option value="loan_application">loan_application</option>
          <option value="credit_prediction">credit_prediction</option>
          <option value="what_if_simulation">what_if_simulation</option>
          <option value="anomaly_alert">anomaly_alert</option>
          <option value="model_version">model_version</option>
          <option value="report">report</option>
        </select>
        <input
          type="date"
          aria-label="Date from"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-2.5 py-2 text-xs bg-white"
        />
        <input
          type="date"
          aria-label="Date to"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-200 px-2.5 py-2 text-xs bg-white"
        />
        {(usernameFilter || searchIdFilter || actionFilter !== "All" || entityTypeFilter !== "All" || dateFrom || dateTo) && (
          <button
            type="button"
            onClick={() => {
              setUsernameFilter("");
              setSearchIdFilter("");
              setActionFilter("All");
              setEntityTypeFilter("All");
              setDateFrom("");
              setDateTo("");
              setPage(1);
            }}
            className="px-2.5 py-2 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50"
          >
            Reset
          </button>
        )}
      </div>

      <ErrorBanner message={error} onRetry={fetchLogs} />

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSpinner label="Retrieving audit logs..." />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500">
                    <th className="px-4 py-3">Timestamp (IST)</th>
                    <th className="px-4 py-3">User &amp; Role</th>
                    <th className="px-4 py-3">Action</th>
                    <th className="px-4 py-3">Entity / Model</th>
                    <th className="px-4 py-3">Details &amp; Field Diff</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data?.items?.map((log) => {
                    const prevObj = log.previous_values || {};
                    const nextObj = log.updated_values || {};
                    const diffKeys = Array.from(
                      new Set([...Object.keys(prevObj), ...Object.keys(nextObj)])
                    );
                    const isRawOpen = Boolean(expandedRawIds[log.id]);

                    return (
                      <tr key={log.id} className="hover:bg-slate-50/70 align-top">
                        <td className="px-4 py-3 font-mono text-slate-600 whitespace-nowrap">
                          <div>{formatIST(log.timestamp)}</div>
                          <div className="text-[10px] text-slate-400 mt-0.5">
                            {log.sequence_no != null && log.entry_hash
                              ? `seq #${log.sequence_no} • ${log.entry_hash.slice(0, 10)}…`
                              : "Hash pending"}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div>
                            <span className="font-semibold text-slate-900">
                              {log.username || "system"}
                            </span>
                            {log.user_id && (
                              <span className="text-slate-400 ml-1">(#{log.user_id})</span>
                            )}
                          </div>
                          <span className="inline-block mt-1 px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 text-[10px] font-semibold uppercase">
                            {log.user_role || "system"}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <span className="px-2 py-0.5 rounded-md bg-navy-900/10 text-navy-900 font-mono font-semibold text-[11px]">
                            {log.action}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-slate-700">
                          <div>
                            {log.entity_type} {log.entity_id ? `(${log.entity_id})` : ""}
                          </div>
                          {log.application_id && (
                            <div className="text-[11px] text-slate-400">
                              App #{log.application_id}
                            </div>
                          )}
                          {log.model_version && (
                            <div className="text-[11px] text-slate-400">
                              Model: {log.model_version}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 max-w-lg">
                          <p className="text-slate-800 break-words whitespace-pre-wrap">
                            {log.details}
                          </p>
                          {diffKeys.length > 0 && (
                            <div className="mt-2 space-y-1.5">
                              <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
                                <table className="w-full text-left text-[11px] table-fixed">
                                  <thead>
                                    <tr className="bg-slate-100/80 border-b border-slate-200 text-[10px] font-semibold uppercase text-slate-500">
                                      <th className="px-2 py-1 w-1/4">Field</th>
                                      <th className="px-2 py-1 w-3/8">Old</th>
                                      <th className="px-2 py-1 w-3/8">New</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-slate-200/70">
                                    {diffKeys.map((k) => (
                                      <tr key={k}>
                                        <td className="px-2 py-1 font-mono font-semibold text-slate-700 break-words">
                                          {k}
                                        </td>
                                        <td className="px-2 py-1 font-mono text-rose-700 whitespace-pre-wrap break-all">
                                          {formatDiffValue(prevObj[k])}
                                        </td>
                                        <td className="px-2 py-1 font-mono text-emerald-700 whitespace-pre-wrap break-all">
                                          {formatDiffValue(nextObj[k])}
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                              <button
                                type="button"
                                onClick={() => toggleRawJson(log.id)}
                                className="text-[11px] font-semibold text-navy-900 hover:underline"
                              >
                                {isRawOpen ? "Hide Raw JSON" : "Show Raw JSON"}
                              </button>
                              {isRawOpen && (
                                <pre className="p-2 rounded-lg bg-slate-900 text-slate-100 font-mono text-[10px] whitespace-pre-wrap break-all">
                                  {JSON.stringify(
                                    {
                                      sequence_no: log.sequence_no,
                                      previous_hash: log.previous_hash,
                                      entry_hash: log.entry_hash,
                                      previous_values: log.previous_values,
                                      updated_values: log.updated_values,
                                    },
                                    null,
                                    2
                                  )}
                                </pre>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="px-4 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
              <span>Total audit entries: {data?.total || 0}</span>
              <div className="flex items-center gap-2">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-200 bg-white disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </button>
                <button
                  disabled={!data || page * 20 >= data.total}
                  onClick={() => setPage((p) => p + 1)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-200 bg-white disabled:opacity-40"
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
