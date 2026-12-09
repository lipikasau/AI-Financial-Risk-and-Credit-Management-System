from datetime import datetime, timezone
import math
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.core.deps import require_admin, require_analyst_or_admin
from app.database.session import get_db
from app.models.governance import AnomalyAlert
from app.models.loan_application import ApplicationReview, LoanApplication
from app.models.prediction import CreditPrediction
from app.models.user import User
from app.schemas.application import (
    LoanApplicationCreate,
    LoanApplicationDetailResponse,
    LoanApplicationResponse,
    LoanApplicationUpdate,
    PaginatedApplicationsResponse,
)
from app.services.audit_service import log_audit_event
from app.services.risk_service import get_active_model_version, run_and_store_prediction

router = APIRouter(prefix="/applications", tags=["Loan Applications"])


def _enrich_application(db: Session, app: LoanApplication) -> LoanApplicationResponse:
    latest_pred = (
        db.query(CreditPrediction)
        .filter(
            CreditPrediction.application_id == app.id,
            CreditPrediction.status == "success",
            CreditPrediction.is_simulation.is_(False),
        )
        .order_by(CreditPrediction.id.desc())
        .first()
    )
    latest_anom = (
        db.query(AnomalyAlert)
        .filter(AnomalyAlert.application_id == app.id)
        .order_by(AnomalyAlert.id.desc())
        .first()
    )
    data = LoanApplicationResponse.model_validate(app)
    data.latest_risk_category = latest_pred.risk_category if latest_pred else None
    data.latest_default_probability = (
        latest_pred.predicted_default_probability if latest_pred else None
    )
    data.latest_anomaly_status = latest_anom.review_status if latest_anom else None
    return data


@router.get("", response_model=PaginatedApplicationsResponse)
def list_applications(
    search: Optional[str] = Query(None, description="Search by applicant ID or name"),
    employment_status: Optional[str] = Query(None),
    loan_purpose: Optional[str] = Query(None),
    application_status: Optional[str] = Query(None),
    risk_category: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """List loan applications with search, multi-filter, sorting, and pagination."""
    query = db.query(LoanApplication).filter(~LoanApplication.applicant_id.startswith("SIM-"))

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                LoanApplication.applicant_id.ilike(pattern),
                LoanApplication.applicant_name.ilike(pattern),
            )
        )
    if employment_status and employment_status != "All":
        query = query.filter(LoanApplication.employment_status == employment_status)
    if loan_purpose and loan_purpose != "All":
        query = query.filter(LoanApplication.loan_purpose == loan_purpose)
    if application_status and application_status != "All":
        query = query.filter(LoanApplication.application_status == application_status)

    if risk_category and risk_category != "All":
        sub = (
            db.query(CreditPrediction.application_id)
            .filter(
                CreditPrediction.risk_category == risk_category,
                CreditPrediction.status == "success",
                CreditPrediction.is_simulation.is_(False),
            )
            .distinct()
        )
        query = query.filter(LoanApplication.id.in_(sub))

    sort_column_map = {
        "created_at": LoanApplication.created_at,
        "loan_amount": LoanApplication.loan_amount,
        "annual_income": LoanApplication.annual_income,
        "credit_score": LoanApplication.credit_score,
        "debt_to_income_ratio": LoanApplication.debt_to_income_ratio,
        "applicant_id": LoanApplication.applicant_id,
    }
    sort_col = sort_column_map.get(sort_by, LoanApplication.created_at)
    query = query.order_by(asc(sort_col) if sort_order.lower() == "asc" else desc(sort_col))

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    return PaginatedApplicationsResponse(
        items=[_enrich_application(db, app) for app in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("", response_model=LoanApplicationResponse, status_code=status.HTTP_201_CREATED)
def create_application(
    payload: LoanApplicationCreate,
    request: Request,
    run_prediction: bool = Query(True, description="Immediately run credit risk & anomaly scoring"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Create a new synthetic loan application record and optionally score it immediately."""
    applicant_id = payload.applicant_id or f"APP-{uuid.uuid4().hex[:6].upper()}"
    if db.query(LoanApplication).filter(LoanApplication.applicant_id == applicant_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Applicant ID '{applicant_id}' already exists.",
        )

    app_obj = LoanApplication(
        applicant_id=applicant_id,
        applicant_name=payload.applicant_name,
        age=payload.age,
        annual_income=payload.annual_income,
        employment_status=payload.employment_status,
        employment_duration=payload.employment_duration,
        loan_amount=payload.loan_amount,
        loan_purpose=payload.loan_purpose,
        existing_debt=payload.existing_debt,
        credit_history_length=payload.credit_history_length,
        previous_defaults=payload.previous_defaults,
        existing_loans_count=payload.existing_loans_count,
        debt_to_income_ratio=payload.debt_to_income_ratio,
        credit_score=payload.credit_score,
        region=payload.region,
        application_status=payload.application_status,
        is_synthetic=True,
        created_by=current_user.id,
        created_at=datetime.now(timezone.utc),
    )
    db.add(app_obj)
    db.flush()

    log_audit_event(
        db,
        action="APPLICATION_CREATED",
        entity_type="loan_application",
        entity_id=app_obj.applicant_id,
        user=current_user,
        application_id=app_obj.id,
        updated_values={
            "applicant_id": app_obj.applicant_id,
            "loan_amount": app_obj.loan_amount,
            "credit_score": app_obj.credit_score,
            "application_status": app_obj.application_status,
        },
        ip_address=request.client.host if request.client else None,
        details=f"Created loan application {app_obj.applicant_id} for {app_obj.applicant_name}.",
    )

    if run_prediction:
        active_model = get_active_model_version(db)
        if active_model:
            pred = run_and_store_prediction(db, app_obj, active_model, user=current_user)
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
                },
                ip_address=request.client.host if request.client else None,
                details=f"Automated decision-support scoring on creation ({pred.risk_category}).",
            )

    db.commit()
    db.refresh(app_obj)
    return _enrich_application(db, app_obj)


@router.get("/{application_id}", response_model=LoanApplicationDetailResponse)
def get_application_detail(
    application_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Fetch complete details and review history for a loan application."""
    app_obj = db.query(LoanApplication).filter(LoanApplication.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Loan application not found.")

    enriched = _enrich_application(db, app_obj)
    detail = LoanApplicationDetailResponse(**enriched.model_dump(), reviews=app_obj.reviews)
    return detail


@router.put("/{application_id}", response_model=LoanApplicationResponse)
def update_application(
    application_id: int,
    payload: LoanApplicationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Update application fields and/or record a human analyst review decision."""
    app_obj = db.query(LoanApplication).filter(LoanApplication.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Loan application not found.")

    update_data = payload.model_dump(exclude_unset=True)
    decision_rationale = update_data.pop("decision_rationale", None)
    override_model_risk = update_data.pop("override_model_risk", False)

    prev_values = {}
    new_values = {}
    old_status = app_obj.application_status

    for field, val in update_data.items():
        current_val = getattr(app_obj, field)
        if current_val != val:
            prev_values[field] = current_val
            new_values[field] = val
            setattr(app_obj, field, val)

    if "application_status" in new_values:
        review = ApplicationReview(
            application_id=app_obj.id,
            reviewer_id=current_user.id,
            previous_status=old_status,
            new_status=app_obj.application_status,
            decision_rationale=decision_rationale or "Human analyst review status update.",
            override_model_risk=override_model_risk,
        )
        db.add(review)
        log_audit_event(
            db,
            action="APPLICATION_REVIEWED",
            entity_type="loan_application",
            entity_id=app_obj.applicant_id,
            user=current_user,
            application_id=app_obj.id,
            previous_values={"application_status": old_status},
            updated_values={
                "application_status": app_obj.application_status,
                "override_model_risk": override_model_risk,
            },
            ip_address=request.client.host if request.client else None,
            details=decision_rationale or f"Changed status from {old_status} to {app_obj.application_status}.",
        )

    non_status_prev = {k: v for k, v in prev_values.items() if k != "application_status"}
    non_status_new = {k: v for k, v in new_values.items() if k != "application_status"}
    if non_status_new:
        log_audit_event(
            db,
            action="APPLICATION_MODIFIED",
            entity_type="loan_application",
            entity_id=app_obj.applicant_id,
            user=current_user,
            application_id=app_obj.id,
            previous_values=non_status_prev,
            updated_values=non_status_new,
            ip_address=request.client.host if request.client else None,
            details=f"Modified application {app_obj.applicant_id}.",
        )

    db.commit()
    db.refresh(app_obj)
    return _enrich_application(db, app_obj)


@router.delete("/{application_id}", status_code=status.HTTP_200_OK)
def delete_application(
    application_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Delete a test loan application record (Admin only, audited)."""
    app_obj = db.query(LoanApplication).filter(LoanApplication.id == application_id).first()
    if not app_obj:
        raise HTTPException(status_code=404, detail="Loan application not found.")

    snapshot = {
        "applicant_id": app_obj.applicant_id,
        "applicant_name": app_obj.applicant_name,
        "loan_amount": app_obj.loan_amount,
    }
    log_audit_event(
        db,
        action="APPLICATION_DELETED",
        entity_type="loan_application",
        entity_id=app_obj.applicant_id,
        user=admin_user,
        previous_values=snapshot,
        ip_address=request.client.host if request.client else None,
        details=f"Admin '{admin_user.username}' deleted test application {app_obj.applicant_id}.",
    )
    db.delete(app_obj)
    db.commit()
    return {"message": f"Application {snapshot['applicant_id']} deleted.", "deleted": True}
