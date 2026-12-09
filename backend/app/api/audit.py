from datetime import datetime, time, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.core.deps import require_admin
from app.database.session import get_db
from app.models.governance import AuditLog
from app.models.loan_application import LoanApplication
from app.models.prediction import RiskAssessment
from app.models.user import User
from app.schemas.governance import AuditChainVerifyResponse, PaginatedAuditLogsResponse
from app.services.audit_service import verify_audit_log_chain

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs & Internal Controls"])


def _parse_date_filter(raw: Optional[str], *, end_of_day: bool = False) -> Optional[datetime]:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    try:
        d = datetime.strptime(val[:10], "%Y-%m-%d").date()
        t = time(23, 59, 59, 999999) if end_of_day else time(0, 0, 0, 0)
        return datetime.combine(d, t, tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid date format '{raw}'. Use YYYY-MM-DD.")


@router.get("/verify-chain", response_model=AuditChainVerifyResponse)
def verify_audit_chain(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Verify sequence continuity and cryptographic hash chain across all audit_logs entries."""
    return AuditChainVerifyResponse(**verify_audit_log_chain(db))


@router.get("", response_model=PaginatedAuditLogsResponse)
def list_audit_logs(
    action: Optional[str] = Query(None),
    username: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    search_id: Optional[str] = Query(None, description="Filter by applicant ID, assessment ID, or entity ID"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Retrieve immutable internal-control audit logs (Admin only)."""
    query = db.query(AuditLog)
    if action and action != "All":
        query = query.filter(AuditLog.action == action)
    if username:
        query = query.filter(AuditLog.username.ilike(f"%{username.strip()}%"))
    if entity_type and entity_type != "All":
        query = query.filter(AuditLog.entity_type == entity_type)

    if search_id and search_id.strip():
        needle = search_id.strip()
        pattern = f"%{needle}%"
        matched_app_ids = [
            r[0]
            for r in db.query(LoanApplication.id)
            .filter(LoanApplication.applicant_id.ilike(pattern))
            .all()
        ]
        matched_pred_ids = []
        if needle.upper().startswith("ASM-"):
            raw_num = needle.upper().replace("ASM-P", "").replace("ASM-", "")
            if raw_num.isdigit():
                ra_rows = db.query(RiskAssessment.prediction_id).filter(RiskAssessment.id == int(raw_num)).all()
                matched_pred_ids.extend(str(r[0]) for r in ra_rows if r[0] is not None)
                matched_pred_ids.append(raw_num)
        elif needle.isdigit():
            matched_pred_ids.append(needle)

        conds = [
            AuditLog.entity_id.ilike(pattern),
            AuditLog.details.ilike(pattern),
            cast(AuditLog.updated_values, String).ilike(pattern),
        ]
        if matched_app_ids:
            conds.append(AuditLog.application_id.in_(matched_app_ids))
        if matched_pred_ids:
            conds.append(AuditLog.entity_id.in_(matched_pred_ids))
        query = query.filter(or_(*conds))

    dt_from = _parse_date_filter(date_from)
    dt_to = _parse_date_filter(date_to, end_of_day=True)
    if dt_from is not None:
        query = query.filter(AuditLog.timestamp >= dt_from)
    if dt_to is not None:
        query = query.filter(AuditLog.timestamp <= dt_to)

    query = query.order_by(AuditLog.sequence_no.desc(), AuditLog.id.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    return PaginatedAuditLogsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )
