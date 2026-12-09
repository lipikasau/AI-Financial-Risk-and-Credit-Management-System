"""
Runtime Credit Risk Inference, SHAP Explainability, Anomaly Detection,
and Data Drift Monitoring Service.
"""

from functools import lru_cache
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
import shap

from app.core.config import settings
from app.ml.pipeline import (
    ALL_FEATURES,
    CATEGORICAL_FEATURES,
    FEATURE_DISPLAY_NAMES,
    NUMERIC_FEATURES,
    _map_transformed_feature_to_base,
)


class ModelBundle:
    """Thread-safe holder for cached Joblib model and deterministic SHAP explainer."""

    def __init__(self, version: str, model_artifact_path: str):
        self.version = version
        artifact_path = Path(model_artifact_path)
        if not artifact_path.exists():
            # Fallback to configured model_artifacts_path by filename
            artifact_path = settings.model_artifacts_path / artifact_path.name
        bundle = joblib.load(artifact_path)
        self.pipeline = bundle["pipeline"]
        self.algorithm = bundle["algorithm"]
        self.base_value = float(bundle.get("base_value", 0.0))

        self.preprocessor = self.pipeline.named_steps["preprocessor"]
        self.classifier = self.pipeline.named_steps["classifier"]
        self.transformed_feature_names = list(self.preprocessor.get_feature_names_out())
        self.shap_background = bundle.get("shap_background")

        if self.algorithm == "LogisticRegression":
            bg = (
                self.shap_background
                if self.shap_background is not None
                else np.zeros((1, len(self.transformed_feature_names)))
            )
            self.shap_background = bg
            self.explainer = shap.LinearExplainer(self.classifier, bg)
        else:
            self.explainer = shap.TreeExplainer(self.classifier)

        anomaly_path = settings.model_artifacts_path / f"anomaly_detector_{version}.joblib"
        if anomaly_path.exists():
            anom_bundle = joblib.load(anomaly_path)
            self.anomaly_pipeline = anom_bundle["pipeline"]
            self.numeric_stats = anom_bundle.get("numeric_stats", {})
        else:
            self.anomaly_pipeline = None
            self.numeric_stats = {}


@lru_cache(maxsize=8)
def _load_model_bundle_cached(version: str, artifact_path: str, mtime: float) -> ModelBundle:
    return ModelBundle(version=version, model_artifact_path=artifact_path)


def load_model_bundle(version: str, artifact_path: str) -> ModelBundle:
    p = Path(artifact_path)
    if not p.exists():
        p = settings.model_artifacts_path / p.name
    mtime = os.path.getmtime(p) if p.exists() else 0.0
    return _load_model_bundle_cached(version, str(p), mtime)


def format_inr_indian(value: Any) -> str:
    """Format numeric INR amount with standard Indian 2,2,3 digit grouping."""
    try:
        num = int(round(float(value or 0)))
    except (TypeError, ValueError):
        return f"INR {value}"
    sign = "-" if num < 0 else ""
    s = str(abs(num))
    if len(s) <= 3:
        grouped = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{sign}INR {grouped}"


def format_feature_value(feature: str, value: Any) -> str:
    """Format feature value consistently across applicant profile and SHAP text."""
    if value is None:
        return "N/A"
    if feature in ("annual_income", "loan_amount", "existing_debt"):
        return format_inr_indian(value)
    if feature == "debt_to_income_ratio":
        return f"{float(value) * 100:.2f}%"
    if feature in ("employment_duration", "credit_history_length"):
        return f"{float(value):.1f} yrs"
    if feature == "age":
        return f"{int(round(float(value)))} yrs"
    if feature in ("credit_score", "previous_defaults", "existing_loans_count"):
        return f"{int(round(float(value)))}"
    return str(value)


def compute_single_row_shap_and_base(
    bundle: ModelBundle, X_trans_row: np.ndarray
) -> Tuple[np.ndarray, float, str, Optional[float]]:
    """
    Compute deterministic SHAP values, explainer baseline, output scale, and exact final log-odds (if applicable).
    """
    if bundle.algorithm == "LogisticRegression":
        sv = bundle.explainer.shap_values(X_trans_row)[0]
        base = float(np.atleast_1d(bundle.explainer.expected_value)[0])
        final_lo = float(bundle.classifier.decision_function(X_trans_row)[0])
        return sv, base, "log_odds", final_lo

    if bundle.algorithm in ("GradientBoostingClassifier", "HistGradientBoostingClassifier"):
        raw_shap = bundle.explainer.shap_values(X_trans_row)
        if isinstance(raw_shap, list):
            sv = raw_shap[1][0]
            base = float(np.atleast_1d(bundle.explainer.expected_value)[-1])
        elif isinstance(raw_shap, np.ndarray) and raw_shap.ndim == 3:
            sv = raw_shap[0, :, 1]
            base = float(np.atleast_1d(bundle.explainer.expected_value)[-1])
        else:
            sv = raw_shap[0]
            base = float(np.atleast_1d(bundle.explainer.expected_value)[0])
        final_lo = float(base + np.sum(sv))
        return sv, base, "log_odds", final_lo

    raw_shap = bundle.explainer.shap_values(X_trans_row)
    if isinstance(raw_shap, list):
        return raw_shap[1][0], float(np.atleast_1d(bundle.explainer.expected_value)[-1]), "probability", None
    if isinstance(raw_shap, np.ndarray) and raw_shap.ndim == 3:
        return raw_shap[0, :, 1], float(np.atleast_1d(bundle.explainer.expected_value)[-1]), "probability", None
    return raw_shap[0], float(np.atleast_1d(bundle.explainer.expected_value)[0]), "probability", None


def classify_risk_category(probability: float) -> str:
    """
    Map predicted default probability to configurable risk category.
    Thresholds are configurable decision-support settings, NOT banking standards.
    """
    if probability < settings.RISK_THRESHOLD_LOW_MAX:
        return "Low"
    if probability < settings.RISK_THRESHOLD_MEDIUM_MAX:
        return "Medium"
    return "High"


def _build_feature_explanation(
    feature: str,
    display_name: str,
    value: Any,
    shap_val: float,
    output_scale: str = "log_odds",
) -> str:
    direction = "increased" if shap_val >= 0 else "reduced"
    formatted_val = format_feature_value(feature, value)
    if output_scale == "probability":
        return (
            f"{display_name} ({formatted_val}) {direction} predicted default risk "
            f"by {abs(shap_val) * 100:.2f} percentage points relative to the portfolio average (SHAP: {shap_val:+.4f})."
        )
    return (
        f"{display_name} ({formatted_val}) {direction} predicted default risk "
        f"by {abs(shap_val):.4f} log-odds relative to the portfolio average (SHAP: {shap_val:+.4f})."
    )


def predict_credit_risk_with_shap(
    record: Dict[str, Any],
    model_version: str,
    artifact_path: str,
    top_n: int = 7,
) -> Dict[str, Any]:
    """Run credit default probability inference and compute per-applicant SHAP contributions."""
    bundle = load_model_bundle(model_version, artifact_path)

    row_dict = {feat: record.get(feat) for feat in ALL_FEATURES}
    missing_count = sum(1 for v in row_dict.values() if v is None)
    input_df = pd.DataFrame([row_dict])

    prob = float(bundle.pipeline.predict_proba(input_df)[0, 1])
    pred_class = int(prob >= 0.50)
    risk_category = classify_risk_category(prob)

    # Compute local deterministic SHAP explanation
    X_trans = bundle.preprocessor.transform(input_df)
    shap_vals, base_val, output_scale, final_lo = compute_single_row_shap_and_base(bundle, X_trans)
    rounded_base = round(base_val, 5)

    aggregated: Dict[str, float] = {f: 0.0 for f in ALL_FEATURES}
    for idx, fname in enumerate(bundle.transformed_feature_names):
        base_feat = _map_transformed_feature_to_base(fname)
        if base_feat in aggregated:
            aggregated[base_feat] += float(shap_vals[idx])

    contributions = []
    for feat, s_val in aggregated.items():
        display = FEATURE_DISPLAY_NAMES.get(feat, feat)
        raw_val = row_dict.get(feat)
        contributions.append(
            {
                "feature": feat,
                "display_name": display,
                "feature_value": raw_val,
                "shap_value": round(s_val, 5),
                "impact_direction": "increases_risk" if s_val >= 0 else "reduces_risk",
                "explanation": _build_feature_explanation(
                    feat, display, raw_val, s_val, output_scale=output_scale
                ),
            }
        )

    contributions.sort(key=lambda c: abs(c["shap_value"]), reverse=True)

    # Keep top_n individual features + exact residual row "All other features (n)"
    top_features = contributions[:top_n]
    remainder = contributions[top_n:]
    target_final = final_lo if output_scale == "log_odds" and final_lo is not None else prob
    if remainder:
        residual_val = round(target_final - rounded_base - sum(c["shap_value"] for c in top_features), 5)
        rem_dir = "increases_risk" if residual_val >= 0 else "reduces_risk"
        rem_verb = "increased" if residual_val >= 0 else "reduced"
        rem_expl = (
            f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
            f"by {abs(residual_val) * 100:.2f} percentage points relative to the portfolio average (SHAP: {residual_val:+.4f})."
            if output_scale == "probability"
            else f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
            f"by {abs(residual_val):.4f} log-odds relative to the portfolio average (SHAP: {residual_val:+.4f})."
        )
        top_features = top_features + [
            {
                "feature": "__other_features__",
                "display_name": f"All other features ({len(remainder)})",
                "feature_value": f"{len(remainder)} features",
                "shap_value": residual_val,
                "impact_direction": rem_dir,
                "explanation": rem_expl,
            }
        ]

    total_shap = round(sum(c["shap_value"] for c in top_features), 5)
    baseline_prob = (
        round(float(1.0 / (1.0 + np.exp(-rounded_base))), 5)
        if output_scale == "log_odds"
        else rounded_base
    )
    final_log_odds = round(rounded_base + total_shap, 5) if output_scale == "log_odds" else None

    return {
        "predicted_default_probability": round(prob, 5),
        "predicted_class": pred_class,
        "risk_category": risk_category,
        "top_contributing_features": top_features,
        "all_contributing_features": contributions,
        "base_value": rounded_base,
        "baseline_probability": baseline_prob,
        "final_log_odds": final_log_odds,
        "shap_output_scale": output_scale,
        "total_shap_adjustment": total_shap,
        "missing_inputs_count": missing_count,
        "threshold_config": {
            "low_max": settings.RISK_THRESHOLD_LOW_MAX,
            "medium_max": settings.RISK_THRESHOLD_MEDIUM_MAX,
        },
    }


def evaluate_application_anomaly(
    record: Dict[str, Any],
    model_version: str,
    artifact_path: str,
    duplicate_name_count: int = 0,
) -> Dict[str, Any]:
    """
    Detect potential anomalies using Isolation Forest + statistical Z-score
    + financial attribute consistency checks.
    Never labels records as confirmed fraud; always classifies as Potential Anomaly.
    """
    bundle = load_model_bundle(model_version, artifact_path)
    row_dict = {feat: record.get(feat) for feat in ALL_FEATURES}
    input_df = pd.DataFrame([row_dict])

    reasons: List[str] = []

    # 1. Isolation Forest score (decision_function < 0 indicates outlier)
    iso_flagged = False
    normalized_score = 0.0
    if bundle.anomaly_pipeline is not None:
        raw_decision = float(bundle.anomaly_pipeline.decision_function(input_df)[0])
        pred = int(bundle.anomaly_pipeline.predict(input_df)[0])
        # Convert decision_function into [0, 1] risk-like anomaly score (higher = more anomalous)
        normalized_score = float(np.clip(0.5 - raw_decision * 1.6, 0.0, 1.0))
        if pred == -1:
            iso_flagged = True
            reasons.append(
                f"Isolation Forest flagged multidimensional feature combination (score={normalized_score:.2f})."
            )

    # 2. Domain consistency & financial ratio checks
    annual_income = float(record.get("annual_income") or 1.0)
    loan_amount = float(record.get("loan_amount") or 0.0)
    existing_debt = float(record.get("existing_debt") or 0.0)
    emp_status = str(record.get("employment_status") or "")
    emp_duration = float(record.get("employment_duration") or 0.0)
    age = int(record.get("age") or 18)
    credit_hist = float(record.get("credit_history_length") or 0.0)
    dti = float(record.get("debt_to_income_ratio") or 0.0)

    loan_to_income = loan_amount / max(annual_income, 1.0)
    if loan_to_income > 1.8:
        reasons.append(
            f"Unusually high loan-to-income ratio ({loan_to_income:.2f}x annual income)."
        )
        normalized_score = max(normalized_score, min(0.95, 0.55 + (loan_to_income - 1.8) * 0.12))

    if emp_status == "Unemployed" and emp_duration > 3.0:
        reasons.append(
            f"Inconsistent employment data: status is Unemployed while employment duration is {emp_duration:.1f} years."
        )
        normalized_score = max(normalized_score, 0.78)

    if credit_hist > max(0, age - 15):
        reasons.append(
            f"Inconsistent credit history ({credit_hist:.1f} yrs) relative to applicant age ({age})."
        )
        normalized_score = max(normalized_score, 0.75)

    if existing_debt > annual_income * 2.0 or dti > 1.05:
        reasons.append(
            f"Extreme leverage profile (DTI={dti:.2f}, existing debt=INR {existing_debt:,.0f})."
        )
        normalized_score = max(normalized_score, 0.72)

    if duplicate_name_count > 0:
        reasons.append(
            f"Potential duplicate applicant record detected ({duplicate_name_count} matching profile(s))."
        )
        normalized_score = max(normalized_score, 0.68)

    # 3. Statistical Z-score check against training baseline
    for col in ["loan_amount", "annual_income", "existing_debt", "debt_to_income_ratio"]:
        stats = bundle.numeric_stats.get(col)
        val = row_dict.get(col)
        if stats and val is not None and stats.get("std", 0) > 0:
            z = abs((float(val) - stats["mean"]) / stats["std"])
            if z > 3.2:
                reasons.append(
                    f"Statistical outlier on {FEATURE_DISPLAY_NAMES.get(col, col)} (|z|={z:.2f} vs baseline)."
                )
                normalized_score = max(normalized_score, min(0.92, 0.58 + (z - 3.2) * 0.08))

    is_potential_anomaly = iso_flagged or len(reasons) > 0
    return {
        "anomaly_score": round(float(normalized_score), 4),
        "is_potential_anomaly": bool(is_potential_anomaly),
        "detection_method": "IsolationForest+Statistical+RuleChecks",
        "flag_reasons": reasons,
    }


def compute_data_drift(
    feature_baseline: Dict[str, Any],
    incoming_df: pd.DataFrame,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Compute Population Stability Index (PSI) and Kolmogorov-Smirnov (KS) drift
    diagnostics between training baseline and incoming application records.
    """
    if incoming_df.empty or not feature_baseline:
        return "Insufficient Data", []

    numeric_baseline = feature_baseline.get("numeric", {})
    results: List[Dict[str, Any]] = []
    max_psi = 0.0

    for col in NUMERIC_FEATURES:
        base = numeric_baseline.get(col)
        if not base or col not in incoming_df.columns:
            continue
        cur_series = incoming_df[col].dropna().astype(float)
        if len(cur_series) < 5:
            continue

        edges = np.array(base["bin_edges"], dtype=float)
        # Extend outer edges to cover unseen incoming min/max cleanly
        edges[0] = min(edges[0], float(cur_series.min()) - 1e-3)
        edges[-1] = max(edges[-1], float(cur_series.max()) + 1e-3)

        cur_counts, _ = np.histogram(cur_series, bins=edges)
        cur_props = np.clip(cur_counts / max(len(cur_series), 1), 1e-4, 1.0)
        base_props = np.clip(np.array(base["bin_proportions"], dtype=float), 1e-4, 1.0)

        psi = float(np.sum((cur_props - base_props) * np.log(cur_props / base_props)))
        max_psi = max(max_psi, psi)

        ref_sample = base.get("reference_sample", [])
        ks_stat, ks_p = (None, None)
        if ref_sample:
            ks_res = ks_2samp(ref_sample, cur_series.values)
            ks_stat = round(float(ks_res.statistic), 4)
            ks_p = round(float(ks_res.pvalue), 4)

        if psi >= settings.DRIFT_PSI_ALERT:
            status = "Drift Alert"
        elif psi >= settings.DRIFT_PSI_WARNING:
            status = "Warning"
        else:
            status = "Stable"

        results.append(
            {
                "feature": FEATURE_DISPLAY_NAMES.get(col, col),
                "baseline_mean": round(float(base["mean"]), 3),
                "current_mean": round(float(cur_series.mean()), 3),
                "psi": round(psi, 4),
                "ks_statistic": ks_stat,
                "ks_p_value": ks_p,
                "status": status,
            }
        )

    if max_psi >= settings.DRIFT_PSI_ALERT:
        overall = "Drift Alert"
    elif max_psi >= settings.DRIFT_PSI_WARNING:
        overall = "Warning"
    else:
        overall = "Healthy"

    results.sort(key=lambda r: r["psi"], reverse=True)
    return overall, results
