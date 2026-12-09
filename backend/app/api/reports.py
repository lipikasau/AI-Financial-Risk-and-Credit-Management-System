from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import require_analyst_or_admin
from app.database.session import get_db
from app.models.user import User
from app.services.audit_service import log_audit_event
from app.services.report_service import (
    build_report_summary_data,
    generate_csv_report,
    generate_pdf_report,
)

router = APIRouter(prefix="/reports", tags=["Risk Reports"])


@router.get("/summary")
def get_report_summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Return structured executive credit risk & governance report data."""
    return build_report_summary_data(db)


@router.get("/export")
def export_report(
    request: Request,
    format: Literal["pdf", "csv"] = Query("pdf"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_analyst_or_admin),
):
    """Generate and download a formatted PDF or CSV executive risk report (audited)."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    reports_dir = settings.reports_path

    if format == "pdf":
        summary = build_report_summary_data(db)
        filename = f"creditguard_risk_report_{ts}.pdf"
        pdf_bytes = generate_pdf_report(summary, save_path=reports_dir / filename)
        log_audit_event(
            db,
            action="REPORT_GENERATED",
            entity_type="report",
            entity_id=filename,
            user=current_user,
            model_version=summary["model_version"],
            updated_values={"format": "pdf", "total_applications": summary["kpis"]["total_applications"]},
            ip_address=request.client.host if request.client else None,
            details=f"Generated downloadable PDF risk report '{filename}'.",
        )
        db.commit()
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    filename = f"creditguard_portfolio_export_{ts}.csv"
    csv_text = generate_csv_report(db, save_path=reports_dir / filename)
    log_audit_event(
        db,
        action="REPORT_GENERATED",
        entity_type="report",
        entity_id=filename,
        user=current_user,
        updated_values={"format": "csv"},
        ip_address=request.client.host if request.client else None,
        details=f"Generated downloadable CSV portfolio export '{filename}'.",
    )
    db.commit()
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
