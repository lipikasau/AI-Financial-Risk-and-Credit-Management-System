import React, { useCallback, useEffect, useMemo, useState } from "react";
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
import {
  ArrowRightLeft,
  Calculator,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  History,
  Info,
  Play,
  RotateCcw,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  UserCheck,
} from "lucide-react";
import { api } from "../services/api";
import { useAuth } from "../hooks/useAuth";
import { useToast } from "../hooks/useToast";
import { ErrorBanner, LoadingSpinner } from "../components/Feedback";
import { Modal } from "../components/Modal";
import { RiskBadge } from "../components/RiskBadge";
import { formatFeatureDisplayValue, formatINR, formatIST, formatPct } from "../utils/formatters";

const computeDtiRatio = (existingDebt, loanAmount, annualIncome) => {
  const debt = Math.max(0, Number(existingDebt) || 0);
  const loan = Math.max(0, Number(loanAmount) || 0);
  const income = Math.max(1000, Number(annualIncome) || 0);
  return Number((((debt * 0.35 + loan * 0.28) / income)).toFixed(4));
};

const buildSimFormFromApplicant = (appObj, scenarioNumber = 1) => ({
  applicant_name: appObj?.applicant_name
    ? `Scenario ${scenarioNumber} - ${appObj.applicant_name}`
    : `Scenario ${scenarioNumber} - What-If Applicant`,
  age: appObj?.age ?? 35,
  annual_income: appObj?.annual_income ?? 850000,
  employment_status: appObj?.employment_status || "Employed",
  employment_duration: appObj?.employment_duration ?? 5.0,
  loan_amount: appObj?.loan_amount ?? 320000,
  loan_purpose: appObj?.loan_purpose || "Debt Consolidation",
  existing_debt: appObj?.existing_debt ?? 180000,
  credit_history_length: appObj?.credit_history_length ?? 7.5,
  previous_defaults: appObj?.previous_defaults ?? 0,
  existing_loans_count: appObj?.existing_loans_count ?? 2,
  credit_score: appObj?.credit_score ?? 660,
  region: appObj?.region || "Central",
  persist: false,
});

const validateSimForm = (form) => {
  const errs = {};
  const age = Number(form.age);
  const income = Number(form.annual_income);
  const loan = Number(form.loan_amount);
  const debt = Number(form.existing_debt);
  const empDur = Number(form.employment_duration);
  const hist = Number(form.credit_history_length);
  const score = Number(form.credit_score);
  const prevDef = Number(form.previous_defaults);
  const loansCnt = Number(form.existing_loans_count);

  if (!Number.isFinite(age) || age < 18 || age > 100) {
    errs.age = "Age must be between 18 and 100.";
  }
  if (!Number.isFinite(income) || income <= 0) {
    errs.annual_income = "Annual income must be positive.";
  }
  if (!Number.isFinite(loan) || loan <= 0) {
    errs.loan_amount = "Loan amount must be positive.";
  }
  if (!Number.isFinite(debt) || debt < 0) {
    errs.existing_debt = "Existing debt cannot be negative.";
  }
  if (!Number.isFinite(score) || score < 300 || score > 850) {
    errs.credit_score = "Credit score must be between 300 and 850.";
  }
  if (!Number.isFinite(empDur) || empDur < 0) {
    errs.employment_duration = "Employment duration cannot be negative.";
  } else if (Number.isFinite(age) && empDur > age - 16) {
    errs.employment_duration = `Cannot exceed age - 16 (${Math.max(0, age - 16)} yrs).`;
  }
  if (!Number.isFinite(hist) || hist < 0) {
    errs.credit_history_length = "Credit history cannot be negative.";
  } else if (Number.isFinite(age) && hist > age - 18) {
    errs.credit_history_length = `Cannot exceed age - 18 (${Math.max(0, age - 18)} yrs).`;
  }
  if (!Number.isFinite(prevDef) || prevDef < 0) {
    errs.previous_defaults = "Previous defaults cannot be negative.";
  }
  if (!Number.isFinite(loansCnt) || loansCnt < 0) {
    errs.existing_loans_count = "Existing loans count cannot be negative.";
  }
  return errs;
};

const DEFAULT_SIM = buildSimFormFromApplicant(null);

const INITIAL_AUDIT_FILTERS = {
  search: "",
  risk_category: "All",
  model_version: "All",
  date_from: "",
  date_to: "",
  include_simulations: false,
  page: 1,
  page_size: 10,
};

function ShapTooltip({ active, payload, outputScale }) {
  if (!active || !payload?.length) return null;
  const f = payload[0]?.payload;
  if (!f) return null;
  const isLogOdds = outputScale === "log_odds";
  const valStr = isLogOdds
    ? `${f.shap_value >= 0 ? "+" : ""}${Number(f.shap_value).toFixed(4)} log-odds`
    : `${f.shap_value >= 0 ? "+" : ""}${(Number(f.shap_value) * 100).toFixed(2)} pp`;
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg text-xs max-w-xs space-y-1">
      <p className="font-bold text-slate-900">{f.display_name}</p>
      <p className="text-slate-600">
        Value: <strong className="text-slate-900">{formatFeatureDisplayValue(f.feature, f.feature_value)}</strong>
      </p>
      <p className={f.shap_value >= 0 ? "text-rose-700 font-semibold" : "text-emerald-700 font-semibold"}>
        Impact: {valStr} ({f.shap_value >= 0 ? "Increases Risk" : "Reduces Risk"})
      </p>
    </div>
  );
}

export function CreditRiskAssessmentPage() {
  const { addToast } = useToast();

  const [appSearch, setAppSearch] = useState("");
  const [applications, setApplications] = useState([]);
  const [selectedAppId, setSelectedAppId] = useState("");
  const [selectedApplicant, setSelectedApplicant] = useState(null);
  const [applicantHistory, setApplicantHistory] = useState([]);

  const [mode, setMode] = useState("existing"); // existing | simulation
  const [scenarioNum, setScenarioNum] = useState(1);
  const [simForm, setSimForm] = useState(DEFAULT_SIM);
  const [simServerError, setSimServerError] = useState("");
  const [originalPrediction, setOriginalPrediction] = useState(null);
  const [simulatedPrediction, setSimulatedPrediction] = useState(null);
  const [result, setResult] = useState(null);

  // Independent Assessment Review form state
  const { user } = useAuth();
  const [reviewOpen, setReviewOpen] = useState(false);
  const [reviewTargetPred, setReviewTargetPred] = useState(null);
  const [reviewStatus, setReviewStatus] = useState("Reviewed-Agreed");
  const [reviewFinalTier, setReviewFinalTier] = useState("Medium");
  const [reviewReasonCategory, setReviewReasonCategory] = useState("");
  const [reviewComment, setReviewComment] = useState("");
  const [reviewError, setReviewError] = useState("");
  const [reviewSubmitting, setReviewSubmitting] = useState(false);

  // Recent Prediction Audit Feed
  const [auditFilters, setAuditFilters] = useState(INITIAL_AUDIT_FILTERS);
  const [auditData, setAuditData] = useState({
    items: [],
    total: 0,
    total_pages: 1,
    available_model_versions: [],
  });
  const [auditLoading, setAuditLoading] = useState(false);

  // View Details Modal
  const [detailPred, setDetailPred] = useState(null);
  const [detailHistory, setDetailHistory] = useState([]);

  const [loading, setLoading] = useState(true);
  const [scoring, setScoring] = useState(false);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    async function init() {
      setLoading(true);
      setError("");
      try {
        const [appsRes, predsRes] = await Promise.all([
          api.listApplications({ page: 1, page_size: 50 }),
          api.listPredictions(INITIAL_AUDIT_FILTERS),
        ]);
        setApplications(appsRes.items || []);
        setAuditData(predsRes);
        if (predsRes.items?.length > 0) {
          setResult(predsRes.items[0]);
          if (predsRes.items[0].application_id > 0) {
            setSelectedAppId(String(predsRes.items[0].application_id));
          } else if (appsRes.items?.length > 0) {
            setSelectedAppId(String(appsRes.items[0].id));
          }
        } else if (appsRes.items?.length > 0) {
          setSelectedAppId(String(appsRes.items[0].id));
        }
      } catch (err) {
        setError(err.message || "Failed to load risk assessment console.");
      } finally {
        setLoading(false);
      }
    }
    init();
  }, []);

  useEffect(() => {
    const timer = setTimeout(async () => {
      try {
        const res = await api.listApplications({
          search: appSearch || undefined,
          page: 1,
          page_size: 50,
        });
        setApplications(res.items || []);
        if (
          appSearch.trim() &&
          res.items?.length > 0 &&
          !res.items.some((item) => String(item.id) === String(selectedAppId))
        ) {
          setResult(null);
          setSelectedAppId(String(res.items[0].id));
        }
      } catch {
        // Ignore transient search errors
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [appSearch]);

  useEffect(() => {
    if (!selectedAppId) {
      setSelectedApplicant(null);
      setApplicantHistory([]);
      return;
    }
    let cancelled = false;
    async function loadProfile() {
      try {
        const [detail, hist] = await Promise.all([
          api.getApplication(Number(selectedAppId)),
          api.listPredictions({
            application_id: Number(selectedAppId),
            include_simulations: false,
            page: 1,
            page_size: 50,
          }),
        ]);
        if (cancelled) return;
        const histItems = hist.items || [];
        setSelectedApplicant(detail);
        setScenarioNum(1);
        setSimForm(buildSimFormFromApplicant(detail, 1));
        setSimServerError("");
        setSimulatedPrediction(null);
        setApplicantHistory(histItems);
        if (histItems.length > 0) {
          setOriginalPrediction(histItems[0]);
        } else {
          setOriginalPrediction(null);
        }
        setResult((prev) => {
          if (prev && !prev.is_simulation && String(prev.application_id) === String(selectedAppId)) {
            return prev;
          }
          return histItems.length > 0 ? histItems[0] : null;
        });
      } catch {
        // Handled cleanly
      }
    }
    loadProfile();
    return () => {
      cancelled = true;
    };
  }, [selectedAppId]);

  const fetchAuditFeed = useCallback(async () => {
    setAuditLoading(true);
    try {
      const res = await api.listPredictions(auditFilters);
      setAuditData(res);
    } catch (err) {
      addToast(err.message || "Failed to filter prediction audit feed.", "error");
    } finally {
      setAuditLoading(false);
    }
  }, [auditFilters, addToast]);

  useEffect(() => {
    if (!loading) {
      fetchAuditFeed();
    }
  }, [fetchAuditFeed, loading]);

  const loadApplicantIntoSimulator = (appObj) => {
    if (!appObj) return;
    setScenarioNum(1);
    setSimForm(buildSimFormFromApplicant(appObj, 1));
    setSimServerError("");
    setSimulatedPrediction(null);
    setMode("simulation");
  };

  const handleAssessExisting = async () => {
    if (!selectedAppId) return;
    setScoring(true);
    try {
      const pred = await api.runPrediction({
        application_id: Number(selectedAppId),
        is_simulation: false,
      });
      setResult(pred);
      setOriginalPrediction(pred);
      setSimulatedPrediction(null);
      const [hist] = await Promise.all([
        api.listPredictions({
          application_id: Number(selectedAppId),
          include_simulations: false,
          page: 1,
          page_size: 50,
        }),
        fetchAuditFeed(),
      ]);
      setApplicantHistory(hist.items || []);
      addToast(`Assessment ${pred.assessment_id} generated: ${pred.risk_category} Risk`, "success");
    } catch (err) {
      addToast(err.message || "Prediction failed", "error");
    } finally {
      setScoring(false);
    }
  };

  const derivedSimDti = useMemo(
    () => computeDtiRatio(simForm.existing_debt, simForm.loan_amount, simForm.annual_income),
    [simForm.existing_debt, simForm.loan_amount, simForm.annual_income]
  );

  const simErrors = useMemo(() => validateSimForm(simForm), [simForm]);

  const isFieldChanged = useCallback(
    (field) => {
      if (!selectedApplicant) return false;
      if (field === "debt_to_income_ratio") {
        return Math.abs(derivedSimDti - Number(selectedApplicant.debt_to_income_ratio || 0)) > 1e-4;
      }
      const orig = selectedApplicant[field];
      const cur = simForm[field];
      if (field === "applicant_name") {
        const expectedDefault = `Scenario ${scenarioNum} - ${selectedApplicant.applicant_name}`;
        return String(cur ?? "") !== expectedDefault && !/^Scenario \d+ - /.test(String(cur ?? ""));
      }
      if (typeof orig === "number") {
        return Number(orig) !== Number(cur);
      }
      return String(orig ?? "") !== String(cur ?? "");
    },
    [selectedApplicant, simForm, derivedSimDti]
  );

  const handleAssessSimulation = async (e) => {
    e.preventDefault();
    setSimServerError("");
    if (Object.keys(simErrors).length > 0) {
      addToast("Please fix the highlighted simulation validation errors.", "error");
      return;
    }
    setScoring(true);
    try {
      const payload = {
        ...simForm,
        age: Number(simForm.age),
        annual_income: Number(simForm.annual_income),
        employment_duration: Number(simForm.employment_duration),
        loan_amount: Number(simForm.loan_amount),
        existing_debt: Number(simForm.existing_debt),
        credit_history_length: Number(simForm.credit_history_length),
        previous_defaults: Number(simForm.previous_defaults),
        existing_loans_count: Number(simForm.existing_loans_count),
        debt_to_income_ratio: derivedSimDti,
        credit_score: Number(simForm.credit_score),
        is_simulation: true,
      };
      const pred = await api.runPrediction(payload);
      setResult(pred);
      setSimulatedPrediction(pred);
      const nextNum = scenarioNum + 1;
      setScenarioNum(nextNum);
      setSimForm((prev) => ({
        ...prev,
        applicant_name: /^Scenario \d+ - /.test(String(prev.applicant_name || ""))
          ? prev.applicant_name.replace(/^Scenario \d+ - /, `Scenario ${nextNum} - `)
          : prev.applicant_name,
      }));
      if (simForm.persist) {
        await fetchAuditFeed();
      }
      addToast(`SIMULATION evaluated by ML model: ${pred.risk_category} Risk`, "success");
    } catch (err) {
      const msg = err.message || "Simulation failed. Check input ranges.";
      setSimServerError(msg);
      addToast(msg, "error");
    } finally {
      setScoring(false);
    }
  };

  const dropdownApplications = useMemo(() => {
    if (
      selectedApplicant &&
      !applications.some((a) => String(a.id) === String(selectedApplicant.id))
    ) {
      return [selectedApplicant, ...applications];
    }
    return applications;
  }, [applications, selectedApplicant]);

  const handleSelectResult = useCallback((pred) => {
    setResult(pred);
    if (pred && !pred.is_simulation && pred.application_id > 0) {
      setSelectedAppId((cur) =>
        String(cur) === String(pred.application_id) ? cur : String(pred.application_id)
      );
    }
  }, []);

  const handleSubmitAssessmentReview = async (e) => {
    e.preventDefault();
    const targetPred = reviewTargetPred || result;
    if (!targetPred?.id || targetPred.id <= 0) return;
    setReviewError("");
    const trimmedComment = reviewComment.trim();
    const isOverride = reviewStatus === "Reviewed-Overridden";
    if (isOverride) {
      if (!reviewFinalTier) {
        setReviewError("Please select a final risk tier for an override.");
        return;
      }
      if (reviewFinalTier === targetPred.risk_category) {
        setReviewError(
          `Override requires a final risk tier different from the model tier (${targetPred.risk_category}).`
        );
        return;
      }
      if (!reviewReasonCategory) {
        setReviewError("Please select a reason category for an override.");
        return;
      }
      if (trimmedComment.length < 15) {
        setReviewError("Override comment must be at least 15 characters.");
        return;
      }
    } else if (trimmedComment.length < 3) {
      setReviewError("Please enter a brief review comment (at least 3 characters).");
      return;
    }

    setReviewSubmitting(true);
    try {
      const updated = await api.reviewPrediction(targetPred.id, {
        decision: isOverride ? "Override" : "Agree",
        review_status: reviewStatus,
        final_risk_tier: isOverride ? reviewFinalTier : targetPred.risk_category,
        reason_category: isOverride ? reviewReasonCategory : null,
        review_comment: trimmedComment,
      });
      handleSelectResult(updated);
      if (originalPrediction?.id === updated.id) {
        setOriginalPrediction(updated);
      }
      if (detailPred?.id === updated.id) {
        setDetailPred(updated);
      }
      setApplicantHistory((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      await fetchAuditFeed();
      setReviewOpen(false);
      setReviewTargetPred(null);
      setReviewComment("");
      setReviewError("");
      addToast(`Assessment ${updated.assessment_id} marked as ${updated.assessment_review_status}.`, "success");
    } catch (err) {
      const msg = err.message || "Failed to record assessment review.";
      setReviewError(msg);
      addToast(msg, "error");
    } finally {
      setReviewSubmitting(false);
    }
  };

  const handleExportPdf = async (targetPred) => {
    const target = targetPred || result;
    if (!target) return;
    setExportingPdf(true);
    try {
      if (target.id && target.id > 0) {
        await api.exportPredictionPdf(
          target.id,
          `creditguard_assessment_${target.applicant_id}_${target.assessment_id}.pdf`
        );
      } else {
        await api.exportSimulationPdf(
          {
            assessment_id: target.assessment_id,
            applicant_id: target.applicant_id || "SIM-LIVE",
            applicant_name: target.applicant_name,
            human_review_status: "N/A - Simulation",
            application_status: "N/A - Simulation",
            model_version: target.model_version,
            predicted_default_probability: target.predicted_default_probability,
            risk_category: target.risk_category,
            base_value: target.base_value,
            baseline_probability: target.baseline_probability,
            final_log_odds: target.final_log_odds,
            shap_output_scale: target.shap_output_scale,
            is_simulation: Boolean(target.is_simulation),
            threshold_config: target.threshold_config,
            top_contributing_features: target.top_contributing_features,
            applicant_profile: target.applicant_profile,
            predicted_at: target.predicted_at,
          },
          `creditguard_simulation_${target.assessment_id || "SIM"}.pdf`
        );
      }
      addToast("Individual Assessment PDF downloaded.", "success");
    } catch (err) {
      addToast(err.message || "PDF export failed.", "error");
    } finally {
      setExportingPdf(false);
    }
  };

  const openDetailsModal = async (predRow) => {
    handleSelectResult(predRow);
    setDetailPred(predRow);
    setDetailHistory([]);
    if (predRow.application_id > 0) {
      try {
        const hist = await api.listPredictions({
          application_id: predRow.application_id,
          page: 1,
          page_size: 20,
        });
        setDetailHistory(hist.items || []);
      } catch {
        // Handled cleanly
      }
    }
  };

  // Sort individual SHAP features by |shap_value| descending, keeping "All other features (n)" last
  const sortedShapFeatures = useMemo(() => {
    if (!result?.top_contributing_features) return [];
    const main = result.top_contributing_features.filter(
      (f) => f.feature !== "__other_features__"
    );
    const other = result.top_contributing_features.filter(
      (f) => f.feature === "__other_features__"
    );
    main.sort((a, b) => Math.abs(b.shap_value) - Math.abs(a.shap_value));
    return [...main, ...other];
  }, [result]);

  // Concise narrative with explicit "no risk-increasing factors" / "no risk-reducing factors" messages
  const shapNarrative = useMemo(() => {
    if (!sortedShapFeatures.length) return "";
    const indiv = sortedShapFeatures.filter((f) => f.feature !== "__other_features__");
    const topPos = indiv.find((f) => f.shap_value > 0);
    const topNeg = indiv.find((f) => f.shap_value < 0);
    const posText = topPos
      ? `Primary risk-increasing driver: ${topPos.display_name} (${formatFeatureDisplayValue(topPos.feature, topPos.feature_value)}).`
      : "No risk-increasing factors identified in this assessment.";
    const negText = topNeg
      ? `Primary risk-reducing driver: ${topNeg.display_name} (${formatFeatureDisplayValue(topNeg.feature, topNeg.feature_value)}).`
      : "No risk-reducing factors identified in this assessment.";
    return `${posText} ${negText}`;
  }, [sortedShapFeatures]);

  const changedFields = useMemo(() => {
    if (!selectedApplicant || !simulatedPrediction) return [];
    const checks = [
      ["Credit Score", selectedApplicant.credit_score, Number(simForm.credit_score)],
      ["Loan Amount", formatINR(selectedApplicant.loan_amount), formatINR(simForm.loan_amount)],
      ["Annual Income", formatINR(selectedApplicant.annual_income), formatINR(simForm.annual_income)],
      ["Existing Debt", formatINR(selectedApplicant.existing_debt), formatINR(simForm.existing_debt)],
      ["Age", `${selectedApplicant.age} yrs`, `${simForm.age} yrs`],
      [
        "Employment",
        `${selectedApplicant.employment_status} (${Number(selectedApplicant.employment_duration).toFixed(1)}y)`,
        `${simForm.employment_status} (${Number(simForm.employment_duration).toFixed(1)}y)`,
      ],
      ["Previous Defaults", selectedApplicant.previous_defaults, Number(simForm.previous_defaults)],
      [
        "Credit History",
        `${Number(selectedApplicant.credit_history_length).toFixed(1)} yrs`,
        `${Number(simForm.credit_history_length).toFixed(1)} yrs`,
      ],
      [
        "DTI Ratio",
        formatPct(selectedApplicant.debt_to_income_ratio * 100, 2),
        formatPct(derivedSimDti * 100, 2),
      ],
      ["Loan Purpose", selectedApplicant.loan_purpose, simForm.loan_purpose],
      ["Region", selectedApplicant.region, simForm.region],
    ];
    return checks.filter(([, orig, sim]) => String(orig) !== String(sim));
  }, [selectedApplicant, simulatedPrediction, simForm, derivedSimDti]);

  if (loading) return <LoadingSpinner label="Loading credit risk engine..." />;

  const activeThresholds = result?.threshold_config || { low_max: 0.3, medium_max: 0.65 };
  const isLogOdds = result?.shap_output_scale === "log_odds";
  const sigmoidProb = (x) => 1 / (1 + Math.exp(-Number(x)));
  const displayedShapSum = sortedShapFeatures.reduce((acc, f) => acc + Number(f.shap_value || 0), 0);
  const baselineDisplay =
    result?.base_value !== null && result?.base_value !== undefined
      ? isLogOdds
        ? `${Number(result.base_value).toFixed(4)} log-odds`
        : formatPct(result.base_value * 100, 2)
      : "N/A";
  const baselineProbEquiv =
    result?.base_value !== null && result?.base_value !== undefined
      ? formatPct(
          (result.baseline_probability ?? (isLogOdds ? sigmoidProb(result.base_value) : result.base_value)) * 100,
          2
        )
      : null;
  const netAdjustmentDisplay = result
    ? isLogOdds
      ? `${displayedShapSum >= 0 ? "+" : ""}${displayedShapSum.toFixed(4)} log-odds`
      : `${displayedShapSum * 100 >= 0 ? "+" : ""}${(displayedShapSum * 100).toFixed(2)} pp`
    : null;
  const finalLogOddsVal =
    result && isLogOdds && result.base_value !== null && result.base_value !== undefined
      ? result.base_value + displayedShapSum
      : null;
  const finalDisplay = result
    ? isLogOdds && finalLogOddsVal !== null
      ? `${finalLogOddsVal.toFixed(4)} log-odds`
      : formatPct(result.predicted_default_probability * 100, 2)
    : "N/A";
  const finalProbEquiv = result
    ? formatPct(
        (isLogOdds && finalLogOddsVal !== null
          ? sigmoidProb(finalLogOddsVal)
          : result.predicted_default_probability) * 100,
        2
      )
    : null;

  const priorAssessmentsCount = Math.max(0, applicantHistory.length - 1);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Credit Risk Assessment</h2>
        <p className="text-sm text-slate-500">
          On-demand ML default probability estimation, What-If scenario testing, SHAP explainability, and independent assessment review tracking.
        </p>
      </div>

      <div className="rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 flex items-start gap-3 text-xs text-amber-900">
        <ShieldAlert className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
        <div>
          <strong>Decision-Support Only:</strong> Risk tiers use configurable thresholds (Low &lt;{" "}
          {(activeThresholds.low_max * 100).toFixed(0)}%, Medium{" "}
          {(activeThresholds.low_max * 100).toFixed(0)}%–
          {(activeThresholds.medium_max * 100).toFixed(0)}%, High ≥{" "}
          {(activeThresholds.medium_max * 100).toFixed(0)}%) and are{" "}
          <strong>not</strong> banking standards. Predictions never automatically approve or reject
          loans — mandatory human credit officer review is required.
        </div>
      </div>

      <ErrorBanner message={error} />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Control Panel */}
        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <div className="flex gap-2 p-1 bg-slate-100 rounded-xl">
            <button
              onClick={() => setMode("existing")}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition ${
                mode === "existing" ? "bg-navy-900 text-white" : "text-slate-600"
              }`}
            >
              Score Stored Application
            </button>
            <button
              onClick={() => setMode("simulation")}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition ${
                mode === "simulation" ? "bg-navy-900 text-white" : "text-slate-600"
              }`}
            >
              What-If Simulator
            </button>
          </div>

          {mode === "existing" ? (
            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Search & Select Stored Synthetic Applicant
                </label>
                <div className="relative mb-2">
                  <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={appSearch}
                    onChange={(e) => setAppSearch(e.target.value)}
                    placeholder="Filter dropdown by ID or Name..."
                    className="w-full rounded-lg border border-slate-200 pl-8 pr-3 py-1.5 text-xs"
                  />
                </div>
                <select
                  value={selectedAppId}
                  onChange={(e) => {
                    setResult(null);
                    setSelectedAppId(e.target.value);
                  }}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-sm bg-white"
                >
                  {dropdownApplications.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.applicant_id} — {a.applicant_name} ({formatINR(a.loan_amount)}, Score{" "}
                      {a.credit_score})
                    </option>
                  ))}
                </select>
              </div>

              {selectedApplicant && (
                <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2">
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Applicant Profile (Database Record)
                      </p>
                      <p className="text-sm font-bold text-slate-900">
                        {selectedApplicant.applicant_name}{" "}
                        <span className="font-mono text-xs text-slate-500">
                          ({selectedApplicant.applicant_id})
                        </span>
                      </p>
                    </div>
                    <div className="text-right">
                      <span className="block text-[10px] text-slate-400 mb-0.5">
                        Application Status
                      </span>
                      <RiskBadge label={selectedApplicant.application_status} />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                    <div>
                      <span className="text-slate-500">Applicant ID:</span>{" "}
                      <strong className="font-mono text-slate-900">
                        {selectedApplicant.applicant_id}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Credit Score:</span>{" "}
                      <strong className="text-slate-900">{selectedApplicant.credit_score}</strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Loan Amount:</span>{" "}
                      <strong className="text-slate-900">
                        {formatINR(selectedApplicant.loan_amount)}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Annual Income:</span>{" "}
                      <strong className="text-slate-900">
                        {formatINR(selectedApplicant.annual_income)}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Existing Debt:</span>{" "}
                      <strong className="text-slate-900">
                        {formatINR(selectedApplicant.existing_debt)}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Loan Purpose:</span>{" "}
                      <strong className="text-slate-900">
                        {selectedApplicant.loan_purpose}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Region:</span>{" "}
                      <strong className="text-slate-900">{selectedApplicant.region}</strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Employment Status:</span>{" "}
                      <strong className="text-slate-900">
                        {selectedApplicant.employment_status}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Employment Duration:</span>{" "}
                      <strong className="text-slate-900">
                        {Number(selectedApplicant.employment_duration || 0).toFixed(1)} yrs
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Applicant Age:</span>{" "}
                      <strong className="text-slate-900">{selectedApplicant.age} yrs</strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Previous Defaults:</span>{" "}
                      <strong className="text-slate-900">
                        {selectedApplicant.previous_defaults}
                      </strong>
                    </div>
                    <div>
                      <span className="text-slate-500">Credit History:</span>{" "}
                      <strong className="text-slate-900">
                        {Number(selectedApplicant.credit_history_length || 0).toFixed(1)} yrs
                      </strong>
                    </div>
                    <div className="col-span-2">
                      <span className="text-slate-500">DTI Ratio:</span>{" "}
                      <strong className="text-slate-900">
                        {formatPct(selectedApplicant.debt_to_income_ratio * 100, 2)}
                      </strong>
                      <span className="block text-[10px] text-slate-400 mt-0.5">
                        DTI = (Existing Debt × 35% + Requested Loan × 28%) / Annual Income
                      </span>
                    </div>
                  </div>

                  <div className="pt-2 border-t border-slate-200 flex items-center justify-between gap-2">
                    <span className="text-[11px] text-slate-500">
                      {applicantHistory.length} assessment(s) total ({priorAssessmentsCount} prior)
                    </span>
                    <button
                      type="button"
                      onClick={() => loadApplicantIntoSimulator(selectedApplicant)}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold text-navy-900 hover:text-sky-700"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      Test in What-If Simulator
                    </button>
                  </div>
                </div>
              )}

              <button
                onClick={handleAssessExisting}
                disabled={scoring || !selectedAppId}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-xl bg-navy-900 hover:bg-navy-800 text-white text-sm font-semibold disabled:opacity-60"
              >
                <Play className="h-4 w-4" />
                {scoring ? "Running ML & SHAP..." : "Run Credit Risk Assessment"}
              </button>

              {selectedApplicant && (
                <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                      <History className="h-3.5 w-3.5 text-navy-900" />
                      Applicant Prediction History ({applicantHistory.length})
                    </h4>
                    <span className="text-[10px] text-slate-400">Click row to view</span>
                  </div>
                  {applicantHistory.length === 0 ? (
                    <p className="text-xs text-slate-500 py-2">
                      No stored predictions recorded for this applicant yet.
                    </p>
                  ) : (
                    <div className="max-h-60 overflow-y-auto divide-y divide-slate-200 border border-slate-200 rounded-lg bg-white">
                      {applicantHistory.map((item) => {
                        const isActiveRow = result?.id === item.id;
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => handleSelectResult(item)}
                            className={`w-full text-left px-3 py-2 text-xs transition hover:bg-slate-50 flex items-center justify-between gap-2 ${
                              isActiveRow ? "bg-sky-50/70" : ""
                            }`}
                          >
                            <div className="min-w-0 space-y-0.5">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <span className="font-mono font-semibold text-navy-900">
                                  {item.assessment_id}
                                </span>
                                <RiskBadge label={item.risk_category} />
                                <RiskBadge label={item.assessment_review_status || "Pending Human Review"} />
                              </div>
                              <p className="text-[10px] text-slate-500 truncate">
                                {item.model_version} • {item.run_by_username || "system"} •{" "}
                                {formatIST(item.predicted_at)}
                              </p>
                            </div>
                            <span className="font-mono font-bold text-navy-900 shrink-0">
                              {formatPct(item.predicted_default_probability * 100, 2)}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <form onSubmit={handleAssessSimulation} className="space-y-3">
              {selectedApplicant && (
                <div className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-xs">
                  <span className="text-slate-600 truncate">
                    Baseline: <strong>{selectedApplicant.applicant_id}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => loadApplicantIntoSimulator(selectedApplicant)}
                    className="inline-flex items-center gap-1 font-semibold text-navy-900 hover:text-sky-700 shrink-0"
                  >
                    <RotateCcw className="h-3 w-3" /> Load Original
                  </button>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div className="col-span-2">
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Scenario Name
                    {isFieldChanged("applicant_name") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="text"
                    required
                    value={simForm.applicant_name}
                    onChange={(e) => setSimForm({ ...simForm, applicant_name: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Credit Score (300-850)
                    {isFieldChanged("credit_score") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    value={simForm.credit_score}
                    onChange={(e) => setSimForm({ ...simForm, credit_score: e.target.value })}
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.credit_score ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.credit_score && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">{simErrors.credit_score}</span>
                  )}
                </div>
                <div>
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <label className="text-[11px] font-semibold text-slate-600">
                      Loan Amount (INR ₹)
                      {isFieldChanged("loan_amount") && (
                        <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                          changed
                        </span>
                      )}
                    </label>
                    <span className="text-[10px] font-mono font-semibold text-navy-900">
                      {formatINR(simForm.loan_amount)}
                    </span>
                  </div>
                  <input
                    type="number"
                    required
                    value={simForm.loan_amount}
                    onChange={(e) => setSimForm({ ...simForm, loan_amount: e.target.value })}
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.loan_amount ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.loan_amount && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">{simErrors.loan_amount}</span>
                  )}
                </div>
                <div>
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <label className="text-[11px] font-semibold text-slate-600">
                      Annual Income (INR ₹)
                      {isFieldChanged("annual_income") && (
                        <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                          changed
                        </span>
                      )}
                    </label>
                    <span className="text-[10px] font-mono font-semibold text-navy-900">
                      {formatINR(simForm.annual_income)}
                    </span>
                  </div>
                  <input
                    type="number"
                    required
                    value={simForm.annual_income}
                    onChange={(e) => setSimForm({ ...simForm, annual_income: e.target.value })}
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.annual_income ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.annual_income && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">{simErrors.annual_income}</span>
                  )}
                </div>
                <div>
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <label className="text-[11px] font-semibold text-slate-600">
                      Existing Debt (INR ₹)
                      {isFieldChanged("existing_debt") && (
                        <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                          changed
                        </span>
                      )}
                    </label>
                    <span className="text-[10px] font-mono font-semibold text-navy-900">
                      {formatINR(simForm.existing_debt)}
                    </span>
                  </div>
                  <input
                    type="number"
                    required
                    value={simForm.existing_debt}
                    onChange={(e) => setSimForm({ ...simForm, existing_debt: e.target.value })}
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.existing_debt ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.existing_debt && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">{simErrors.existing_debt}</span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Applicant Age (18-100)
                    {isFieldChanged("age") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    value={simForm.age}
                    onChange={(e) => setSimForm({ ...simForm, age: e.target.value })}
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.age ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.age && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">{simErrors.age}</span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Employment Duration (yrs)
                    {isFieldChanged("employment_duration") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    step="0.5"
                    value={simForm.employment_duration}
                    onChange={(e) =>
                      setSimForm({ ...simForm, employment_duration: e.target.value })
                    }
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.employment_duration ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.employment_duration && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">
                      {simErrors.employment_duration}
                    </span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Employment Status
                    {isFieldChanged("employment_status") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <select
                    value={simForm.employment_status}
                    onChange={(e) => setSimForm({ ...simForm, employment_status: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
                  >
                    <option value="Employed">Employed</option>
                    <option value="Self-Employed">Self-Employed</option>
                    <option value="Contract">Contract</option>
                    <option value="Retired">Retired</option>
                    <option value="Unemployed">Unemployed</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Previous Defaults
                    {isFieldChanged("previous_defaults") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    value={simForm.previous_defaults}
                    onChange={(e) =>
                      setSimForm({ ...simForm, previous_defaults: e.target.value })
                    }
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.previous_defaults ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.previous_defaults && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">
                      {simErrors.previous_defaults}
                    </span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Credit History (yrs)
                    {isFieldChanged("credit_history_length") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    step="0.5"
                    value={simForm.credit_history_length}
                    onChange={(e) =>
                      setSimForm({ ...simForm, credit_history_length: e.target.value })
                    }
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.credit_history_length ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.credit_history_length && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">
                      {simErrors.credit_history_length}
                    </span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    DTI Ratio (%) — Derived
                    {isFieldChanged("debt_to_income_ratio") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="text"
                    readOnly
                    value={formatPct(derivedSimDti * 100, 2)}
                    className="w-full rounded-lg border border-slate-200 bg-slate-100 text-slate-700 font-mono px-2.5 py-1.5 text-xs cursor-not-allowed"
                  />
                  <span className="block text-[10px] text-slate-400 mt-0.5">
                    Derived: (Debt × 35% + Loan × 28%) / Income
                  </span>
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Existing Loans Count
                    {isFieldChanged("existing_loans_count") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <input
                    type="number"
                    required
                    value={simForm.existing_loans_count}
                    onChange={(e) =>
                      setSimForm({ ...simForm, existing_loans_count: e.target.value })
                    }
                    className={`w-full rounded-lg border px-2.5 py-1.5 text-xs ${
                      simErrors.existing_loans_count ? "border-rose-400 bg-rose-50/40" : "border-slate-300"
                    }`}
                  />
                  {simErrors.existing_loans_count && (
                    <span className="block text-[10px] text-rose-600 mt-0.5">
                      {simErrors.existing_loans_count}
                    </span>
                  )}
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Loan Purpose
                    {isFieldChanged("loan_purpose") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <select
                    value={simForm.loan_purpose}
                    onChange={(e) => setSimForm({ ...simForm, loan_purpose: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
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
                  <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                    Region
                    {isFieldChanged("region") && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[9px] font-bold uppercase">
                        changed
                      </span>
                    )}
                  </label>
                  <select
                    value={simForm.region}
                    onChange={(e) => setSimForm({ ...simForm, region: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs bg-white"
                  >
                    <option value="North">North</option>
                    <option value="South">South</option>
                    <option value="East">East</option>
                    <option value="West">West</option>
                    <option value="Central">Central</option>
                  </select>
                </div>
              </div>

              {simServerError && (
                <p className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
                  {simServerError}
                </p>
              )}

              <label className="flex items-center gap-2 text-xs text-slate-600 pt-1">
                <input
                  type="checkbox"
                  checked={simForm.persist}
                  onChange={(e) => setSimForm({ ...simForm, persist: e.target.checked })}
                />
                Store full simulation result in audit feed (lightweight audit entry is always logged; excluded from portfolio analytics)
              </label>

              <button
                type="submit"
                disabled={scoring || Object.keys(simErrors).length > 0}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 rounded-xl bg-navy-900 hover:bg-navy-800 text-white text-sm font-semibold disabled:opacity-60"
              >
                <Calculator className="h-4 w-4" />
                {scoring ? "Recalculating via ML Model..." : "Evaluate What-If Scenario"}
              </button>
            </form>
          )}
        </div>

        {/* Right Result & SHAP Explainability Panel */}
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-5">
          {result ? (
            <>
              {/* Assessment Header (Separated Application Status vs Assessment Review Status) */}
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold uppercase text-navy-900 bg-slate-100 px-2 py-0.5 rounded font-mono">
                      {result.assessment_id || "ASM-LIVE"}
                    </span>
                    {!result.is_simulation && (
                      <span className="text-xs font-semibold uppercase text-slate-500">
                        {result.applicant_id}
                      </span>
                    )}
                    {result.is_seeded && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-600 border border-slate-200">
                        Synthetic Seed
                      </span>
                    )}
                    {result.rescore_label && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                        {result.rescore_label}
                      </span>
                    )}
                    {result.is_simulation && (
                      <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-sky-100 text-sky-900 border border-sky-300">
                        SIMULATION - not a stored assessment
                      </span>
                    )}
                    {result.is_simulation ? (
                      <RiskBadge label="N/A - Simulation" />
                    ) : (
                      <RiskBadge label={result.assessment_review_status || "Pending Human Review"} />
                    )}
                  </div>
                  <h3 className="text-xl font-bold text-slate-900">
                    {result.is_simulation
                      ? `Simulation of ${selectedApplicant?.applicant_name || String(result.applicant_name || "").replace(/^Scenario \d+ - /, "")}`
                      : result.applicant_name}
                  </h3>
                  <p className="text-xs text-slate-500">
                    Model: <strong>{result.model_version}</strong> • Run by:{" "}
                    <strong>{result.run_by_username || "system"}</strong> •{" "}
                    {formatIST(result.predicted_at)}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Application Status:{" "}
                    <strong>
                      {result.is_simulation
                        ? "N/A - Simulation"
                        : result.application_status || "Pending Review"}
                    </strong>{" "}
                    • Thresholds (Configurable): Low &lt; {(activeThresholds.low_max * 100).toFixed(0)}% • Medium{" "}
                    {(activeThresholds.low_max * 100).toFixed(0)}%–
                    {(activeThresholds.medium_max * 100).toFixed(0)}% • High ≥{" "}
                    {(activeThresholds.medium_max * 100).toFixed(0)}%
                  </p>
                  {!result.is_simulation &&
                    result.assessment_review_status &&
                    result.assessment_review_status !== "Pending Human Review" && (
                      <div className="text-[11px] text-slate-700 bg-slate-50 border border-slate-200 rounded px-2.5 py-1.5 space-y-0.5">
                        <div className="font-semibold text-navy-900">
                          Model: {result.risk_category} -&gt; Reviewer:{" "}
                          {result.final_risk_tier || result.risk_category}
                          {result.override_reason_category && (
                            <span className="font-normal text-amber-800 ml-1.5">
                              ({result.override_reason_category})
                            </span>
                          )}
                        </div>
                        <div>
                          <strong>
                            Reviewed by {result.reviewed_by_username || "reviewer"}
                            {result.reviewer_id ? ` (#${result.reviewer_id})` : ""}:
                          </strong>{" "}
                          {result.review_comment}
                          {result.reviewed_at && (
                            <span className="text-slate-500 ml-1.5">
                              • {formatIST(result.reviewed_at)}
                            </span>
                          )}
                        </div>
                      </div>
                    )}
                </div>

                <div className="text-right space-y-2">
                  <div>
                    <p className="text-xs text-slate-500">Predicted Default Probability</p>
                    <div className="flex items-center justify-end gap-3 mt-1">
                      <span className="text-3xl font-bold text-navy-900">
                        {(result.predicted_default_probability * 100).toFixed(2)}%
                      </span>
                      <RiskBadge label={result.risk_category} />
                    </div>
                  </div>
                  <div className="flex flex-wrap justify-end gap-2">
                    {result.id > 0 && !result.is_simulation && (
                      <button
                        onClick={() => {
                          const isOverride = result.assessment_review_status === "Reviewed-Overridden";
                          setReviewTargetPred(result);
                          setReviewStatus(isOverride ? "Reviewed-Overridden" : "Reviewed-Agreed");
                          setReviewFinalTier(
                            isOverride && result.final_risk_tier && result.final_risk_tier !== result.risk_category
                              ? result.final_risk_tier
                              : result.risk_category || "Medium"
                          );
                          setReviewReasonCategory(result.override_reason_category || "");
                          setReviewComment(result.review_comment || "");
                          setReviewError("");
                          setReviewOpen(true);
                        }}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-navy-900 bg-navy-900 hover:bg-navy-800 text-xs font-semibold text-white transition"
                      >
                        <UserCheck className="h-3.5 w-3.5" />
                        {result.assessment_review_status &&
                        result.assessment_review_status !== "Pending Human Review"
                          ? "Update Review"
                          : "Record Review"}
                      </button>
                    )}
                    <button
                      onClick={() => handleExportPdf(result)}
                      disabled={exportingPdf}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-navy-900 transition"
                    >
                      <Download className="h-3.5 w-3.5" />
                      {exportingPdf
                        ? "Exporting PDF..."
                        : result.is_simulation
                        ? "Export Simulation PDF"
                        : "Export Assessment PDF"}
                    </button>
                  </div>
                </div>
              </div>

              {/* Original vs Simulated Comparison Panel */}
              {originalPrediction && simulatedPrediction && (
                <div className="rounded-xl border border-sky-200 bg-sky-50/70 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-sky-950 flex items-center gap-1.5">
                      <ArrowRightLeft className="h-3.5 w-3.5 text-sky-700" />
                      Original vs. Simulated Comparison (SIMULATION - not a stored assessment)
                    </h4>
                    {(() => {
                      const deltaPp =
                        (simulatedPrediction.predicted_default_probability -
                          originalPrediction.predicted_default_probability) *
                        100;
                      const roundedDelta = Number(deltaPp.toFixed(2));
                      const deltaChipClass =
                        roundedDelta === 0
                          ? "bg-slate-100 text-slate-700 border border-slate-300"
                          : roundedDelta > 0
                          ? "bg-rose-100 text-rose-800"
                          : "bg-emerald-100 text-emerald-800";
                      const tierChanged =
                        originalPrediction.risk_category !== simulatedPrediction.risk_category;
                      return (
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-white border border-sky-200 text-sky-900">
                            {tierChanged
                              ? `Tier: ${originalPrediction.risk_category} → ${simulatedPrediction.risk_category}`
                              : `Tier: Unchanged (${simulatedPrediction.risk_category})`}
                          </span>
                          <span
                            className={`text-xs font-mono font-bold px-2 py-0.5 rounded ${deltaChipClass}`}
                          >
                            Delta: {roundedDelta > 0 ? "+" : ""}
                            {roundedDelta.toFixed(2)} pp
                          </span>
                        </div>
                      );
                    })()}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    <div className="p-3 rounded-lg bg-white border border-slate-200">
                      <p className="text-slate-500">
                        Original ({originalPrediction.applicant_id})
                      </p>
                      <div className="flex items-center justify-between mt-1">
                        <span className="text-lg font-bold text-slate-900">
                          {(originalPrediction.predicted_default_probability * 100).toFixed(2)}%
                        </span>
                        <RiskBadge label={originalPrediction.risk_category} />
                      </div>
                    </div>
                    <div className="p-3 rounded-lg bg-white border border-sky-300">
                      <p className="text-sky-700 font-medium">Simulated What-If Scenario</p>
                      <div className="flex items-center justify-between mt-1">
                        <span className="text-lg font-bold text-navy-900">
                          {(simulatedPrediction.predicted_default_probability * 100).toFixed(2)}%
                        </span>
                        <RiskBadge label={simulatedPrediction.risk_category} />
                      </div>
                    </div>
                  </div>

                  {changedFields.length > 0 && (
                    <div className="text-[11px] text-slate-700 flex flex-wrap gap-2">
                      <span className="font-semibold">Modified inputs:</span>
                      {changedFields.map(([label, orig, sim]) => (
                        <span
                          key={label}
                          className="px-2 py-0.5 rounded bg-white border border-slate-200"
                        >
                          {label}: {orig} → <strong>{sim}</strong>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* SHAP EXPLAINABILITY */}
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    {result.is_simulation
                      ? "Simulated SHAP Contributions — SIMULATION - not a stored assessment"
                      : "SHAP Feature Contributions (Exact Additive Decomposition)"}
                  </h4>
                  <span className="text-[11px] font-medium text-slate-500">
                    Scale: {isLogOdds ? "Log-Odds (logit)" : "Probability (% / pp)"}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-3 text-center">
                  <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                    <p className="text-[11px] text-slate-500">Baseline Prediction</p>
                    <p className="text-sm font-bold font-mono text-slate-900">{baselineDisplay}</p>
                    {baselineProbEquiv && isLogOdds && (
                      <p className="text-[10px] text-slate-500 font-mono">
                        p = sigmoid(base) = {baselineProbEquiv}
                      </p>
                    )}
                  </div>
                  <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                    <p className="text-[11px] text-slate-500">Net SHAP Adjustment</p>
                    <p className="text-sm font-bold font-mono text-slate-900">
                      {netAdjustmentDisplay ?? "N/A"}
                    </p>
                    <p className="text-[10px] text-slate-400">
                      {isLogOdds ? "sum of all log-odds" : "sum of all pp"}
                    </p>
                  </div>
                  <div className="p-2.5 rounded-lg bg-navy-900 text-white">
                    <p className="text-[11px] text-slate-300">Final Prediction</p>
                    <p className="text-sm font-bold font-mono">{finalDisplay}</p>
                    {finalProbEquiv && isLogOdds && (
                      <p className="text-[10px] text-slate-300 font-mono">
                        p = sigmoid(final) = {finalProbEquiv}
                      </p>
                    )}
                  </div>
                </div>

                {shapNarrative && (
                  <p className="text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
                    <strong>Key Drivers:</strong> {shapNarrative}
                  </p>
                )}

                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      layout="vertical"
                      data={sortedShapFeatures}
                      margin={{ top: 5, right: 24, left: 30, bottom: 28 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        type="number"
                        tick={{ fontSize: 11 }}
                        tickFormatter={(v) =>
                          isLogOdds ? Number(v).toFixed(2) : `${(v * 100).toFixed(1)}%`
                        }
                        label={{
                          value: isLogOdds ? "SHAP Impact (log-odds)" : "SHAP Impact (pp)",
                          position: "bottom",
                          offset: 8,
                          fontSize: 11,
                          fill: "#64748b",
                        }}
                      />
                      <YAxis
                        type="category"
                        dataKey="display_name"
                        width={160}
                        tick={{ fontSize: 11 }}
                      />
                      <ReferenceLine x={0} stroke="#475569" />
                      <Tooltip content={<ShapTooltip outputScale={result.shap_output_scale} />} />
                      <Bar dataKey="shap_value" name="SHAP Contribution" radius={[4, 4, 4, 4]}>
                        {sortedShapFeatures.map((entry) => (
                          <Cell
                            key={entry.feature}
                            fill={entry.shap_value >= 0 ? "#ef4444" : "#10b981"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="space-y-1.5">
                  {sortedShapFeatures.map((f) => (
                    <div
                      key={f.feature}
                      className={`flex items-center justify-between gap-3 px-3 py-2 rounded-lg border text-xs ${
                        f.feature === "__other_features__"
                          ? "bg-slate-100/80 border-slate-300 font-medium"
                          : "bg-slate-50 border-slate-200"
                      }`}
                    >
                      <span className="text-slate-700">{f.explanation}</span>
                      <span
                        className={`font-mono font-bold shrink-0 ${
                          f.shap_value >= 0 ? "text-rose-600" : "text-emerald-600"
                        }`}
                      >
                        {isLogOdds
                          ? `${f.shap_value >= 0 ? "+" : ""}${Number(f.shap_value).toFixed(4)} log-odds`
                          : `${f.shap_value >= 0 ? "+" : ""}${(Number(f.shap_value) * 100).toFixed(2)} pp`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <p className="text-[11px] text-slate-500 flex items-center gap-1.5 pt-1 border-t border-slate-100">
                <Info className="h-3.5 w-3.5 shrink-0" />
                {result.causation_disclaimer}
              </p>
            </>
          ) : (
            <p className="text-sm text-slate-500 py-12 text-center">
              Select an application or run a simulation to view risk predictions.
            </p>
          )}
        </div>
      </div>

      {/* RECENT PREDICTION AUDIT FEED */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 bg-slate-50 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-900">Recent Prediction Audit Feed</h3>
              <p className="text-xs text-slate-500">
                Persisted model predictions from database ({auditData.total.toLocaleString()} records • timestamps shown in IST)
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 self-start">
              <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(auditFilters.include_simulations)}
                  onChange={(e) =>
                    setAuditFilters({
                      ...auditFilters,
                      include_simulations: e.target.checked,
                      page: 1,
                    })
                  }
                />
                Include simulations
              </label>
              <button
                onClick={() => setAuditFilters(INITIAL_AUDIT_FILTERS)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-100"
              >
                <RotateCcw className="h-3 w-3" /> Reset Filters
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
            <div className="relative lg:col-span-2">
              <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={auditFilters.search}
                onChange={(e) =>
                  setAuditFilters({ ...auditFilters, search: e.target.value, page: 1 })
                }
                placeholder="Search Applicant ID or Name..."
                className="w-full rounded-lg border border-slate-200 bg-white pl-8 pr-3 py-1.5 text-xs"
              />
            </div>
            <select
              value={auditFilters.risk_category}
              onChange={(e) =>
                setAuditFilters({ ...auditFilters, risk_category: e.target.value, page: 1 })
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="All">All Risk Tiers</option>
              <option value="Low">Low Risk</option>
              <option value="Medium">Medium Risk</option>
              <option value="High">High Risk</option>
            </select>
            <select
              value={auditFilters.model_version}
              onChange={(e) =>
                setAuditFilters({ ...auditFilters, model_version: e.target.value, page: 1 })
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="All">All Model Versions</option>
              {(auditData.available_model_versions || []).map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>
            <input
              type="date"
              value={auditFilters.date_from}
              onChange={(e) =>
                setAuditFilters({ ...auditFilters, date_from: e.target.value, page: 1 })
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
              title="Date From"
            />
            <input
              type="date"
              value={auditFilters.date_to}
              onChange={(e) =>
                setAuditFilters({ ...auditFilters, date_to: e.target.value, page: 1 })
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs bg-white"
              title="Date To"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                <th className="px-4 py-2.5">Assessment ID</th>
                <th className="px-4 py-2.5">Applicant</th>
                <th className="px-4 py-2.5">Default Prob</th>
                <th className="px-4 py-2.5">Risk Tier</th>
                <th className="px-4 py-2.5">Assessment Review</th>
                <th className="px-4 py-2.5">App Status</th>
                <th className="px-4 py-2.5">Run By</th>
                <th className="px-4 py-2.5">Model</th>
                <th className="px-4 py-2.5">Timestamp (IST)</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {auditLoading ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-xs text-slate-500">
                    Loading prediction records...
                  </td>
                </tr>
              ) : auditData.items.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-xs text-slate-500">
                    No prediction records match your filters.
                  </td>
                </tr>
              ) : (
                auditData.items.map((h) => (
                  <tr key={h.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2.5 font-mono text-xs font-semibold text-navy-900 whitespace-nowrap">
                      <div>{h.assessment_id}</div>
                      {(h.rescore_label || h.is_seeded || h.is_simulation) && (
                        <div
                          className="text-[10px] font-sans text-slate-500 truncate max-w-[130px]"
                          title={h.rescore_label || (h.is_simulation ? "Simulation" : "Synthetic Seed")}
                        >
                          {h.is_simulation ? "Simulation" : h.rescore_label ? h.rescore_label : "Synthetic Seed"}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <div className="font-semibold text-slate-900 truncate max-w-[150px]" title={h.applicant_name}>
                        {h.applicant_name}
                      </div>
                      <div className="text-xs font-mono text-slate-500 whitespace-nowrap">
                        {h.applicant_id}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 font-mono font-semibold whitespace-nowrap">
                      {formatPct(h.predicted_default_probability * 100, 2)}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <RiskBadge label={h.risk_category} compact />
                      {!h.is_simulation &&
                        h.assessment_review_status &&
                        h.assessment_review_status !== "Pending Human Review" && (
                          <div className="mt-0.5 text-[10px] font-medium text-slate-600 whitespace-nowrap">
                            Model: {h.risk_category} -&gt; Reviewer:{" "}
                            {h.final_risk_tier || h.risk_category}
                          </div>
                        )}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <RiskBadge
                        compact
                        label={
                          h.is_simulation
                            ? "N/A - Simulation"
                            : h.assessment_review_status || h.human_review_status || "Pending Human Review"
                        }
                      />
                      {!h.is_simulation && h.reviewed_by_username && (
                        <div className="mt-0.5 text-[10px] text-slate-500 whitespace-nowrap">
                          by {h.reviewed_by_username}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <RiskBadge
                        compact
                        label={
                          h.is_simulation
                            ? "N/A - Simulation"
                            : h.application_status || "Pending Review"
                        }
                      />
                    </td>
                    <td className="px-4 py-2.5 text-xs text-slate-700 font-medium whitespace-nowrap">
                      {h.run_by_username || "system"}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-slate-600 whitespace-nowrap">{h.model_version}</td>
                    <td className="px-4 py-2.5 text-xs text-slate-500 whitespace-nowrap">
                      {formatIST(h.predicted_at)}
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap">
                      <button
                        onClick={() => openDetailsModal(h)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-xs font-semibold text-navy-900 whitespace-nowrap"
                      >
                        <Eye className="h-3.5 w-3.5" /> View Details
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="px-4 py-3 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600">
          <div className="flex items-center gap-2">
            <span>Rows per page:</span>
            <select
              value={auditFilters.page_size}
              onChange={(e) =>
                setAuditFilters({
                  ...auditFilters,
                  page_size: Number(e.target.value),
                  page: 1,
                })
              }
              className="rounded border border-slate-200 bg-white px-2 py-1 text-xs font-semibold"
            >
              <option value={10}>10</option>
              <option value={25}>25</option>
              <option value={50}>50</option>
            </select>
            <span>
              Page <strong>{auditData.page}</strong> of <strong>{auditData.total_pages}</strong> (
              {auditData.total.toLocaleString()} records)
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              disabled={auditData.page <= 1}
              onClick={() => setAuditFilters({ ...auditFilters, page: auditData.page - 1 })}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white disabled:opacity-40 hover:bg-slate-100"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              disabled={auditData.page >= auditData.total_pages}
              onClick={() => setAuditFilters({ ...auditFilters, page: auditData.page + 1 })}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white disabled:opacity-40 hover:bg-slate-100"
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Record / Update Human Assessment Review Modal */}
      <Modal
        isOpen={reviewOpen}
        onClose={() => setReviewOpen(false)}
        title={`${
          result?.assessment_review_status &&
          result.assessment_review_status !== "Pending Human Review"
            ? "Update"
            : "Record"
        } Human Assessment Review — ${result?.assessment_id || ""}`}
        subtitle="Independent assessment sign-off (stored separately from loan application approval status)"
        size="md"
      >
        <form onSubmit={handleSubmitAssessmentReview} className="space-y-4">
          {result &&
            !result.is_seeded &&
            ((result.run_by_id && user?.id && result.run_by_id === user.id) ||
              (result.run_by_username && user?.username && result.run_by_username === user.username)) && (
              <div className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                <strong>Self-review warning:</strong> You ran this assessment (
                {result.run_by_username}). Independent review policy blocks reviewing your own run.
              </div>
            )}
          {reviewError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              {reviewError}
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Decision (Agree / Override)
            </label>
            <select
              value={reviewStatus}
              onChange={(e) => {
                const nextStatus = e.target.value;
                const modelTier = (reviewTargetPred || result)?.risk_category;
                setReviewStatus(nextStatus);
                setReviewError("");
                if (nextStatus === "Reviewed-Agreed" && modelTier) {
                  setReviewFinalTier(modelTier);
                } else if (nextStatus === "Reviewed-Overridden" && reviewFinalTier === modelTier) {
                  setReviewFinalTier("");
                }
              }}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
            >
              <option value="Reviewed-Agreed">Agree (Concur with Model Risk Tier)</option>
              <option value="Reviewed-Overridden">Override (Manual Risk Override)</option>
            </select>
          </div>
          {reviewStatus === "Reviewed-Overridden" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Final Risk Tier *
                </label>
                <select
                  required
                  value={reviewFinalTier}
                  onChange={(e) => setReviewFinalTier(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select tier...</option>
                  <option value="Low">Low</option>
                  <option value="Medium">Medium</option>
                  <option value="High">High</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Reason Category *
                </label>
                <select
                  required
                  value={reviewReasonCategory}
                  onChange={(e) => setReviewReasonCategory(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">Select reason...</option>
                  <option value="Additional information">Additional information</option>
                  <option value="Model limitation">Model limitation</option>
                  <option value="Policy exception">Policy exception</option>
                </select>
              </div>
            </div>
          )}
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Reviewer Comment *{" "}
              {reviewStatus === "Reviewed-Overridden"
                ? `(Minimum 15 characters required: ${reviewComment.trim().length}/15)`
                : "(Logged in Immutable Audit Trail)"}
            </label>
            <textarea
              rows={3}
              required
              minLength={reviewStatus === "Reviewed-Overridden" ? 15 : 3}
              value={reviewComment}
              onChange={(e) => setReviewComment(e.target.value)}
              placeholder="Provide documented justification for agreeing with or overriding the model risk tier..."
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={() => setReviewOpen(false)}
              className="px-4 py-2 rounded-xl border border-slate-200 text-sm font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={reviewSubmitting}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-navy-900 text-white text-sm font-semibold"
            >
              <CheckCircle2 className="h-4 w-4" />
              {reviewSubmitting
                ? "Recording..."
                : result?.assessment_review_status &&
                  result.assessment_review_status !== "Pending Human Review"
                ? "Update Review"
                : "Submit Review"}
            </button>
          </div>
        </form>
      </Modal>

      {/* View Details & Applicant Prediction History Modal */}
      <Modal
        isOpen={Boolean(detailPred)}
        onClose={() => setDetailPred(null)}
        title={
          detailPred
            ? `${detailPred.assessment_id} — ${detailPred.applicant_name} (${detailPred.applicant_id})`
            : ""
        }
        subtitle="Assessment Details, SHAP Breakdown & Applicant Prediction History"
        size="xl"
      >
        {detailPred && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-xl bg-slate-50 border border-slate-200">
              <div className="space-y-1 text-xs">
                <p>
                  <strong>Predicted PD:</strong>{" "}
                  <span className="text-base font-bold text-navy-900">
                    {(detailPred.predicted_default_probability * 100).toFixed(2)}%
                  </span>{" "}
                  <RiskBadge label={detailPred.risk_category} />{" "}
                  <RiskBadge
                    label={
                      detailPred.is_simulation
                        ? "N/A - Simulation"
                        : detailPred.assessment_review_status
                    }
                  />
                </p>
                <p className="text-slate-600">
                  <strong>Model:</strong> {detailPred.model_version} •{" "}
                  <strong>Run by:</strong> {detailPred.run_by_username} •{" "}
                  <strong>App Status:</strong>{" "}
                  {detailPred.is_simulation ? "N/A - Simulation" : detailPred.application_status} •{" "}
                  <strong>Timestamp:</strong> {formatIST(detailPred.predicted_at)}
                </p>
                {detailPred.review_comment && (
                  <p className="text-slate-700">
                    <strong>Review Note ({detailPred.reviewed_by_username}):</strong>{" "}
                    {detailPred.review_comment}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => {
                    setResult(detailPred);
                    if (detailPred.application_id > 0) {
                      setSelectedAppId(String(detailPred.application_id));
                    }
                    setDetailPred(null);
                  }}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-semibold hover:bg-slate-100"
                >
                  Load into Main View
                </button>
                <button
                  onClick={() => handleExportPdf(detailPred)}
                  disabled={exportingPdf}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-900 text-white text-xs font-semibold hover:bg-navy-800"
                >
                  <Download className="h-3.5 w-3.5" /> Export PDF
                </button>
              </div>
            </div>

            {detailPred.applicant_profile && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Loan Amount (INR)</span>
                  <strong>{formatINR(detailPred.applicant_profile.loan_amount)}</strong>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Credit Score</span>
                  <strong>{detailPred.applicant_profile.credit_score}</strong>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Employment</span>
                  <strong>
                    {detailPred.applicant_profile.employment_status} (
                    {detailPred.applicant_profile.employment_duration}y)
                  </strong>
                </div>
                <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-slate-500 block">Defaults / History</span>
                  <strong>
                    {detailPred.applicant_profile.previous_defaults} defaults •{" "}
                    {detailPred.applicant_profile.credit_history_length}y
                  </strong>
                </div>
              </div>
            )}

            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                SHAP Contributors
              </h4>
              <div className="space-y-1.5">
                {detailPred.top_contributing_features.map((f) => (
                  <div
                    key={f.feature}
                    className="flex items-center justify-between gap-3 px-3 py-2 rounded-lg bg-slate-50 border border-slate-200 text-xs"
                  >
                    <span>{f.explanation}</span>
                    <span
                      className={`font-mono font-bold shrink-0 ${
                        f.shap_value >= 0 ? "text-rose-600" : "text-emerald-600"
                      }`}
                    >
                      {detailPred.shap_output_scale === "log_odds"
                        ? `${f.shap_value >= 0 ? "+" : ""}${Number(f.shap_value).toFixed(4)} log-odds`
                        : `${f.shap_value >= 0 ? "+" : ""}${(Number(f.shap_value) * 100).toFixed(2)} pp`}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1.5">
                <History className="h-3.5 w-3.5" />
                Prediction History for {detailPred.applicant_id} ({detailHistory.length})
              </h4>
              <div className="overflow-x-auto border border-slate-200 rounded-xl">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                      <th className="px-3 py-2">Assessment ID</th>
                      <th className="px-3 py-2">Predicted PD</th>
                      <th className="px-3 py-2">Risk Tier</th>
                      <th className="px-3 py-2">Review Status</th>
                      <th className="px-3 py-2">Run By</th>
                      <th className="px-3 py-2">Timestamp (IST)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {detailHistory.map((item) => (
                      <tr key={item.id}>
                        <td className="px-3 py-2 font-mono">{item.assessment_id}</td>
                        <td className="px-3 py-2 font-mono font-semibold">
                          {(item.predicted_default_probability * 100).toFixed(2)}%
                        </td>
                        <td className="px-3 py-2">
                          <RiskBadge label={item.risk_category} />
                          {!item.is_simulation &&
                            item.assessment_review_status &&
                            item.assessment_review_status !== "Pending Human Review" && (
                              <div className="mt-1 text-[10px] text-slate-600 whitespace-nowrap">
                                Model: {item.risk_category} -&gt; Reviewer:{" "}
                                {item.final_risk_tier || item.risk_category}
                              </div>
                            )}
                        </td>
                        <td className="px-3 py-2">
                          <RiskBadge label={item.assessment_review_status} />
                          {!item.is_simulation && item.reviewed_by_username && (
                            <div className="mt-0.5 text-[10px] text-slate-500">
                              by {item.reviewed_by_username}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2">{item.run_by_username}</td>
                        <td className="px-3 py-2 text-slate-500">
                          {formatIST(item.predicted_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
