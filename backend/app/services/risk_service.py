from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.ml.predictor import evaluate_application_anomaly, predict_credit_risk_with_shap
from app.models.governance import AnomalyAlert
from app.models.loan_application import LoanApplication
from app.models.prediction import CreditPrediction, ModelVersion, RiskAssessment
from app.models.user import User


def get_active_model_version(db: Session) -> Optional[ModelVersion]:
    return (
        db.query(ModelVersion)
        .filter(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.training_date.desc(), ModelVersion.id.desc())
        .first()
    )


def _compute_impact_and_matrix(loan_amount: float, probability: float, risk_category: str) -> dict:
    # Illustrative Loss Given Default (LGD) proxy of 45% for INR exposure sizing
    potential_impact = round(loan_amount * 0.45, 2)
    if potential_impact >= 500000:
        impact_tier = "Critical"
    elif potential_impact >= 250000:
        impact_tier = "High"
    elif potential_impact >= 100000:
        impact_tier = "Medium"
    else:
        impact_tier = "Low"

    if risk_category == "High" and impact_tier in ("High", "Critical"):
        quadrant = "High Probability / High Impact"
        action = "Senior Credit Committee Review"
    elif risk_category == "High":
        quadrant = "High Probability / Moderate Impact"
        action = "Enhanced Due Diligence"
    elif impact_tier in ("High", "Critical"):
        quadrant = "Moderate-Low Probability / High Impact"
        action = "Collateral & Income Verification"
    else:
        quadrant = "Low-Moderate Probability / Lower Impact"
        action = "Standard Analyst Review"

    return {
        "potential_financial_impact": potential_impact,
        "impact_tier": impact_tier,
        "matrix_quadrant": quadrant,
        "recommended_action": action,
    }


def run_and_store_prediction(
    db: Session,
    application: LoanApplication,
    model_version: ModelVersion,
    user: Optional[User] = None,
    run_anomaly_check: bool = True,
    is_seeded: bool = False,
    is_simulation: bool = False,
    rescored_from_id: Optional[int] = None,
    rescore_label: Optional[str] = None,
) -> CreditPrediction:
    """Execute credit default prediction + SHAP + optional anomaly check and persist records."""
    record = {
        "age": application.age,
        "annual_income": application.annual_income,
        "employment_status": application.employment_status,
        "employment_duration": application.employment_duration,
        "loan_amount": application.loan_amount,
        "loan_purpose": application.loan_purpose,
        "existing_debt": application.existing_debt,
        "credit_history_length": application.credit_history_length,
        "previous_defaults": application.previous_defaults,
        "existing_loans_count": application.existing_loans_count,
        "debt_to_income_ratio": application.debt_to_income_ratio,
        "credit_score": application.credit_score,
        "region": application.region,
    }

    try:
        result = predict_credit_risk_with_shap(
            record=record,
            model_version=model_version.version,
            artifact_path=model_version.artifact_path,
        )
        now_ts = datetime.now(timezone.utc)
        pred = CreditPrediction(
            application_id=application.id,
            model_version_id=model_version.id,
            predicted_default_probability=result["predicted_default_probability"],
            predicted_class=result["predicted_class"],
            risk_category=result["risk_category"],
            top_contributing_features=result["top_contributing_features"],
            base_value=result["base_value"],
            threshold_config=result["threshold_config"],
            status="success",
            missing_inputs_count=result["missing_inputs_count"],
            is_seeded=is_seeded,
            is_simulation=is_simulation,
            rescored_from_id=rescored_from_id,
            rescore_label=rescore_label,
            assessment_review_status="N/A - Simulation" if is_simulation else "Pending Human Review",
            predicted_by=user.id if user else None,
            predicted_at=now_ts,
            created_at=now_ts,
        )
        db.add(pred)
        db.flush()

        if not is_simulation:
            matrix = _compute_impact_and_matrix(
                loan_amount=application.loan_amount,
                probability=pred.predicted_default_probability,
                risk_category=pred.risk_category,
            )
            assessment = RiskAssessment(
                application_id=application.id,
                prediction_id=pred.id,
                probability_score=pred.predicted_default_probability,
                potential_financial_impact=matrix["potential_financial_impact"],
                impact_tier=matrix["impact_tier"],
                risk_category=pred.risk_category,
                matrix_quadrant=matrix["matrix_quadrant"],
                recommended_action=matrix["recommended_action"],
                assessed_by=user.id if user else None,
            )
            db.add(assessment)

        if run_anomaly_check and not is_simulation:
            dup_count = (
                db.query(LoanApplication)
                .filter(
                    LoanApplication.applicant_name == application.applicant_name,
                    LoanApplication.id != application.id,
                )
                .count()
            )
            anom = evaluate_application_anomaly(
                record=record,
                model_version=model_version.version,
                artifact_path=model_version.artifact_path,
                duplicate_name_count=dup_count,
            )
            if anom["is_potential_anomaly"]:
                existing_open = (
                    db.query(AnomalyAlert)
                    .filter(
                        AnomalyAlert.application_id == application.id,
                        AnomalyAlert.review_status.in_(["Open", "Under Review"]),
                    )
                    .first()
                )
                if not existing_open:
                    alert = AnomalyAlert(
                        application_id=application.id,
                        anomaly_score=anom["anomaly_score"],
                        is_potential_anomaly=True,
                        detection_method=anom["detection_method"],
                        flag_reasons=anom["flag_reasons"],
                        review_status="Open",
                    )
                    db.add(alert)

        return pred

    except Exception as exc:
        fail_ts = datetime.now(timezone.utc)
        failed_pred = CreditPrediction(
            application_id=application.id,
            model_version_id=model_version.id,
            predicted_default_probability=0.0,
            predicted_class=0,
            risk_category="Medium",
            top_contributing_features=[],
            threshold_config={},
            status="failed",
            error_message=str(exc),
            missing_inputs_count=0,
            predicted_by=user.id if user else None,
            predicted_at=fail_ts,
            created_at=fail_ts,
        )
        db.add(failed_pred)
        db.flush()
        raise


def rescore_portfolio_predictions(
    db: Session,
    model_version: ModelVersion,
    user: Optional[User] = None,
    is_seeded: bool = False,
    rescore_label: Optional[str] = None,
) -> int:
    """
    Append-only portfolio re-scoring: creates NEW CreditPrediction rows linked via
    rescored_from_id without modifying or deleting any historical prediction rows.
    """
    apps = (
        db.query(LoanApplication)
        .filter(~LoanApplication.applicant_id.startswith("SIM-"))
        .order_by(LoanApplication.id.asc())
        .all()
    )
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    label = rescore_label or f"Re-scored with {model_version.version} on {now_str} (synthetic)"
    count = 0
    for app_obj in apps:
        prev_pred = (
            db.query(CreditPrediction)
            .filter(
                CreditPrediction.application_id == app_obj.id,
                CreditPrediction.status == "success",
                CreditPrediction.is_simulation.is_(False),
            )
            .order_by(CreditPrediction.id.desc())
            .first()
        )
        run_and_store_prediction(
            db,
            app_obj,
            model_version,
            user=user,
            run_anomaly_check=False,
            is_seeded=is_seeded,
            is_simulation=False,
            rescored_from_id=prev_pred.id if prev_pred else None,
            rescore_label=label,
        )
        count += 1
    return count
