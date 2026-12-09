"""
Machine Learning Credit Risk & Anomaly Detection Training Pipeline.

Trains and compares Logistic Regression, Random Forest, and Gradient Boosting
classifiers using cross-validation and hyperparameter tuning, with particular
attention to default-class recall (minimizing costly false negatives).
Also fits an Isolation Forest anomaly detector and computes baseline feature
distributions for downstream data-drift monitoring.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    IsolationForest,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import GridSearchCV, StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.core.config import settings
from app.ml.dataset_generator import (
    EMPLOYMENT_STATUSES,
    LOAN_PURPOSES,
    REGIONS,
    generate_synthetic_dataset,
)

NUMERIC_FEATURES: List[str] = [
    "age",
    "annual_income",
    "employment_duration",
    "loan_amount",
    "existing_debt",
    "credit_history_length",
    "previous_defaults",
    "existing_loans_count",
    "debt_to_income_ratio",
    "credit_score",
]

CATEGORICAL_FEATURES: List[str] = [
    "employment_status",
    "loan_purpose",
    "region",
]

ALL_FEATURES: List[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES

FEATURE_DISPLAY_NAMES: Dict[str, str] = {
    "age": "Applicant Age",
    "annual_income": "Annual Income",
    "employment_duration": "Employment Duration (yrs)",
    "loan_amount": "Requested Loan Amount",
    "existing_debt": "Existing Debt",
    "credit_history_length": "Credit History Length (yrs)",
    "previous_defaults": "Previous Defaults",
    "existing_loans_count": "Existing Loans Count",
    "debt_to_income_ratio": "Debt-to-Income Ratio",
    "credit_score": "Credit Score",
    "employment_status": "Employment Status",
    "loan_purpose": "Loan Purpose",
    "region": "Region",
}


def build_preprocessor() -> ColumnTransformer:
    """Create a reproducible preprocessing pipeline for numeric and categorical features."""
    numeric_transformer = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_transformer = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="most_frequent")),
            (
                "encoder",
                OneHotEncoder(
                    categories=[EMPLOYMENT_STATUSES, LOAN_PURPOSES, REGIONS],
                    handle_unknown="ignore",
                    sparse_output=False,
                ),
            ),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_transformer, NUMERIC_FEATURES),
            ("cat", categorical_transformer, CATEGORICAL_FEATURES),
        ],
        remainder="drop",
    )


def analyze_outliers_iqr(df: pd.DataFrame) -> Dict[str, Any]:
    """Perform IQR outlier diagnostics across numeric features."""
    summary: Dict[str, Any] = {}
    for col in NUMERIC_FEATURES:
        series = df[col].dropna()
        q1 = float(series.quantile(0.25))
        q3 = float(series.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        outlier_count = int(((series < lower) | (series > upper)).sum())
        summary[col] = {
            "q1": round(q1, 3),
            "q3": round(q3, 3),
            "lower_bound": round(lower, 3),
            "upper_bound": round(upper, 3),
            "outlier_count": outlier_count,
        }
    return summary


def _downsample_curve(x_vals: np.ndarray, y_vals: np.ndarray, max_points: int = 30) -> List[Dict[str, float]]:
    if len(x_vals) <= max_points:
        indices = np.arange(len(x_vals))
    else:
        indices = np.linspace(0, len(x_vals) - 1, max_points, dtype=int)
    return [
        {"x": round(float(x_vals[i]), 4), "y": round(float(y_vals[i]), 4)}
        for i in indices
    ]


def _find_f2_optimal_threshold(y_true: pd.Series, y_prob: np.ndarray) -> float:
    """
    Find probability cutoff maximizing F2-score (weights Recall 2x Precision)
    to reduce costly false negatives in credit default screening.
    """
    best_thresh = 0.30
    best_f2 = -1.0
    for thresh in np.linspace(0.12, 0.55, 44):
        preds = (y_prob >= thresh).astype(int)
        prec = precision_score(y_true, preds, zero_division=0)
        rec = recall_score(y_true, preds, zero_division=0)
        if prec + rec == 0:
            continue
        f2 = (5.0 * prec * rec) / (4.0 * prec + rec)
        if f2 > best_f2:
            best_f2 = f2
            best_thresh = float(thresh)
    return round(best_thresh, 2)


def compute_monotonicity_violation_rate(estimator: Pipeline, X_sample: pd.DataFrame) -> float:
    """Measure fraction of test cases where increasing loan_amount, existing_debt, or DTI lowers PD."""
    tol = 1e-4
    base_probs = estimator.predict_proba(X_sample)[:, 1]
    violations = []

    s_loan = X_sample.copy()
    s_loan["loan_amount"] = s_loan["loan_amount"] * 1.5
    violations.append(float(np.mean(estimator.predict_proba(s_loan)[:, 1] < base_probs - tol)))

    s_debt = X_sample.copy()
    s_debt["existing_debt"] = s_debt["existing_debt"] + 200000.0
    violations.append(float(np.mean(estimator.predict_proba(s_debt)[:, 1] < base_probs - tol)))

    s_dti = X_sample.copy()
    s_dti["debt_to_income_ratio"] = s_dti["debt_to_income_ratio"] + 0.25
    violations.append(float(np.mean(estimator.predict_proba(s_dti)[:, 1] < base_probs - tol)))

    return round(float(np.mean(violations)), 4)


def _evaluate_model(
    name: str,
    estimator: Pipeline,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    cv_roc_auc: float,
    best_params: Dict[str, Any],
    decision_threshold: float = 0.50,
) -> Dict[str, Any]:
    y_prob = estimator.predict_proba(X_test)[:, 1]
    y_pred = (y_prob >= decision_threshold).astype(int)
    cm = confusion_matrix(y_test, y_pred)
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]

    fpr, tpr, _ = roc_curve(y_test, y_prob)
    prec_curve, rec_curve, _ = precision_recall_curve(y_test, y_prob)

    acc = float(accuracy_score(y_test, y_pred))
    prec = float(precision_score(y_test, y_pred, zero_division=0))
    rec = float(recall_score(y_test, y_pred, zero_division=0))
    f1 = float(f1_score(y_test, y_pred, zero_division=0))
    roc_auc = float(roc_auc_score(y_test, y_prob))
    pr_auc = float(average_precision_score(y_test, y_prob))
    brier = float(brier_score_loss(y_test, y_prob))
    mono_viol = compute_monotonicity_violation_rate(estimator, X_test)

    return {
        "name": name,
        "decision_threshold": decision_threshold,
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1_score": round(f1, 4),
        "roc_auc": round(roc_auc, 4),
        "pr_auc": round(pr_auc, 4),
        "brier_score": round(brier, 4),
        "cv_roc_auc": round(float(cv_roc_auc), 4),
        "monotonicity_violation_rate": mono_viol,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "roc_curve": _downsample_curve(fpr, tpr),
        "pr_curve": _downsample_curve(rec_curve[::-1], prec_curve[::-1]),
        "best_params": {str(k): str(v) for k, v in best_params.items()},
        # Governance composite score emphasizing ROC-AUC, default-class Recall, and risk monotonicity
        "selection_score": round(0.55 * roc_auc + 0.45 * rec - 0.50 * mono_viol, 4),
    }


def _compute_feature_baseline(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute reference feature distributions for PSI and KS drift monitoring."""
    numeric_stats: Dict[str, Any] = {}
    for col in NUMERIC_FEATURES:
        series = df[col].dropna().astype(float)
        quantiles = np.quantile(series, np.linspace(0, 1, 11))
        # Ensure strictly increasing bin edges by adding tiny epsilon if needed
        edges = quantiles.tolist()
        for i in range(1, len(edges)):
            if edges[i] <= edges[i - 1]:
                edges[i] = edges[i - 1] + 1e-6
        counts, _ = np.histogram(series, bins=edges)
        proportions = (counts / max(len(series), 1)).tolist()
        numeric_stats[col] = {
            "mean": round(float(series.mean()), 4),
            "std": round(float(series.std(ddof=1)), 4),
            "min": round(float(series.min()), 4),
            "max": round(float(series.max()), 4),
            "bin_edges": [round(float(e), 4) for e in edges],
            "bin_proportions": [round(float(p), 6) for p in proportions],
            "reference_sample": [round(float(v), 4) for v in series.sample(n=min(400, len(series)), random_state=42)],
        }

    categorical_stats: Dict[str, Any] = {}
    for col in CATEGORICAL_FEATURES:
        vc = df[col].fillna("Unknown").value_counts(normalize=True)
        categorical_stats[col] = {str(k): round(float(v), 6) for k, v in vc.items()}

    return {"numeric": numeric_stats, "categorical": categorical_stats}


def _map_transformed_feature_to_base(transformed_name: str) -> str:
    """Map ColumnTransformer output name back to original feature name."""
    if transformed_name.startswith("num__"):
        return transformed_name.replace("num__", "", 1)
    if transformed_name.startswith("cat__"):
        rest = transformed_name.replace("cat__", "", 1)
        for cat in CATEGORICAL_FEATURES:
            if rest.startswith(f"{cat}_"):
                return cat
        return rest
    return transformed_name


def compute_global_shap_importance(
    pipeline_model: Pipeline,
    X_sample: pd.DataFrame,
    algorithm_name: str,
    shap_background: Optional[np.ndarray] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """Compute global probability-scale SHAP feature importance aggregated to original feature names."""
    preprocessor = pipeline_model.named_steps["preprocessor"]
    classifier = pipeline_model.named_steps["classifier"]

    X_trans = preprocessor.transform(X_sample)
    feature_names = list(preprocessor.get_feature_names_out())

    if algorithm_name == "LogisticRegression":
        bg = shap_background if shap_background is not None else X_trans
        explainer = shap.LinearExplainer(classifier, bg)
        shap_vals = explainer.shap_values(X_trans)
        expected_val = float(np.atleast_1d(explainer.expected_value)[0])
    else:
        explainer = shap.TreeExplainer(classifier)
        raw_shap = explainer.shap_values(X_trans)
        if isinstance(raw_shap, list):
            shap_vals = raw_shap[1]
            expected_val = float(np.atleast_1d(explainer.expected_value)[-1])
        elif isinstance(raw_shap, np.ndarray) and raw_shap.ndim == 3:
            shap_vals = raw_shap[:, :, 1]
            expected_val = float(np.atleast_1d(explainer.expected_value)[-1])
        else:
            shap_vals = raw_shap
            expected_val = float(np.atleast_1d(explainer.expected_value)[0])

    aggregated: Dict[str, np.ndarray] = {f: np.zeros(X_trans.shape[0]) for f in ALL_FEATURES}
    for idx, fname in enumerate(feature_names):
        base = _map_transformed_feature_to_base(fname)
        if base in aggregated:
            aggregated[base] += shap_vals[:, idx]

    importance_list = []
    for feat, vals in aggregated.items():
        mean_abs = float(np.mean(np.abs(vals)))
        mean_signed = float(np.mean(vals))
        importance_list.append(
            {
                "feature": feat,
                "display_name": FEATURE_DISPLAY_NAMES.get(feat, feat),
                "mean_abs_shap": round(mean_abs, 5),
                "mean_signed_shap": round(mean_signed, 5),
            }
        )

    importance_list.sort(key=lambda item: item["mean_abs_shap"], reverse=True)
    return importance_list, expected_val


def run_training_pipeline(
    version: str = "v1.0.0",
    dataset_version: str = "synthetic_credit_v1.0",
    n_records: int = 1250,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Execute the end-to-end data preparation, model comparison, SHAP extraction,
    Isolation Forest fitting, and artifact persistence pipeline.
    """
    datasets_dir = settings.datasets_path
    artifacts_dir = settings.model_artifacts_path

    raw_path = datasets_dir / "synthetic_credit_applications_raw.csv"
    if raw_path.exists():
        raw_df = pd.read_csv(raw_path)
    else:
        raw_df = generate_synthetic_dataset(n_records=n_records, seed=seed, output_dir=datasets_dir)

    raw_count = len(raw_df)
    missing_summary = {col: int(raw_df[col].isna().sum()) for col in ALL_FEATURES if raw_df[col].isna().sum() > 0}

    # 1. Duplicate removal
    clean_df = raw_df.drop_duplicates(subset=["applicant_id"]).copy()
    duplicates_removed = raw_count - len(clean_df)

    # 2. Outlier diagnostics (documented before model fitting)
    outlier_report = analyze_outliers_iqr(clean_df)

    X = clean_df[ALL_FEATURES].copy()
    y = clean_df["default_label"].astype(int)

    # 3. Stratified Train-Test split (80/20)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=seed, stratify=y
    )

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)

    n_cat_cols = len(EMPLOYMENT_STATUSES) + len(LOAN_PURPOSES) + len(REGIONS)
    # Monotonic constraints aligned to NUMERIC_FEATURES order:
    # age(0), annual_income(-1), employment_duration(-1), loan_amount(+1), existing_debt(+1),
    # credit_history_length(-1), previous_defaults(+1), existing_loans_count(+1),
    # debt_to_income_ratio(+1), credit_score(-1), one-hot categoricals(0)
    hgb_monotonic_cst = [0, -1, -1, 1, 1, -1, 1, 1, 1, -1] + [0] * n_cat_cols

    candidates = [
        (
            "LogisticRegression",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor()),
                    ("classifier", LogisticRegression(max_iter=1000, random_state=seed)),
                ]
            ),
            {
                "classifier__C": [0.1, 1.0, 5.0],
            },
        ),
        (
            "RandomForestClassifier",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor()),
                    ("classifier", RandomForestClassifier(random_state=seed, n_jobs=1)),
                ]
            ),
            {
                "classifier__n_estimators": [120, 200],
                "classifier__max_depth": [6, 10, None],
                "classifier__min_samples_leaf": [2, 5],
            },
        ),
        (
            "HistGradientBoostingClassifier",
            Pipeline(
                steps=[
                    ("preprocessor", build_preprocessor()),
                    (
                        "classifier",
                        HistGradientBoostingClassifier(
                            monotonic_cst=hgb_monotonic_cst,
                            random_state=seed,
                        ),
                    ),
                ]
            ),
            {
                "classifier__max_iter": [80, 140],
                "classifier__learning_rate": [0.04, 0.08],
                "classifier__max_leaf_nodes": [15, 31],
                "classifier__min_samples_leaf": [20, 35],
            },
        ),
    ]

    comparison_results: List[Dict[str, Any]] = []
    fitted_models: Dict[str, Pipeline] = {}

    for model_name, pipe, param_grid in candidates:
        search = GridSearchCV(
            estimator=pipe,
            param_grid=param_grid,
            scoring="roc_auc",
            cv=cv,
            n_jobs=1,
            refit=True,
        )
        search.fit(X_train, y_train)
        best_pipe = search.best_estimator_
        fitted_models[model_name] = best_pipe
        oof_probs = cross_val_predict(best_pipe, X_train, y_train, cv=cv, method="predict_proba")[:, 1]
        opt_thresh = _find_f2_optimal_threshold(y_train, oof_probs)
        eval_metrics = _evaluate_model(
            name=model_name,
            estimator=best_pipe,
            X_test=X_test,
            y_test=y_test,
            cv_roc_auc=search.best_score_,
            best_params=search.best_params_,
            decision_threshold=opt_thresh,
        )
        comparison_results.append(eval_metrics)

    # Select best validated model prioritizing ROC-AUC and default Recall
    comparison_results.sort(key=lambda m: m["selection_score"], reverse=True)
    best_metrics = comparison_results[0]
    best_algorithm = best_metrics["name"]
    best_pipeline = fitted_models[best_algorithm]

    # 4. Deterministic stratified background & Global SHAP on held-out sample
    _, X_bg_raw = train_test_split(
        X_train,
        test_size=min(100, max(20, len(X_train) // 5)),
        random_state=seed,
        stratify=y_train,
    )
    shap_background = best_pipeline.named_steps["preprocessor"].transform(X_bg_raw)
    shap_sample = X_test.iloc[: min(100, len(X_test))].copy()
    global_importance, base_value = compute_global_shap_importance(
        best_pipeline, shap_sample, best_algorithm, shap_background=shap_background
    )
    base_prob_equiv = (
        round(float(1.0 / (1.0 + np.exp(-base_value))), 6)
        if best_algorithm in ("LogisticRegression", "GradientBoostingClassifier", "HistGradientBoostingClassifier")
        else round(float(base_value), 6)
    )

    # 5. Train Isolation Forest Anomaly Detector on clean numeric + encoded features
    anomaly_preprocessor = build_preprocessor()
    anomaly_pipeline = Pipeline(
        steps=[
            ("preprocessor", anomaly_preprocessor),
            (
                "detector",
                IsolationForest(
                    n_estimators=150,
                    contamination=settings.ANOMALY_CONTAMINATION,
                    random_state=seed,
                ),
            ),
        ]
    )
    anomaly_pipeline.fit(X_train)

    # 6. Compute training data baseline for drift monitoring
    feature_baseline = _compute_feature_baseline(X_train)

    # 7. Persist artifacts using Joblib
    model_artifact_path = artifacts_dir / f"credit_risk_model_{version}.joblib"
    anomaly_artifact_path = artifacts_dir / f"anomaly_detector_{version}.joblib"
    metadata_path = artifacts_dir / f"model_metadata_{version}.json"

    joblib.dump(
        {
            "pipeline": best_pipeline,
            "algorithm": best_algorithm,
            "version": version,
            "dataset_version": dataset_version,
            "base_value": base_value,
            "shap_background": shap_background,
            "features": ALL_FEATURES,
        },
        model_artifact_path,
    )
    joblib.dump(
        {
            "pipeline": anomaly_pipeline,
            "version": version,
            "contamination": settings.ANOMALY_CONTAMINATION,
            "numeric_stats": feature_baseline["numeric"],
        },
        anomaly_artifact_path,
    )

    documentation = {
        "purpose": (
            "Predict probability of loan default as a decision-support signal for credit risk analysts. "
            "Not intended for fully automated credit origination."
        ),
        "training_data": (
            f"100% synthetic INR credit risk dataset ({dataset_version}) containing {len(clean_df)} "
            f"deduplicated applications (80% train={len(X_train)}, 20% test={len(X_test)})."
        ),
        "features_used": [FEATURE_DISPLAY_NAMES.get(f, f) for f in ALL_FEATURES],
        "evaluation_notes": (
            "Evaluated with 5-fold stratified cross-validation and held-out test set. "
            "Model selection weights ROC-AUC (55%) and default-class Recall (45%) using F2-optimal "
            "threshold tuning on out-of-fold probabilities rather than balanced class weights, "
            "preserving empirical probability calibration (Brier score)."
        ),
        "shap_baseline_methodology": (
            f"SHAP baseline (expected_value={round(float(base_value), 4)} log-odds; "
            f"p_base=sigmoid(base)={round(base_prob_equiv * 100, 2)}%) is computed directly by the explainer "
            f"over the stratified unweighted training background (empirical train default rate="
            f"{round(float(y_train.mean()) * 100, 2)}%, class_weight=None), so baseline + sum(SHAP) equals "
            "the final log-odds exactly and sigmoid(final_log_odds) equals the predicted default probability. "
            "Balanced class weights are omitted to avoid shifting uncalibrated base rates to 50%."
        ),
        "limitations": [
            "Trained on synthetic INR data with simulated macroeconomic and behavioral correlations.",
            "Does not capture macroeconomic shocks, collateral appraisals, or verified income documents.",
            "Configurable risk thresholds (Low < 0.30, Medium 0.30-0.65, High >= 0.65) are illustrative and NOT banking standards.",
        ],
        "known_biases": [
            "Synthetic regional and employment-status priors reflect assumed portfolio weights rather than real populations.",
            "Fairness Notice: Geographic Region and Loan Purpose are included for synthetic segmentation demonstration only; Region can act as a socioeconomic proxy and must undergo disparate-impact review or exclusion before any real production deployment.",
            "Credit score and credit history length correlate strongly, which may disadvantage younger or thin-file applicants.",
        ],
        "intended_use": "Portfolio risk consulting demonstration, analyst triage, and internal control governance.",
        "human_oversight": (
            "Mandatory human credit officer review is required before any loan approval or rejection decision."
        ),
    }

    metrics_payload = {
        "selected_model": best_algorithm,
        "decision_threshold": best_metrics["decision_threshold"],
        "accuracy": best_metrics["accuracy"],
        "precision": best_metrics["precision"],
        "recall": best_metrics["recall"],
        "f1_score": best_metrics["f1_score"],
        "roc_auc": best_metrics["roc_auc"],
        "pr_auc": best_metrics["pr_auc"],
        "brier_score": best_metrics["brier_score"],
        "cv_roc_auc": best_metrics["cv_roc_auc"],
        "confusion_matrix": best_metrics["confusion_matrix"],
        "roc_curve": best_metrics["roc_curve"],
        "pr_curve": best_metrics["pr_curve"],
        "comparison_table": comparison_results,
        "calibration_and_shap_baseline": {
            "empirical_train_default_rate": round(float(y_train.mean()), 4),
            "shap_baseline_value": round(float(base_value), 5),
            "shap_baseline_probability": base_prob_equiv,
            "shap_scale": (
                "log_odds"
                if best_algorithm in ("LogisticRegression", "GradientBoostingClassifier", "HistGradientBoostingClassifier")
                else "probability"
            ),
            "monotonicity_violation_rate": best_metrics.get("monotonicity_violation_rate", 0.0),
            "class_weight_setting": "None (preserves empirical probability calibration)",
            "brier_score": best_metrics["brier_score"],
        },
        "data_quality": {
            "raw_records": raw_count,
            "duplicates_removed": duplicates_removed,
            "clean_records": len(clean_df),
            "default_rate": round(float(y.mean()), 4),
            "missing_values_imputed": missing_summary,
            "outlier_diagnostics": outlier_report,
        },
    }

    full_metadata = {
        "version": version,
        "algorithm": best_algorithm,
        "dataset_version": dataset_version,
        "training_date": datetime.now(timezone.utc).isoformat(),
        "base_value": round(float(base_value), 6),
        "artifact_path": str(model_artifact_path),
        "anomaly_artifact_path": str(anomaly_artifact_path),
        "metrics": metrics_payload,
        "global_feature_importance": global_importance,
        "feature_baseline": feature_baseline,
        "documentation": documentation,
    }

    with open(metadata_path, "w", encoding="utf-8") as fp:
        json.dump(full_metadata, fp, indent=2)

    return full_metadata
