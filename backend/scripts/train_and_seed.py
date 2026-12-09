"""
Bootstrap script for CreditGuard AI:
1. Generates synthetic INR loan dataset (>= 1,000 clean records) with Indian names and consistency rules.
2. Trains & evaluates Logistic Regression, Random Forest, and Gradient Boosting.
3. Fits Isolation Forest anomaly detector & computes SHAP global importance.
4. Seeds default demo Admin & Analyst accounts, ModelVersion, LoanApplications,
   CreditPredictions (tagged is_seeded=True, Pending Human Review, with All-Other-Features SHAP row),
   RiskAssessments, AnomalyAlerts, ApplicationReviews, and initial AuditLogs.
"""

from datetime import datetime, timedelta, timezone
import argparse
import sys
from pathlib import Path

from sqlalchemy import text
import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.core.security import get_password_hash
from app.database.base import Base
from app.database.session import SessionLocal, engine
from app.ml.dataset_generator import (
    SYNTHETIC_MODEL_REG_TIMESTAMP,
    SYNTHETIC_REFERENCE_TIMESTAMP,
    generate_synthetic_dataset,
)

SYNTHETIC_RESCORE_TIMESTAMP = datetime(2026, 12, 7, 6, 30, 0, tzinfo=timezone.utc)  # 2026-12-07T12:00:00+05:30
from app.ml.pipeline import (
    ALL_FEATURES,
    FEATURE_DISPLAY_NAMES,
    _map_transformed_feature_to_base,
    run_training_pipeline,
)
from app.ml.predictor import (
    _build_feature_explanation,
    classify_risk_category,
    compute_single_row_shap_and_base,
    load_model_bundle,
)
from app.models import (
    AnomalyAlert,
    ApplicationReview,
    AssessmentReview,
    AuditLog,
    CreditPrediction,
    LoanApplication,
    ModelVersion,
    RiskAssessment,
    User,
)
from app.models.governance import (
    _PG_AUDIT_WRITE_ONCE_TRIGGER,
    _SQLITE_AUDIT_NO_DELETE_TRIGGER,
    _SQLITE_AUDIT_NO_UPDATE_TRIGGER,
)
from app.services.audit_service import log_audit_event
from app.services.risk_service import _compute_impact_and_matrix


def _next_model_and_dataset_version(db) -> tuple[str, str]:
    """Compute the next incremental semantic model & dataset version across DB & disk artifacts."""
    existing = [v[0] for v in db.query(ModelVersion.version).all()]
    disk_versions = [
        p.stem.replace("model_metadata_", "")
        for p in settings.model_artifacts_path.glob("model_metadata_v*.json")
    ]
    all_vers = set(existing) | set(disk_versions)
    if not all_vers:
        return "v1.0.0", "synthetic_credit_inr_v1.0"
    max_minor = 0
    for ver in all_vers:
        parts = ver.lstrip("v").split(".")
        if len(parts) >= 2 and parts[0] == "1" and parts[1].isdigit():
            max_minor = max(max_minor, int(parts[1]))
    nxt = max(1, max_minor + 1)
    return f"v1.{nxt}.0", f"synthetic_credit_inr_v1.{nxt}"


def seed_database(
    reset: bool = False,
    version: str | None = None,
    dataset_version: str | None = None,
    rescore_existing: bool = False,
    db_session_factory=None,
    db_engine=None,
):
    active_engine = db_engine or engine
    active_session_factory = db_session_factory or SessionLocal
    print("Ensuring database tables exist...")
    Base.metadata.create_all(bind=active_engine)

    db = active_session_factory()
    try:
        if reset:
            print(
                "[WARNING] --reset flag enabled: WIPING ALL synthetic/demo data "
                "(applications, predictions, reviews, risk assessments, anomalies, audit logs, and model registry) "
                "from the database before fresh re-seed!"
            )
            dialect_name = active_engine.dialect.name
            if dialect_name == "sqlite":
                db.execute(text("DROP TRIGGER IF EXISTS trg_audit_logs_no_delete"))
                db.execute(text("DROP TRIGGER IF EXISTS trg_audit_logs_write_once"))
            elif dialect_name == "postgresql":
                db.execute(text("DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs"))
            db.query(AuditLog).delete()
            db.query(AssessmentReview).delete()
            db.query(ApplicationReview).delete()
            db.query(AnomalyAlert).delete()
            db.query(RiskAssessment).delete()
            db.query(CreditPrediction).delete()
            db.query(LoanApplication).delete()
            db.query(ModelVersion).delete()
            db.flush()
            if dialect_name == "sqlite":
                db.execute(_SQLITE_AUDIT_NO_UPDATE_TRIGGER)
                db.execute(_SQLITE_AUDIT_NO_DELETE_TRIGGER)
            elif dialect_name == "postgresql":
                db.execute(_PG_AUDIT_WRITE_ONCE_TRIGGER)

        existing_count = db.query(LoanApplication).count()
        existing_seeded_preds = (
            db.query(CreditPrediction).filter(CreditPrediction.is_seeded.is_(True)).count()
        )
        if not reset and not rescore_existing and (existing_seeded_preds > 0 or existing_count >= 1000):
            print(
                f"Database already contains {existing_count} applications and {existing_seeded_preds} seeded predictions; "
                "skipping re-seed to preserve existing prediction IDs, model versions, and timestamps. "
                "(Pass --rescore to append new re-scored rows with a new model version, or --reset to wipe demo data.)"
            )
            return

        if version and dataset_version:
            target_version, target_dataset_version = version, dataset_version
        else:
            target_version, target_dataset_version = _next_model_and_dataset_version(db)

        print(f"Generating realistic INR synthetic dataset ({target_dataset_version})...")
        datasets_dir = settings.datasets_path
        generate_synthetic_dataset(n_records=1250, seed=42, output_dir=datasets_dir)

        print(f"Running ML training for {target_version} ({target_dataset_version})...")
        metadata = run_training_pipeline(
            version=target_version,
            dataset_version=target_dataset_version,
            n_records=1250,
            seed=42,
        )

        clean_df = pd.read_csv(datasets_dir / "synthetic_credit_applications_clean.csv")
        print(
            f"Training complete! {target_version} Best model: {metadata['algorithm']} | "
            f"ROC-AUC={metadata['metrics']['roc_auc']} | Recall={metadata['metrics']['recall']} | "
            f"Brier={metadata['metrics']['brier_score']} | BaseValue={metadata['base_value']}"
        )

        # 1. Seed Users
        admin_user = db.query(User).filter(User.username == "admin").first()
        if not admin_user:
            admin_user = User(
                username="admin",
                email="admin@creditguard.ai",
                full_name="Aarav Mehta (Risk Admin)",
                hashed_password=get_password_hash("Admin@1234"),
                role="admin",
                is_active=True,
            )
            db.add(admin_user)

        analyst_user = db.query(User).filter(User.username == "analyst").first()
        if not analyst_user:
            analyst_user = User(
                username="analyst",
                email="analyst@creditguard.ai",
                full_name="Priya Nair (Credit Analyst)",
                hashed_password=get_password_hash("Analyst@1234"),
                role="analyst",
                is_active=True,
            )
            db.add(analyst_user)
        db.flush()

        # 2. Register ModelVersion (reuse if resuming partial seed, else register chronologically BEFORE scoring)
        mv = db.query(ModelVersion).filter(ModelVersion.version == metadata["version"]).first()
        is_new_initial_mv = mv is None and existing_count == 0
        if not mv:
            db.query(ModelVersion).update({ModelVersion.is_active: False})
            reg_ts = SYNTHETIC_MODEL_REG_TIMESTAMP if existing_count == 0 else SYNTHETIC_RESCORE_TIMESTAMP
            mv = ModelVersion(
                version=metadata["version"],
                algorithm=metadata["algorithm"],
                dataset_version=metadata["dataset_version"],
                training_date=reg_ts,
                is_active=True,
                health_status="Healthy",
                metrics=metadata["metrics"],
                feature_baseline=metadata["feature_baseline"],
                global_feature_importance=metadata["global_feature_importance"],
                base_value=metadata.get("base_value"),
                artifact_path=metadata["artifact_path"],
                documentation=metadata["documentation"],
                created_at=reg_ts,
            )
            db.add(mv)
            db.flush()

        existing_count = db.query(LoanApplication).count()
        bundle = load_model_bundle(mv.version, mv.artifact_path)

        if existing_count >= 1000:
            print(f"Database already contains {existing_count} applications.")
            if rescore_existing:
                print(
                    f"Append-only re-scoring of existing portfolio under new active version {mv.version} "
                    "(preserving historical predictions and timestamps; Run by: system)..."
                )
                apps = (
                    db.query(LoanApplication)
                    .filter(~LoanApplication.applicant_id.startswith("SIM-"))
                    .order_by(LoanApplication.id.asc())
                    .all()
                )
                rescore_tag = f"Re-scored with {mv.version} on {SYNTHETIC_RESCORE_TIMESTAMP.strftime('%Y-%m-%d')} (synthetic)"
                for app_obj in apps:
                    row_rescore_ts = SYNTHETIC_RESCORE_TIMESTAMP + timedelta(seconds=(int(app_obj.id) * 17) % 300)
                    prev_pred = (
                        db.query(CreditPrediction)
                        .filter(
                            CreditPrediction.application_id == app_obj.id,
                            CreditPrediction.is_simulation.is_(False),
                        )
                        .order_by(CreditPrediction.id.desc())
                        .first()
                    )
                    rec = {f: getattr(app_obj, f) for f in ALL_FEATURES}
                    X_row_df = pd.DataFrame([rec])
                    prob = float(bundle.pipeline.predict_proba(X_row_df)[0, 1])
                    risk_cat = classify_risk_category(prob)
                    X_trans_row = bundle.preprocessor.transform(X_row_df)
                    shap_vals, base_val, output_scale, final_lo = compute_single_row_shap_and_base(bundle, X_trans_row)
                    rounded_base = round(base_val, 5)
                    agg = {f: 0.0 for f in ALL_FEATURES}
                    for j, fname in enumerate(bundle.transformed_feature_names):
                        base_feat = _map_transformed_feature_to_base(fname)
                        if base_feat in agg:
                            agg[base_feat] += float(shap_vals[j])
                    contribs = [
                        {
                            "feature": feat,
                            "display_name": FEATURE_DISPLAY_NAMES.get(feat, feat),
                            "feature_value": rec[feat],
                            "shap_value": round(s_val, 5),
                            "impact_direction": "increases_risk" if s_val >= 0 else "reduces_risk",
                            "explanation": _build_feature_explanation(
                                feat, FEATURE_DISPLAY_NAMES.get(feat, feat), rec[feat], s_val, output_scale=output_scale
                            ),
                        }
                        for feat, s_val in agg.items()
                    ]
                    contribs.sort(key=lambda c: abs(c["shap_value"]), reverse=True)
                    top_features = contribs[:7]
                    remainder = contribs[7:]
                    target_final = final_lo if output_scale == "log_odds" and final_lo is not None else prob
                    if remainder:
                        residual_val = round(target_final - rounded_base - sum(c["shap_value"] for c in top_features), 5)
                        rem_dir = "increases_risk" if residual_val >= 0 else "reduces_risk"
                        rem_verb = "increased" if residual_val >= 0 else "reduced"
                        rem_expl = (
                            f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
                            f"relative to the portfolio average by {abs(residual_val) * 100:.2f} percentage points (SHAP: {residual_val:+.4f})."
                            if output_scale == "probability"
                            else f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
                            f"relative to the portfolio average by {abs(residual_val):.4f} log-odds (SHAP: {residual_val:+.4f})."
                        )
                        top_features.append(
                            {
                                "feature": "__other_features__",
                                "display_name": f"All other features ({len(remainder)})",
                                "feature_value": f"{len(remainder)} features",
                                "shap_value": residual_val,
                                "impact_direction": rem_dir,
                                "explanation": rem_expl,
                            }
                        )
                    pred_obj = CreditPrediction(
                        application_id=app_obj.id,
                        model_version_id=mv.id,
                        rescored_from_id=prev_pred.id if prev_pred else None,
                        rescore_label=rescore_tag,
                        predicted_default_probability=round(prob, 5),
                        predicted_class=int(prob >= 0.50),
                        risk_category=risk_cat,
                        top_contributing_features=top_features,
                        base_value=rounded_base,
                        threshold_config={
                            "low_max": settings.RISK_THRESHOLD_LOW_MAX,
                            "medium_max": settings.RISK_THRESHOLD_MEDIUM_MAX,
                        },
                        status="success",
                        missing_inputs_count=0,
                        is_seeded=True,
                        is_simulation=False,
                        assessment_review_status="Pending Human Review",
                        predicted_by=None,
                        predicted_at=row_rescore_ts,
                        created_at=row_rescore_ts,
                    )
                    db.add(pred_obj)
                    db.flush()
                    matrix = _compute_impact_and_matrix(app_obj.loan_amount, prob, risk_cat)
                    db.add(
                        RiskAssessment(
                            application_id=app_obj.id,
                            prediction_id=pred_obj.id,
                            probability_score=pred_obj.predicted_default_probability,
                            potential_financial_impact=matrix["potential_financial_impact"],
                            impact_tier=matrix["impact_tier"],
                            risk_category=risk_cat,
                            matrix_quadrant=matrix["matrix_quadrant"],
                            recommended_action=matrix["recommended_action"],
                            assessed_by=None,
                            created_at=row_rescore_ts,
                        )
                    )
                log_audit_event(
                    db,
                    action="MODEL_VERSION_REGISTERED",
                    entity_type="model_version",
                    entity_id=mv.version,
                    user=admin_user,
                    username_override="system",
                    user_role_override="system",
                    model_version=mv.version,
                    updated_values={"dataset_version": mv.dataset_version, "rescored_count": len(apps)},
                    details=f"Registered model {mv.version} ({mv.dataset_version}) and re-scored {len(apps)} portfolio applications.",
                    timestamp=SYNTHETIC_RESCORE_TIMESTAMP,
                )
            db.commit()
            return

        if is_new_initial_mv:
            log_audit_event(
                db,
                action="MODEL_VERSION_REGISTERED",
                entity_type="model_version",
                entity_id=mv.version,
                user=admin_user,
                model_version=mv.version,
                updated_values={
                    "algorithm": mv.algorithm,
                    "roc_auc": metadata["metrics"]["roc_auc"],
                    "recall": metadata["metrics"]["recall"],
                    "brier_score": metadata["metrics"]["brier_score"],
                },
                details=f"Initial model {mv.version} ({mv.algorithm}) trained on {metadata['dataset_version']} and activated before portfolio scoring.",
                timestamp=SYNTHETIC_MODEL_REG_TIMESTAMP,
            )

        print(f"Seeding {len(clean_df)} synthetic INR loan applications with batch predictions, SHAP, and anomalies...")
        X_all = clean_df[ALL_FEATURES].copy()

        probs = bundle.pipeline.predict_proba(X_all)[:, 1]
        X_trans = bundle.preprocessor.transform(X_all)
        output_scale = "probability"

        anom_decisions = bundle.anomaly_pipeline.decision_function(X_all)
        anom_preds = bundle.anomaly_pipeline.predict(X_all)
        col_to_base = [
            _map_transformed_feature_to_base(fname) for fname in bundle.transformed_feature_names
        ]

        rng = np.random.default_rng(42)

        for idx, row in clean_df.iterrows():
            prob = float(probs[idx])
            risk_cat = classify_risk_category(prob)
            created_dt = datetime.fromisoformat(str(row["created_at"]))

            roll = float(rng.uniform(0, 1))
            applicant_code = str(row["applicant_id"])
            app_obj = (
                db.query(LoanApplication)
                .filter(LoanApplication.applicant_id == applicant_code)
                .first()
            )
            if app_obj is not None:
                existing_pred = (
                    db.query(CreditPrediction.id)
                    .filter(
                        CreditPrediction.application_id == app_obj.id,
                        CreditPrediction.is_simulation.is_(False),
                    )
                    .first()
                )
                if existing_pred is not None:
                    continue
            if roll < 0.16:
                status_val = "Pending Review"
            elif roll < 0.25:
                status_val = "Under Review"
            elif risk_cat == "Low":
                status_val = "Approved" if roll < 0.90 else "Rejected"
            elif risk_cat == "Medium":
                status_val = "Approved" if roll < 0.65 else "Rejected"
            else:
                status_val = "Rejected" if roll < 0.82 else "Approved"

            if app_obj is None:
                app_obj = LoanApplication(
                    applicant_id=applicant_code,
                    applicant_name=str(row["applicant_name"]),
                    age=int(row["age"]),
                    annual_income=float(row["annual_income"]),
                    employment_status=str(row["employment_status"]),
                    employment_duration=float(row["employment_duration"]),
                    loan_amount=float(row["loan_amount"]),
                    loan_purpose=str(row["loan_purpose"]),
                    existing_debt=float(row["existing_debt"]),
                    credit_history_length=float(row["credit_history_length"]),
                    previous_defaults=int(row["previous_defaults"]),
                    existing_loans_count=int(row["existing_loans_count"]),
                    debt_to_income_ratio=float(row["debt_to_income_ratio"]),
                    credit_score=int(row["credit_score"]),
                    region=str(row["region"]),
                    application_status=status_val,
                    actual_default_label=int(row["default_label"]),
                    is_synthetic=True,
                    created_by=analyst_user.id,
                    created_at=created_dt,
                )
                db.add(app_obj)
                db.flush()

            row_shap, base_val, output_scale, final_lo = compute_single_row_shap_and_base(bundle, X_trans[idx : idx + 1])
            rounded_base = round(base_val, 5)
            agg = {f: 0.0 for f in ALL_FEATURES}
            for j, base_feat in enumerate(col_to_base):
                if base_feat in agg:
                    agg[base_feat] += float(row_shap[j])

            contribs = []
            for feat, s_val in agg.items():
                val = row[feat]
                clean_val = float(val) if isinstance(val, (int, float, np.integer, np.floating)) else str(val)
                display = FEATURE_DISPLAY_NAMES.get(feat, feat)
                contribs.append(
                    {
                        "feature": feat,
                        "display_name": display,
                        "feature_value": clean_val,
                        "shap_value": round(s_val, 5),
                        "impact_direction": "increases_risk" if s_val >= 0 else "reduces_risk",
                        "explanation": _build_feature_explanation(
                            feat, display, clean_val, s_val, output_scale=output_scale
                        ),
                    }
                )
            contribs.sort(key=lambda c: abs(c["shap_value"]), reverse=True)

            top_n = 7
            top_features = contribs[:top_n]
            remainder = contribs[top_n:]
            target_final = final_lo if output_scale == "log_odds" and final_lo is not None else prob
            if remainder:
                residual_val = round(target_final - rounded_base - sum(c["shap_value"] for c in top_features), 5)
                rem_dir = "increases_risk" if residual_val >= 0 else "reduces_risk"
                rem_verb = "increased" if residual_val >= 0 else "reduced"
                rem_expl = (
                    f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
                    f"relative to the portfolio average by {abs(residual_val) * 100:.2f} percentage points (SHAP: {residual_val:+.4f})."
                    if output_scale == "probability"
                    else f"All other features ({len(remainder)}) net {rem_verb} predicted default risk "
                    f"relative to the portfolio average by {abs(residual_val):.4f} log-odds (SHAP: {residual_val:+.4f})."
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

            pred_offset_sec = 45 + ((int(idx) * 97) % 315)
            pred_ts = created_dt + timedelta(seconds=pred_offset_sec)
            pred_obj = CreditPrediction(
                application_id=app_obj.id,
                model_version_id=mv.id,
                rescore_label=f"Re-scored with {mv.version} (synthetic)",
                predicted_default_probability=round(prob, 5),
                predicted_class=int(prob >= 0.50),
                risk_category=risk_cat,
                top_contributing_features=top_features,
                base_value=rounded_base,
                threshold_config={
                    "low_max": settings.RISK_THRESHOLD_LOW_MAX,
                    "medium_max": settings.RISK_THRESHOLD_MEDIUM_MAX,
                },
                status="success",
                missing_inputs_count=0,
                is_seeded=True,
                is_simulation=False,
                assessment_review_status="Pending Human Review",
                predicted_by=None,
                predicted_at=pred_ts,
                created_at=pred_ts,
            )
            db.add(pred_obj)
            db.flush()

            matrix = _compute_impact_and_matrix(app_obj.loan_amount, prob, risk_cat)
            db.add(
                RiskAssessment(
                    application_id=app_obj.id,
                    prediction_id=pred_obj.id,
                    probability_score=pred_obj.predicted_default_probability,
                    potential_financial_impact=matrix["potential_financial_impact"],
                    impact_tier=matrix["impact_tier"],
                    risk_category=risk_cat,
                    matrix_quadrant=matrix["matrix_quadrant"],
                    recommended_action=matrix["recommended_action"],
                    assessed_by=analyst_user.id,
                    created_at=created_dt + timedelta(seconds=pred_offset_sec + 15),
                )
            )

            if status_val in ("Approved", "Rejected"):
                db.add(
                    ApplicationReview(
                        application_id=app_obj.id,
                        reviewer_id=analyst_user.id,
                        previous_status="Pending Review",
                        new_status=status_val,
                        decision_rationale=f"Synthetic historical application review ({risk_cat} model risk tier).",
                        override_model_risk=(risk_cat == "High" and status_val == "Approved"),
                        reviewed_at=created_dt + timedelta(hours=6),
                    )
                )

            reasons = []
            norm_score = float(np.clip(0.5 - float(anom_decisions[idx]) * 1.6, 0.0, 1.0))
            if int(anom_preds[idx]) == -1:
                reasons.append(
                    f"Isolation Forest flagged multidimensional feature combination (score={norm_score:.2f})."
                )
            lti = app_obj.loan_amount / max(app_obj.annual_income, 1.0)
            if lti > 1.8:
                reasons.append(f"Unusually high loan-to-income ratio ({lti:.2f}x annual income).")
                norm_score = max(norm_score, 0.72)
            if app_obj.employment_status == "Unemployed" and app_obj.employment_duration > 3.0:
                reasons.append(
                    f"Inconsistent employment data: Unemployed with {app_obj.employment_duration:.1f} yrs duration."
                )
                norm_score = max(norm_score, 0.78)
            if app_obj.existing_debt > app_obj.annual_income * 2.0 or app_obj.debt_to_income_ratio > 1.05:
                reasons.append(
                    f"Extreme leverage profile (DTI={app_obj.debt_to_income_ratio:.2f})."
                )
                norm_score = max(norm_score, 0.74)

            if reasons:
                anom_status_roll = float(rng.uniform(0, 1))
                if anom_status_roll < 0.55:
                    rev_st = "Open"
                elif anom_status_roll < 0.75:
                    rev_st = "Under Review"
                elif anom_status_roll < 0.90:
                    rev_st = "Resolved"
                else:
                    rev_st = "False Positive"

                db.add(
                    AnomalyAlert(
                        application_id=app_obj.id,
                        anomaly_score=round(norm_score, 4),
                        is_potential_anomaly=True,
                        detection_method="IsolationForest+Statistical+RuleChecks",
                        flag_reasons=reasons,
                        review_status=rev_st,
                        reviewed_by=admin_user.id if rev_st != "Open" else None,
                        reviewed_at=(created_dt + timedelta(days=1)) if rev_st != "Open" else None,
                        detected_at=created_dt + timedelta(minutes=5),
                    )
                )

        existing_batch_audit = (
            db.query(AuditLog.id)
            .filter(
                AuditLog.action == "SYNTHETIC_PORTFOLIO_SEEDED",
                AuditLog.entity_id == "BATCH-1250",
            )
            .first()
        )
        if existing_batch_audit is None:
            log_audit_event(
                db,
                action="SYNTHETIC_PORTFOLIO_SEEDED",
                entity_type="loan_application",
                entity_id="BATCH-1250",
                user=admin_user,
                model_version=mv.version,
                updated_values={"records_seeded": len(clean_df)},
                details=f"Seeded {len(clean_df)} synthetic INR loan applications with initial ML predictions and anomaly screening.",
                timestamp=SYNTHETIC_REFERENCE_TIMESTAMP,
            )

        db.commit()
        pred_ids = [r[0] for r in db.query(CreditPrediction.id).all()]
        valid_pred_refs = (
            {str(pid) for pid in pred_ids}
            | {f"SIM-{pid}" for pid in pred_ids}
            | {f"ASM-{pid}" for pid in pred_ids}
            | {"SIM-LIVE"}
        )
        orphan_refs = [
            log.entity_id
            for log in db.query(AuditLog)
            .filter(AuditLog.entity_type == "credit_prediction")
            .all()
            if log.entity_id and str(log.entity_id) not in valid_pred_refs
        ]
        if orphan_refs:
            raise RuntimeError(f"AuditLog integrity error: orphaned credit_prediction refs found: {orphan_refs}")
        print(f"Database seeding completed successfully! Verified 0 orphaned credit_prediction audit_logs references.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train ML models and seed CreditGuard AI database.")
    parser.add_argument("--reset", action="store_true", help="Clear existing database records and re-seed from scratch.")
    parser.add_argument("--version", type=str, default=None, help="Explicit model version tag (e.g. v1.1.0).")
    parser.add_argument("--dataset-version", type=str, default=None, help="Explicit dataset version tag.")
    parser.add_argument("--rescore", action="store_true", help="Explicitly register a new version and append re-scored prediction rows (leaving historical rows intact).")
    parser.add_argument("--no-rescore", action="store_true", help="Deprecated no-op; re-scoring is already opt-in.")
    args = parser.parse_args()
    seed_database(
        reset=args.reset,
        version=args.version,
        dataset_version=args.dataset_version,
        rescore_existing=bool(args.rescore and not args.no_rescore),
    )
