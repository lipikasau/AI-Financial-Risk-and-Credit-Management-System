from datetime import datetime, time
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.service import get_overview_analytics, get_portfolio_analytics
from app.core.deps import require_analyst_or_admin
from app.database.session import get_db
from app.models.user import User
from app.schemas.analytics import OverviewAnalyticsResponse, PortfolioAnalyticsResponse

router = APIRouter(prefix="/analytics", tags=["Risk Analytics"])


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


@router.get("/overview", response_model=OverviewAnalyticsResponse)
def overview_analytics(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    loan_purpose: Optional[str] = Query(None),
    employment_status: Optional[str] = Query(None),
    risk_category: Optional[str] = Query(None),
    application_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Return real-time KPIs and dashboard chart data computed from database & model predictions."""
    return get_overview_analytics(
        db,
        date_from=_parse_optional_date(date_from),
        date_to=_parse_optional_date(date_to, end_of_day=True),
        loan_purpose=loan_purpose,
        employment_status=employment_status,
        risk_category=risk_category,
        application_status=application_status,
    )


@router.get("/risk-distribution")
def risk_distribution_analytics(
    loan_purpose: Optional[str] = Query(None),
    employment_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Return credit risk category distribution and regional comparison."""
    data = get_overview_analytics(
        db,
        loan_purpose=loan_purpose,
        employment_status=employment_status,
    )
    return {
        "risk_distribution": data["risk_distribution"],
        "risk_by_employment": data["risk_by_employment"],
        "regional_risk": data["regional_risk"],
    }


@router.get("/portfolio", response_model=PortfolioAnalyticsResponse)
def portfolio_analytics(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    loan_purpose: Optional[str] = Query(None),
    employment_status: Optional[str] = Query(None),
    risk_category: Optional[str] = Query(None),
    application_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(require_analyst_or_admin),
):
    """Return portfolio risk segmentation, exposure, employment/score/regional analytics, and risk matrix heatmap."""
    return get_portfolio_analytics(
        db,
        date_from=_parse_optional_date(date_from),
        date_to=_parse_optional_date(date_to, end_of_day=True),
        loan_purpose=loan_purpose,
        employment_status=employment_status,
        risk_category=risk_category,
        application_status=application_status,
    )
