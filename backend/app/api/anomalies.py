from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import require_analyst_or_admin
from app.database.session import get_db
from app.models.governance import AnomalyAlert
from app.models.loan_application import LoanApplication
from app.models.user import User
from app.schemas.governance import AnomalyAlertResponse, AnomalyStatusUpdate
from app.services.audit_service import log_audit_event

router = APIRouter(prefix="/anomalies", tags=["Fraud & Anomaly Detection"])


def _to_anomaly_response(db: Session, alert: AnomalyAlert) -> AnomalyAlertResponse:
    app_obj = db.query(LoanApplication).filter(LoanApplication.id == alert.application_id).first()
    return AnomalyAlertResponse(
        id=alert.id,
        application_id=alert.application_id,
        applicant_id=app_obj.applicant_id if app_obj else None,
        applicant_name=app_obj.applicant_name if app_obj else None,
        loan_amount=app_obj.loan_amount if app_obj else None,
        annual_income=app_obj.annual_income if app_obj else None,
        anomaly_score=alert.anomaly_score,
        is_potential_anomaly=alert.is_potential_anomaly,
        detection_method=alert.detection_method,
        flag_reasons=alert.flag_reasons or [],
        review_status=alert.review_status,
        reviewer_notes=alert.reviewer_notes,
        reviewed_by=alert.reviewed_by,
        reviewed_at=alert.reviewed_at,
        detected_at=alert.detected_at,
    )


@router.get("")
def list_anomalies(
    review_status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """List Potential Anomaly alerts detected by Isolation Forest and statistical rules."""
    query = db.query(AnomalyAlert)
    if review_status and review_status != "All":
        query = query.filter(AnomalyAlert.review_status == review_status)
    query = query.order_by(AnomalyAlert.anomaly_score.desc(), AnomalyAlert.detected_at.desc())

    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    status_counts = {}
    for st in ["Open", "Under Review", "Resolved", "False Positive"]:
        status_counts[st] = db.query(AnomalyAlert).filter(AnomalyAlert.review_status == st).count()

    return {
        "items": [_to_anomaly_response(db, a) for a in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary_counts": status_counts,
        "limitations_note": (
            "Anomaly detection highlights unusual attribute combinations ('Potential Anomaly') using "
            "Isolation Forest and statistical checks. It cannot confirm fraudulent intent without human investigation."
        ),
    }


@router.put("/{alert_id}/status", response_model=AnomalyAlertResponse)
def update_anomaly_status(
    alert_id: int,
    payload: AnomalyStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Update the analyst/admin review status of a Potential Anomaly alert."""
    alert = db.query(AnomalyAlert).filter(AnomalyAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Anomaly alert not found.")

    prev_status = alert.review_status
    alert.review_status = payload.review_status
    alert.reviewer_notes = payload.reviewer_notes
    alert.reviewed_by = current_user.id
    alert.reviewed_at = datetime.now(timezone.utc)

    log_audit_event(
        db,
        action="ANOMALY_STATUS_UPDATED",
        entity_type="anomaly_alert",
        entity_id=str(alert.id),
        user=current_user,
        application_id=alert.application_id,
        previous_values={"review_status": prev_status},
        updated_values={
            "review_status": payload.review_status,
            "reviewer_notes": payload.reviewer_notes,
        },
        ip_address=request.client.host if request.client else None,
        details=f"Anomaly alert #{alert.id} moved from '{prev_status}' to '{payload.review_status}'.",
    )
    db.commit()
    db.refresh(alert)
    return _to_anomaly_response(db, alert)
