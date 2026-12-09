from datetime import datetime, time, timezone
import math
from typing import Optional
import uuid
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import require_admin, require_analyst_or_admin
from app.database.session import get_db
from app.ml.dataset_generator import compute_dti_ratio
from app.ml.predictor import predict_credit_risk_with_shap
from app.models.loan_application import LoanApplication
from app.models.prediction import AssessmentReview, CreditPrediction, ModelVersion, RiskAssessment
from app.models.user import User
from app.schemas.prediction import (
    AssessmentReviewRequest,
    CreditPredictionResponse,
    IndividualPdfExportRequest,
    PaginatedPredictionsResponse,
    PredictionRequest,
)
from app.services.audit_service import log_audit_event
from app.services.report_service import generate_individual_assessment_pdf
from app.services.risk_service import (
    get_active_model_version,
    rescore_portfolio_predictions,
    run_and_store_prediction,
)

router = APIRouter(prefix="/predictions", tags=["Credit Risk Predictions"])


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure SQLite naive datetimes are explicitly marked UTC before JSON serialization."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_optional_date(val: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        if end_of_day and len(val) == 10:
            return datetime.combine(dt.date(), time(23, 59, 59, 999999))
        return dt
    except ValueError:
        return None


def _build_applicant_profile(app_obj: LoanApplication) -> dict:
    return {
        "id": app_obj.id,
        "applicant_id": app_obj.applicant_id,
        "applicant_name": app_obj.applicant_name,
        "age": app_obj.age,
        "annual_income": app_obj.annual_income,
        "employment_status": app_obj.employment_status,
        "employment_duration": app_obj.employment_duration,
        "loan_amount": app_obj.loan_amount,
        "loan_purpose": app_obj.loan_purpose,
        "existing_debt": app_obj.existing_debt,
        "credit_history_length": app_obj.credit_history_length,
        "previous_defaults": app_obj.previous_defaults,
        "existing_loans_count": app_obj.existing_loans_count,
        "debt_to_income_ratio": app_obj.debt_to_income_ratio,
        "credit_score": app_obj.credit_score,
        "region": app_obj.region,
        "application_status": app_obj.application_status,
    }


def _to_prediction_response(db: Session, pred: CreditPrediction) -> CreditPredictionResponse:
    app_obj = db.query(LoanApplication).filter(LoanApplication.id == pred.application_id).first()
    ra = (
        db.query(RiskAssessment)
        .filter(RiskAssessment.prediction_id == pred.id)
        .order_by(RiskAssessment.id.desc())
        .first()
    )
    algo = pred.model_version.algorithm if pred.model_version else "LogisticRegression"
    scale = (
        "log_odds"
        if algo in ("LogisticRegression", "GradientBoostingClassifier", "HistGradientBoostingClassifier")
        else "probability"
    )
    eff_base = (
        pred.base_value
        if pred.base_value is not None
        else (pred.model_version.base_value if pred.model_version else None)
    )
    contribs = pred.top_contributing_features or []
    total_adj = (
        round(sum(float(c.get("shap_value", 0.0)) for c in contribs), 5)
        if eff_base is not None
        else None
    )
    if eff_base is not None and scale == "log_odds":
        base_prob = round(1.0 / (1.0 + math.exp(-eff_base)), 5)
        final_lo = round(eff_base + (total_adj or 0.0), 5)
    elif eff_base is not None:
        base_prob = round(eff_base, 5)
        final_lo = None
    else:
        base_prob = None
        final_lo = None
    run_by = (
        "system"
        if (pred.is_seeded or pred.predictor is None)
        else pred.predictor.username
    )
    run_by_id = None if pred.is_seeded else pred.predicted_by
    latest_review = (
        db.query(AssessmentReview)
        .filter(AssessmentReview.prediction_id == pred.id)
        .order_by(AssessmentReview.id.desc())
        .first()
    )
    if pred.is_simulation:
        review_status = "N/A - Simulation"
        rev_decision = None
        final_tier = None
        reason_cat = None
        rev_comment = None
        rev_by_id = None
        rev_by = None
        rev_at = None
    elif latest_review is not None:
        review_status = latest_review.review_status
        rev_decision = latest_review.decision
        final_tier = latest_review.final_risk_tier or pred.risk_category
        reason_cat = latest_review.override_reason_category
        rev_comment = latest_review.review_comment
        rev_by_id = latest_review.reviewed_by
        rev_by = latest_review.reviewer.username if latest_review.reviewer else None
        rev_at = _as_utc(latest_review.reviewed_at)
    else:
        review_status = pred.assessment_review_status or "Pending Human Review"
        rev_decision = "Agree" if review_status == "Reviewed-Agreed" else ("Override" if review_status == "Reviewed-Overridden" else None)
        final_tier = pred.risk_category if review_status == "Reviewed-Agreed" else None
        reason_cat = None
        rev_comment = pred.review_comment
        rev_by_id = pred.reviewed_by
        rev_by = pred.reviewer.username if pred.reviewer else None
        rev_at = _as_utc(pred.reviewed_at)

    app_status = (
        "N/A - Simulation"
        if pred.is_simulation
        else ((app_obj.application_status if app_obj and app_obj.application_status else None) or "Pending Review")
    )
    assessment_id = (
        f"SIM-{pred.id}"
        if pred.is_simulation
        else (f"ASM-{ra.id}" if ra else f"ASM-P{pred.id}")
    )
    return CreditPredictionResponse(
        id=pred.id,
        assessment_id=assessment_id,
        application_id=pred.application_id,
        applicant_id=app_obj.applicant_id if app_obj else ("SIM-LIVE" if pred.is_simulation else None),
        applicant_name=app_obj.applicant_name if app_obj else None,
        application_status=app_status,
        assessment_review_status=review_status,
        human_review_status=review_status,
        review_decision=rev_decision,
        final_risk_tier=final_tier,
        override_reason_category=reason_cat,
        review_comment=rev_comment,
        reviewer_id=rev_by_id,
        reviewed_by_username=rev_by,
        reviewed_at=rev_at,
        run_by_id=run_by_id,
        run_by_username=run_by,
        is_seeded=bool(pred.is_seeded),
        is_simulation=bool(pred.is_simulation),
        rescored_from_id=pred.rescored_from_id,
        rescore_label=pred.rescore_label,
        model_version=pred.model_version.version if pred.model_version else "unknown",
        predicted_default_probability=pred.predicted_default_probability,
        predicted_class=pred.predicted_class,
        risk_category=pred.risk_category,
        top_contributing_features=contribs,
        base_value=eff_base,
        baseline_probability=base_prob,
        final_log_odds=final_lo,
        shap_output_scale=scale,
        total_shap_adjustment=total_adj,
        threshold_config=pred.threshold_config
        or {
            "low_max": settings.RISK_THRESHOLD_LOW_MAX,
            "medium_max": settings.RISK_THRESHOLD_MEDIUM_MAX,
        },
        applicant_profile=_build_applicant_profile(app_obj) if app_obj else None,
        status=pred.status,
        predicted_at=_as_utc(pred.predicted_at) or datetime.now(timezone.utc),
        created_at=_as_utc(pred.created_at) or _as_utc(pred.predicted_at) or datetime.now(timezone.utc),
    )


@router.post("", response_model=CreditPredictionResponse)
def generate_prediction(
    payload: PredictionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """
    Generate a credit default risk prediction with SHAP explainability.
    Accepts either an existing application_id or full applicant financial attributes.
    """
    active_model = get_active_model_version(db)
    if not active_model:
        raise HTTPException(
            status_code=503,
            detail="No active ML model version is registered. Run the training pipeline first.",
        )

    if payload.application_id is not None:
        app_obj = db.query(LoanApplication).filter(LoanApplication.id == payload.application_id).first()
        if not app_obj:
            raise HTTPException(status_code=404, detail="Loan application not found.")
        pred = run_and_store_prediction(
            db,
            app_obj,
            active_model,
            user=current_user,
            is_seeded=False,
            is_simulation=payload.is_simulation,
        )
        log_audit_event(
            db,
            action="RISK_PREDICTION_GENERATED",
            entity_type="credit_prediction",
            entity_id=str(pred.id),
            user=current_user,
            application_id=app_obj.id,
            model_version=active_model.version,
            updated_values={
                "predicted_default_probability": pred.predicted_default_probability,
                "risk_category": pred.risk_category,
                "assessment_review_status": pred.assessment_review_status,
            },
            ip_address=request.client.host if request.client else None,
            details=f"On-demand risk assessment for {app_obj.applicant_id}: {pred.risk_category} ({pred.predicted_default_probability:.2%}).",
        )
        db.commit()
        db.refresh(pred)
        return _to_prediction_response(db, pred)

    required_fields = [
        "age",
        "annual_income",
        "employment_status",
        "employment_duration",
        "loan_amount",
        "loan_purpose",
        "existing_debt",
        "credit_history_length",
        "previous_defaults",
        "existing_loans_count",
        "credit_score",
    ]
    missing = [f for f in required_fields if getattr(payload, f) is None]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Provide either application_id or all required applicant fields. Missing: {', '.join(missing)}",
        )

    # Derive DTI consistently on the backend using the canonical formula
    derived_dti = compute_dti_ratio(
        existing_debt=payload.existing_debt,
        loan_amount=payload.loan_amount,
        annual_income=payload.annual_income,
    )

    record = {
        "age": payload.age,
        "annual_income": payload.annual_income,
        "employment_status": payload.employment_status,
        "employment_duration": payload.employment_duration,
        "loan_amount": payload.loan_amount,
        "loan_purpose": payload.loan_purpose,
        "existing_debt": payload.existing_debt,
        "credit_history_length": payload.credit_history_length,
        "previous_defaults": payload.previous_defaults,
        "existing_loans_count": payload.existing_loans_count,
        "debt_to_income_ratio": derived_dti,
        "credit_score": payload.credit_score,
        "region": payload.region or "Central",
    }

    if payload.persist:
        app_obj = LoanApplication(
            applicant_id=f"SIM-{uuid.uuid4().hex[:6].upper()}",
            applicant_name=payload.applicant_name or "What-If Simulation",
            application_status="N/A - Simulation",
            is_synthetic=True,
            created_by=current_user.id,
            **record,
        )
        db.add(app_obj)
        db.flush()
        pred = run_and_store_prediction(
            db,
            app_obj,
            active_model,
            user=current_user,
            run_anomaly_check=False,
            is_seeded=False,
            is_simulation=True,
        )
        log_audit_event(
            db,
            action="WHAT_IF_SIMULATION_EVALUATED",
            entity_type="credit_prediction",
            entity_id=f"SIM-{pred.id}",
            user=current_user,
            application_id=app_obj.id,
            model_version=active_model.version,
            updated_values={
                "predicted_default_probability": pred.predicted_default_probability,
                "risk_category": pred.risk_category,
                "is_simulation": True,
                "persisted_record": True,
                "derived_dti": derived_dti,
            },
            ip_address=request.client.host if request.client else None,
            details=f"What-If simulation stored as {app_obj.applicant_id} (excluded from portfolio analytics and review queues).",
        )
        db.commit()
        db.refresh(pred)
        return _to_prediction_response(db, pred)

    result = predict_credit_risk_with_shap(
        record=record,
        model_version=active_model.version,
        artifact_path=active_model.artifact_path,
    )
    sim_assessment_id = f"SIM-{datetime.now(timezone.utc).strftime('%H%M%S%f')[:9]}"
    log_audit_event(
        db,
        action="WHAT_IF_SIMULATION_EVALUATED",
        entity_type="what_if_simulation",
        entity_id=sim_assessment_id,
        user=current_user,
        model_version=active_model.version,
        updated_values={
            "predicted_default_probability": result["predicted_default_probability"],
            "risk_category": result["risk_category"],
            "is_simulation": True,
            "persisted_record": False,
            "derived_dti": derived_dti,
        },
        ip_address=request.client.host if request.client else None,
        details=f"Lightweight audit log for What-If simulation '{payload.applicant_name or 'What-If'}' -> {result['risk_category']} ({result['predicted_default_probability']:.2%}).",
    )
    db.commit()
    sim_now = datetime.now(timezone.utc)
    return CreditPredictionResponse(
        id=0,
        assessment_id=sim_assessment_id,
        application_id=0,
        applicant_id="SIM-LIVE",
        applicant_name=payload.applicant_name or "What-If Simulation",
        application_status="N/A - Simulation",
        assessment_review_status="N/A - Simulation",
        human_review_status="N/A - Simulation",
        run_by_username=current_user.username,
        is_seeded=False,
        is_simulation=True,
        model_version=active_model.version,
        predicted_default_probability=result["predicted_default_probability"],
        predicted_class=result["predicted_class"],
        risk_category=result["risk_category"],
        top_contributing_features=result["top_contributing_features"],
        base_value=result["base_value"],
        baseline_probability=result.get("baseline_probability"),
        final_log_odds=result.get("final_log_odds"),
        shap_output_scale=result["shap_output_scale"],
        total_shap_adjustment=result["total_shap_adjustment"],
        threshold_config=result["threshold_config"],
        applicant_profile={
            "applicant_id": "SIM-LIVE",
            "applicant_name": payload.applicant_name or "What-If Simulation",
            "application_status": "N/A - Simulation",
            **record,
        },
        status="success",
        predicted_at=sim_now,
        created_at=sim_now,
    )


@router.put("/{prediction_id}/review", response_model=CreditPredictionResponse)
def review_assessment(
    prediction_id: int,
    payload: AssessmentReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """
    Append an independent human review decision (Agree / Override) to append-only
    assessment_reviews without mutating credit_predictions. Enforces self-review separation
    when BLOCK_SELF_REVIEW is enabled and logs previous + updated values to audit_logs.
    """
    pred = db.query(CreditPrediction).filter(CreditPrediction.id == prediction_id).first()
    if not pred:
        raise HTTPException(status_code=404, detail="Prediction assessment not found.")
    if pred.is_simulation:
        raise HTTPException(status_code=400, detail="Simulated predictions are not reviewable.")
    if settings.BLOCK_SELF_REVIEW and pred.predicted_by is not None and pred.predicted_by == current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Self-review is blocked: you cannot review an assessment that you ran yourself. An independent reviewer is required.",
        )

    latest_prev = (
        db.query(AssessmentReview)
        .filter(AssessmentReview.prediction_id == pred.id)
        .order_by(AssessmentReview.id.desc())
        .first()
    )
    prev_status = latest_prev.review_status if latest_prev else (pred.assessment_review_status or "Pending Human Review")
    prev_comment = latest_prev.review_comment if latest_prev else pred.review_comment
    prev_decision = latest_prev.decision if latest_prev else None
    prev_tier = latest_prev.final_risk_tier if latest_prev else None
    prev_reason = latest_prev.override_reason_category if latest_prev else None

    clean_comment = payload.review_comment.strip()
    if payload.decision == "Agree":
        if payload.final_risk_tier is not None and payload.final_risk_tier != pred.risk_category:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Agree requires final_risk_tier ('{payload.final_risk_tier}') to match the model risk tier "
                    f"('{pred.risk_category}'). Select Override to change the tier."
                ),
            )
        eff_tier = pred.risk_category
        eff_reason = None
    else:
        if payload.final_risk_tier == pred.risk_category:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Override requires a final risk tier different from the model risk tier "
                    f"('{pred.risk_category}')."
                ),
            )
        eff_tier = payload.final_risk_tier
        eff_reason = payload.reason_category
    reviewed_utc = datetime.now(timezone.utc)
    reviewed_ist = reviewed_utc.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M:%S %p IST")

    new_review = AssessmentReview(
        prediction_id=pred.id,
        decision=payload.decision,
        review_status=payload.review_status,
        final_risk_tier=eff_tier,
        override_reason_category=eff_reason,
        review_comment=clean_comment,
        reviewed_by=current_user.id,
        reviewed_at=reviewed_utc,
    )
    db.add(new_review)

    log_audit_event(
        db,
        action="ASSESSMENT_REVIEWED",
        entity_type="credit_prediction",
        entity_id=str(pred.id),
        user=current_user,
        application_id=pred.application_id,
        model_version=pred.model_version.version if pred.model_version else None,
        previous_values={
            "assessment_review_status": prev_status,
            "decision": prev_decision,
            "final_risk_tier": prev_tier,
            "reason_category": prev_reason,
            "review_comment": prev_comment,
            "reviewer_id": latest_prev.reviewed_by if latest_prev else None,
            "reviewed_at": latest_prev.reviewed_at.isoformat() if latest_prev and latest_prev.reviewed_at else None,
        },
        updated_values={
            "is_update": bool(latest_prev is not None),
            "user_id": current_user.id,
            "username": current_user.username,
            "decision": payload.decision,
            "assessment_review_status": new_review.review_status,
            "model_risk_tier": pred.risk_category,
            "final_risk_tier": eff_tier,
            "reason_category": eff_reason,
            "review_comment": clean_comment,
            "reviewer_id": current_user.id,
            "reviewed_at_utc": reviewed_utc.isoformat(),
            "reviewed_at_ist": reviewed_ist,
        },
        ip_address=request.client.host if request.client else None,
        details=(
            f"Reviewer '{current_user.username}' (#{current_user.id}) "
            f"{'updated' if latest_prev else 'recorded'} {payload.decision} ({new_review.review_status}) "
            f"on assessment #{pred.id} [Model: {pred.risk_category} -> Reviewer: {eff_tier}]"
            f"{f' | Reason: {eff_reason}' if eff_reason else ''} | {reviewed_ist}: {clean_comment}"
        ),
    )
    db.commit()
    return _to_prediction_response(db, pred)


@router.post("/rescore")
def rescore_portfolio_with_active_model(
    request: Request,
    model_version: Optional[str] = Query(None, description="Target registered model version (defaults to active)"),
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """
    Append-only portfolio re-scoring: inserts new prediction rows linked via rescored_from_id
    without modifying or overwriting historical predictions.
    """
    target_mv = (
        db.query(ModelVersion).filter(ModelVersion.version == model_version).first()
        if model_version
        else get_active_model_version(db)
    )
    if not target_mv:
        raise HTTPException(status_code=404, detail="Target model version not found.")

    count = rescore_portfolio_predictions(db, target_mv, user=admin_user, is_seeded=False)
    log_audit_event(
        db,
        action="PORTFOLIO_RESCORED",
        entity_type="model_version",
        entity_id=target_mv.version,
        user=admin_user,
        model_version=target_mv.version,
        updated_values={"rescored_count": count},
        ip_address=request.client.host if request.client else None,
        details=f"Append-only re-score completed for {count} portfolio applications under {target_mv.version}.",
    )
    db.commit()
    return {"model_version": target_mv.version, "rescored_count": count}


@router.get("", response_model=PaginatedPredictionsResponse)
def list_predictions(
    search: Optional[str] = Query(None, description="Search by applicant ID or name"),
    risk_category: Optional[str] = Query(None),
    model_version: Optional[str] = Query(None),
    application_id: Optional[int] = Query(None),
    include_simulations: bool = Query(False),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """List persisted credit risk predictions with search, filters, and pagination."""
    query = (
        db.query(CreditPrediction)
        .join(LoanApplication, LoanApplication.id == CreditPrediction.application_id)
        .join(ModelVersion, ModelVersion.id == CreditPrediction.model_version_id)
        .filter(CreditPrediction.status == "success")
    )

    if not include_simulations:
        query = query.filter(CreditPrediction.is_simulation.is_(False))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                LoanApplication.applicant_id.ilike(pattern),
                LoanApplication.applicant_name.ilike(pattern),
            )
        )
    if risk_category and risk_category != "All":
        query = query.filter(CreditPrediction.risk_category == risk_category)
    if model_version and model_version != "All":
        query = query.filter(ModelVersion.version == model_version)
    if application_id is not None:
        query = query.filter(CreditPrediction.application_id == application_id)

    dt_from = _parse_optional_date(date_from)
    dt_to = _parse_optional_date(date_to, end_of_day=True)
    if dt_from is not None:
        query = query.filter(CreditPrediction.predicted_at >= dt_from)
    if dt_to is not None:
        query = query.filter(CreditPrediction.predicted_at <= dt_to)

    query = query.order_by(CreditPrediction.predicted_at.desc(), CreditPrediction.id.desc())

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    versions = [
        v[0]
        for v in db.query(ModelVersion.version)
        .order_by(ModelVersion.training_date.desc())
        .all()
    ]

    return PaginatedPredictionsResponse(
        items=[_to_prediction_response(db, p) for p in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        available_model_versions=versions,
    )


@router.get("/{prediction_id}", response_model=CreditPredictionResponse)
def get_prediction_detail(
    prediction_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Retrieve a single prediction and its SHAP explanation."""
    pred = db.query(CreditPrediction).filter(CreditPrediction.id == prediction_id).first()
    if not pred:
        raise HTTPException(status_code=404, detail="Prediction record not found.")
    return _to_prediction_response(db, pred)


@router.get("/{prediction_id}/export")
def export_individual_prediction_pdf(
    prediction_id: int,
    request: Request,
    format: str = Query("pdf"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Export an individual persisted Credit Risk Assessment PDF report."""
    if format.lower() != "pdf":
        raise HTTPException(status_code=400, detail="Only PDF export is supported for individual assessments.")

    pred = db.query(CreditPrediction).filter(CreditPrediction.id == prediction_id).first()
    if not pred:
        raise HTTPException(status_code=404, detail="Prediction record not found.")

    resp_data = _to_prediction_response(db, pred).model_dump()
    pred_utc = _as_utc(pred.predicted_at)
    resp_data["predicted_at"] = pred_utc.isoformat() if pred_utc else ""
    filename = f"assessment_{resp_data.get('applicant_id') or pred.id}_{resp_data.get('assessment_id')}.pdf"
    pdf_bytes = generate_individual_assessment_pdf(
        resp_data, save_path=settings.reports_path / filename
    )

    log_audit_event(
        db,
        action="REPORT_GENERATED",
        entity_type="credit_prediction",
        entity_id=str(pred.id),
        user=current_user,
        application_id=pred.application_id,
        model_version=resp_data.get("model_version"),
        updated_values={"format": "pdf", "assessment_id": resp_data.get("assessment_id")},
        ip_address=request.client.host if request.client else None,
        details=f"Exported individual assessment PDF '{filename}'.",
    )
    db.commit()

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/export-pdf")
def export_simulation_assessment_pdf(
    payload: IndividualPdfExportRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Export a What-If simulation assessment PDF report (audited)."""
    data = payload.model_dump()
    data["predicted_at"] = (
        payload.predicted_at.isoformat()
        if payload.predicted_at
        else datetime.now(timezone.utc).isoformat()
    )
    filename = f"assessment_simulation_{payload.assessment_id or 'SIM'}.pdf"
    pdf_bytes = generate_individual_assessment_pdf(
        data, save_path=settings.reports_path / filename
    )
    log_audit_event(
        db,
        action="REPORT_GENERATED",
        entity_type="what_if_simulation",
        entity_id=str(payload.assessment_id or "SIM"),
        user=current_user,
        model_version=payload.model_version,
        updated_values={"format": "pdf", "simulation": True},
        ip_address=request.client.host if request.client else None,
        details=f"Exported individual simulation assessment PDF '{filename}'.",
    )
    db.commit()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
