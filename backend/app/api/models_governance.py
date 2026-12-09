from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import require_admin, require_analyst_or_admin
from app.database.session import get_db
from app.ml.pipeline import NUMERIC_FEATURES
from app.ml.predictor import compute_data_drift
from app.models.loan_application import LoanApplication
from app.models.prediction import CreditPrediction, ModelVersion
from app.models.user import User
from app.schemas.governance import ModelDriftResponse, ModelVersionResponse
from app.services.audit_service import log_audit_event
from app.services.risk_service import get_active_model_version

router = APIRouter(prefix="/models", tags=["Model Governance & Monitoring"])


@router.get("", response_model=List[ModelVersionResponse])
def list_model_versions(
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """List all registered ML model versions, metrics, and governance documentation."""
    return db.query(ModelVersion).order_by(ModelVersion.training_date.desc()).all()


@router.post("/{version}/activate", response_model=ModelVersionResponse)
def activate_model_version(
    version: str,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Activate a specific registered model version (Admin only)."""
    target = db.query(ModelVersion).filter(ModelVersion.version == version).first()
    if not target:
        raise HTTPException(status_code=404, detail=f"Model version '{version}' not found.")

    prev_active = get_active_model_version(db)
    prev_version = prev_active.version if prev_active else None

    db.query(ModelVersion).update({ModelVersion.is_active: False})
    target.is_active = True

    log_audit_event(
        db,
        action="MODEL_VERSION_ACTIVATED",
        entity_type="model_version",
        entity_id=target.version,
        user=admin_user,
        model_version=target.version,
        previous_values={"active_version": prev_version},
        updated_values={"active_version": target.version},
        ip_address=request.client.host if request.client else None,
        details=f"Admin '{admin_user.username}' activated model version {target.version}.",
    )
    db.commit()
    db.refresh(target)
    return target


@router.get("/performance")
def get_model_performance(
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """
    Return offline evaluation metrics, algorithm comparison, runtime prediction
    telemetry, and model governance disclosures.
    """
    active = get_active_model_version(db)
    if not active:
        raise HTTPException(status_code=404, detail="No active model version registered.")

    total_preds = (
        db.query(CreditPrediction)
        .filter(CreditPrediction.model_version_id == active.id)
        .count()
    )
    failed_preds = (
        db.query(CreditPrediction)
        .filter(
            CreditPrediction.model_version_id == active.id,
            CreditPrediction.status == "failed",
        )
        .count()
    )
    missing_inputs_total = (
        db.query(func.coalesce(func.sum(CreditPrediction.missing_inputs_count), 0))
        .filter(CreditPrediction.model_version_id == active.id)
        .scalar()
    )
    verified_outcomes_count = (
        db.query(LoanApplication)
        .filter(LoanApplication.actual_default_label.isnot(None), LoanApplication.is_synthetic.is_(False))
        .count()
    )

    all_versions = db.query(ModelVersion).order_by(ModelVersion.training_date.desc()).all()

    return {
        "active_model": {
            "version": active.version,
            "algorithm": active.algorithm,
            "dataset_version": active.dataset_version,
            "training_date": active.training_date,
            "health_status": active.health_status,
            "metrics": active.metrics,
            "global_feature_importance": active.global_feature_importance,
            "documentation": active.documentation,
        },
        "runtime_monitoring": {
            "prediction_count": total_preds,
            "prediction_failures": failed_preds,
            "missing_input_values_observed": int(missing_inputs_total or 0),
            "verified_live_outcomes": verified_outcomes_count,
            "live_accuracy_available": verified_outcomes_count >= 30,
            "live_accuracy_notice": (
                "Live production accuracy is not reported because verified post-origination "
                "default outcomes are unavailable. Displayed metrics reflect held-out synthetic validation."
            ),
        },
        "version_history": [
            {
                "version": mv.version,
                "algorithm": mv.algorithm,
                "dataset_version": mv.dataset_version,
                "training_date": mv.training_date,
                "is_active": mv.is_active,
                "health_status": mv.health_status,
                "roc_auc": mv.metrics.get("roc_auc"),
                "recall": mv.metrics.get("recall"),
                "accuracy": mv.metrics.get("accuracy"),
            }
            for mv in all_versions
        ],
    }


@router.get("/drift", response_model=ModelDriftResponse)
def get_model_drift(
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Compare recent application feature distributions against the training baseline using PSI and KS tests."""
    active = get_active_model_version(db)
    if not active:
        raise HTTPException(status_code=404, detail="No active model version registered.")

    recent_apps = (
        db.query(LoanApplication)
        .order_by(LoanApplication.created_at.desc())
        .limit(500)
        .all()
    )
    records = [
        {col: getattr(app, col) for col in NUMERIC_FEATURES}
        for app in recent_apps
    ]
    incoming_df = pd.DataFrame(records)
    overall_status, feature_results = compute_data_drift(active.feature_baseline, incoming_df)

    # Reflect drift health onto model health_status if Alert
    if overall_status == "Drift Alert" and active.health_status != "Drift Alert":
        active.health_status = "Drift Alert"
        db.commit()
    elif overall_status == "Warning" and active.health_status == "Healthy":
        active.health_status = "Warning"
        db.commit()

    return ModelDriftResponse(
        model_version=active.version,
        sample_size=len(incoming_df),
        overall_drift_status=overall_status,
        psi_thresholds={
            "warning": settings.DRIFT_PSI_WARNING,
            "alert": settings.DRIFT_PSI_ALERT,
        },
        features=feature_results,
    )
