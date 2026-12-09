from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.governance import AnomalyAlert
from app.models.loan_application import LoanApplication
from app.models.prediction import CreditPrediction, ModelVersion


def _latest_predictions_subquery(db: Session):
    """Latest non-simulation successful prediction per loan application."""
    return (
        db.query(
            CreditPrediction.application_id.label("app_id"),
            func.max(CreditPrediction.id).label("max_pred_id"),
        )
        .filter(
            CreditPrediction.status == "success",
            CreditPrediction.is_simulation.is_(False),
        )
        .group_by(CreditPrediction.application_id)
        .subquery()
    )


def _query_filtered_applications_with_predictions(
    db: Session,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    loan_purpose: Optional[str] = None,
    employment_status: Optional[str] = None,
    risk_category: Optional[str] = None,
    application_status: Optional[str] = None,
) -> List[Tuple[LoanApplication, Optional[CreditPrediction]]]:
    latest_sub = _latest_predictions_subquery(db)
    query = (
        db.query(LoanApplication, CreditPrediction)
        .outerjoin(latest_sub, LoanApplication.id == latest_sub.c.app_id)
        .outerjoin(CreditPrediction, CreditPrediction.id == latest_sub.c.max_pred_id)
        .filter(~LoanApplication.applicant_id.startswith("SIM-"))
    )

    if date_from is not None:
        query = query.filter(LoanApplication.created_at >= date_from)
    if date_to is not None:
        query = query.filter(LoanApplication.created_at <= date_to)
    if loan_purpose and loan_purpose != "All":
        query = query.filter(LoanApplication.loan_purpose == loan_purpose)
    if employment_status and employment_status != "All":
        query = query.filter(LoanApplication.employment_status == employment_status)
    if application_status and application_status != "All":
        query = query.filter(LoanApplication.application_status == application_status)
    if risk_category and risk_category != "All":
        if risk_category == "Unscored":
            query = query.filter(CreditPrediction.id.is_(None))
        else:
            query = query.filter(CreditPrediction.risk_category == risk_category)

    return query.all()


def _last_12_month_keys(
    rows: List[Tuple[LoanApplication, Optional[CreditPrediction]]],
    date_to: Optional[datetime] = None,
) -> List[str]:
    """Return exactly 12 consecutive YYYY-MM keys ending at anchor month."""
    dated = [app.created_at for app, _ in rows if app.created_at is not None]
    if date_to is not None:
        anchor = date_to
    elif dated:
        anchor = max(dated)
    else:
        anchor = datetime.now(timezone.utc)

    end_year, end_month = anchor.year, anchor.month
    keys: List[str] = []
    for offset in range(11, -1, -1):
        total_months = end_year * 12 + (end_month - 1) - offset
        y = total_months // 12
        m = (total_months % 12) + 1
        keys.append(f"{y:04d}-{m:02d}")
    return keys


def _build_employment_risk_rows(
    rows: List[Tuple[LoanApplication, Optional[CreditPrediction]]],
) -> List[Dict[str, Any]]:
    emp_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "Low": 0,
            "Medium": 0,
            "High": 0,
            "unscored": 0,
            "scored_total": 0,
            "total": 0,
            "prob_sum": 0.0,
            "exposure": 0.0,
        }
    )
    for app, pred in rows:
        emp = app.employment_status
        emp_map[emp]["total"] += 1
        emp_map[emp]["exposure"] += app.loan_amount
        if pred and pred.risk_category in ("Low", "Medium", "High"):
            emp_map[emp][pred.risk_category] += 1
            emp_map[emp]["scored_total"] += 1
            emp_map[emp]["prob_sum"] += pred.predicted_default_probability
        else:
            emp_map[emp]["unscored"] += 1

    result = []
    for emp, d in sorted(emp_map.items()):
        s_tot = d["scored_total"]
        if s_tot > 0:
            low_pct = round(d["Low"] / s_tot * 100, 2)
            med_pct = round(d["Medium"] / s_tot * 100, 2)
            high_pct = round(max(0.0, 100.0 - low_pct - med_pct), 2) if d["High"] > 0 else 0.0
            if d["High"] == 0 and (low_pct + med_pct) != 100.0 and med_pct > 0:
                med_pct = round(100.0 - low_pct, 2)
        else:
            low_pct = med_pct = high_pct = 0.0

        result.append(
            {
                "employment_status": emp,
                "Low": d["Low"],
                "Medium": d["Medium"],
                "High": d["High"],
                "unscored": d["unscored"],
                "scored_total": s_tot,
                "total": d["total"],
                "total_count": d["total"],
                "low_pct": low_pct,
                "medium_pct": med_pct,
                "high_pct": high_pct,
                "avg_default_prob": round(d["prob_sum"] / s_tot * 100, 2) if s_tot else 0.0,
                "exposure": round(d["exposure"], 2),
            }
        )
    return result


def get_overview_analytics(
    db: Session,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    loan_purpose: Optional[str] = None,
    employment_status: Optional[str] = None,
    risk_category: Optional[str] = None,
    application_status: Optional[str] = None,
) -> Dict[str, Any]:
    rows = _query_filtered_applications_with_predictions(
        db,
        date_from=date_from,
        date_to=date_to,
        loan_purpose=loan_purpose,
        employment_status=employment_status,
        risk_category=risk_category,
        application_status=application_status,
    )

    total_apps = len(rows)
    approved = sum(1 for app, _ in rows if app.application_status == "Approved")
    rejected = sum(1 for app, _ in rows if app.application_status == "Rejected")
    pending = sum(
        1 for app, _ in rows if app.application_status in ("Pending Review", "Under Review")
    )

    scored_rows = [(app, pred) for app, pred in rows if pred is not None]
    probs = [pred.predicted_default_probability for _, pred in scored_rows]
    avg_prob = round(sum(probs) / len(probs), 4) if probs else 0.0

    high_risk = sum(1 for _, pred in scored_rows if pred.risk_category == "High")
    med_risk = sum(1 for _, pred in scored_rows if pred.risk_category == "Medium")
    low_risk = sum(1 for _, pred in scored_rows if pred.risk_category == "Low")
    unscored = total_apps - len(scored_rows)

    total_loan_exposure = round(sum(app.loan_amount for app, _ in rows), 2)
    high_risk_loan_exposure = round(
        sum(app.loan_amount for app, pred in scored_rows if pred.risk_category == "High"), 2
    )
    average_loan_amount = round(total_loan_exposure / total_apps, 2) if total_apps else 0.0

    active_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.training_date.desc())
        .first()
    )
    model_metrics = active_model.metrics if active_model else {}
    model_accuracy = float(model_metrics.get("accuracy", 0.0))
    model_roc_auc = float(model_metrics.get("roc_auc", 0.0))
    model_recall = float(model_metrics.get("recall", 0.0))

    app_ids = [app.id for app, _ in rows]
    if app_ids:
        open_anomalies = (
            db.query(AnomalyAlert)
            .filter(
                AnomalyAlert.application_id.in_(app_ids),
                AnomalyAlert.review_status.in_(["Open", "Under Review"]),
            )
            .count()
        )
    else:
        open_anomalies = 0

    # 1. Approval vs rejection distribution
    status_counts: Dict[str, int] = defaultdict(int)
    for app, _ in rows:
        status_counts[app.application_status] += 1
    approval_distribution = [
        {"status": s, "count": status_counts.get(s, 0)}
        for s in ["Approved", "Pending Review", "Under Review", "Rejected"]
        if status_counts.get(s, 0) > 0
    ]

    # 2. Credit risk distribution (missing predictions isolated from Low/Medium/High)
    risk_distribution = [
        {"risk_category": "Low", "count": low_risk},
        {"risk_category": "Medium", "count": med_risk},
        {"risk_category": "High", "count": high_risk},
    ]

    # 3. Monthly loan application trends (always exactly 12 contiguous months)
    month_keys = _last_12_month_keys(rows, date_to=date_to)
    monthly_map: Dict[str, Dict[str, Any]] = {
        mk: {
            "total": 0,
            "approved": 0,
            "rejected": 0,
            "high_risk": 0,
            "scored": 0,
            "prob_sum": 0.0,
        }
        for mk in month_keys
    }
    for app, pred in rows:
        if not app.created_at:
            continue
        m_key = app.created_at.strftime("%Y-%m")
        if m_key not in monthly_map:
            continue
        monthly_map[m_key]["total"] += 1
        if app.application_status == "Approved":
            monthly_map[m_key]["approved"] += 1
        elif app.application_status == "Rejected":
            monthly_map[m_key]["rejected"] += 1
        if pred:
            monthly_map[m_key]["scored"] += 1
            monthly_map[m_key]["prob_sum"] += pred.predicted_default_probability
            if pred.risk_category == "High":
                monthly_map[m_key]["high_risk"] += 1

    monthly_trends = []
    for month in month_keys:
        d = monthly_map[month]
        tot = d["total"]
        sc = d["scored"]
        monthly_trends.append(
            {
                "month": month,
                "total": tot,
                "approved": d["approved"],
                "rejected": d["rejected"],
                "high_risk": d["high_risk"],
                "scored": sc,
                "rejection_rate": round(d["rejected"] / tot * 100, 2) if tot else 0.0,
                "high_risk_pct": round(d["high_risk"] / sc * 100, 2) if sc else 0.0,
                "avg_default_prob": round(d["prob_sum"] / sc * 100, 2) if sc else 0.0,
            }
        )

    # 4. Risk distribution by employment type (counts + 100% stacked percentages)
    risk_by_employment = _build_employment_risk_rows(rows)

    # 5. Loan amount vs default probability (INR)
    step = max(1, len(scored_rows) // 180)
    loan_vs_probability = [
        {
            "applicant_id": app.applicant_id,
            "applicant_name": app.applicant_name,
            "loan_amount": round(app.loan_amount, 2),
            "default_probability": round(pred.predicted_default_probability * 100, 2),
            "risk_category": pred.risk_category,
            "credit_score": app.credit_score,
        }
        for app, pred in scored_rows[::step][:180]
    ]

    # 6. Credit score distribution (only scored probabilities averaged; unscored tracked)
    score_bins = [
        ("300-499", "Poor", 300, 499),
        ("500-579", "Fair", 500, 579),
        ("580-649", "Moderate", 580, 649),
        ("650-699", "Good", 650, 699),
        ("700-749", "Very Good", 700, 749),
        ("750-850", "Excellent", 750, 850),
    ]
    credit_score_distribution = []
    for label, band, lo, hi in score_bins:
        bucket = [(app, pred) for app, pred in rows if lo <= app.credit_score <= hi]
        b_probs = [pred.predicted_default_probability for _, pred in bucket if pred]
        credit_score_distribution.append(
            {
                "range": label,
                "band_label": band,
                "range_label": f"{label} ({band})",
                "count": len(bucket),
                "scored_count": len(b_probs),
                "unscored_count": len(bucket) - len(b_probs),
                "avg_default_prob": round(sum(b_probs) / len(b_probs) * 100, 2) if b_probs else 0.0,
            }
        )

    # 7. Regional risk comparison (synthetic regions)
    reg_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"total": 0, "scored": 0, "unscored": 0, "high_risk": 0, "prob_sum": 0.0, "exposure": 0.0}
    )
    for app, pred in rows:
        r = app.region or "Central"
        reg_map[r]["total"] += 1
        reg_map[r]["exposure"] += app.loan_amount
        if pred:
            reg_map[r]["scored"] += 1
            reg_map[r]["prob_sum"] += pred.predicted_default_probability
            if pred.risk_category == "High":
                reg_map[r]["high_risk"] += 1
        else:
            reg_map[r]["unscored"] += 1

    regional_risk = [
        {
            "region": reg,
            "region_label": f"{reg} (Synthetic)",
            "applications": d["total"],
            "scored_count": d["scored"],
            "unscored_count": d["unscored"],
            "high_risk_count": d["high_risk"],
            "high_risk_rate": round(d["high_risk"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
            "avg_default_prob": round(d["prob_sum"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
            "total_exposure": round(d["exposure"], 2),
        }
        for reg, d in sorted(reg_map.items())
    ]

    return {
        "kpis": {
            "total_applications": total_apps,
            "approved_applications": approved,
            "rejected_applications": rejected,
            "pending_review_applications": pending,
            "high_risk_applications": high_risk,
            "medium_risk_applications": med_risk,
            "low_risk_applications": low_risk,
            "unscored_applications": unscored,
            "scored_applications": len(scored_rows),
            "total_loan_exposure": total_loan_exposure,
            "high_risk_loan_exposure": high_risk_loan_exposure,
            "average_loan_amount": average_loan_amount,
            "average_default_probability": avg_prob,
            "model_accuracy": model_accuracy,
            "model_roc_auc": model_roc_auc,
            "model_default_recall": model_recall,
            "open_anomaly_alerts": open_anomalies,
        },
        "approval_distribution": approval_distribution,
        "risk_distribution": risk_distribution,
        "monthly_trends": monthly_trends,
        "risk_by_employment": risk_by_employment,
        "loan_vs_probability": loan_vs_probability,
        "credit_score_distribution": credit_score_distribution,
        "regional_risk": regional_risk,
    }


def get_portfolio_analytics(
    db: Session,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    loan_purpose: Optional[str] = None,
    employment_status: Optional[str] = None,
    risk_category: Optional[str] = None,
    application_status: Optional[str] = None,
) -> Dict[str, Any]:
    rows = _query_filtered_applications_with_predictions(
        db,
        date_from=date_from,
        date_to=date_to,
        loan_purpose=loan_purpose,
        employment_status=employment_status,
        risk_category=risk_category,
        application_status=application_status,
    )

    total_applications = len(rows)
    scored_rows = [(app, pred) for app, pred in rows if pred is not None]
    unscored_rows = [(app, pred) for app, pred in rows if pred is None]

    scored_applications = len(scored_rows)
    missing_predictions_count = len(unscored_rows)
    missing_predictions_exposure = round(sum(app.loan_amount for app, _ in unscored_rows), 2)

    total_exposure = round(sum(app.loan_amount for app, _ in rows), 2)
    scored_exposure = round(sum(app.loan_amount for app, _ in scored_rows), 2)
    high_risk_exposure = round(
        sum(app.loan_amount for app, pred in scored_rows if pred.risk_category == "High"), 2
    )
    average_loan_amount = round(total_exposure / total_applications, 2) if total_applications else 0.0

    # Expected loss proxy = sum(loan_amount * predicted_pd * 0.45 LGD) across scored applications
    expected_loss = round(
        sum(app.loan_amount * pred.predicted_default_probability * 0.45 for app, pred in scored_rows),
        2,
    )

    # Dynamic high-exposure threshold (75th percentile of loan amounts in current slice)
    if rows:
        loan_amounts = [app.loan_amount for app, _ in rows]
        high_exposure_threshold = round(float(np.percentile(loan_amounts, 75)), 2)
    else:
        high_exposure_threshold = 0.0

    # 1. Portfolio Risk Exposure by Category (strictly scored applications; unscored handled separately)
    exp_map = {
        "Low": {"count": 0, "exposure": 0.0},
        "Medium": {"count": 0, "exposure": 0.0},
        "High": {"count": 0, "exposure": 0.0},
    }
    for app, pred in scored_rows:
        if pred.risk_category in exp_map:
            exp_map[pred.risk_category]["count"] += 1
            exp_map[pred.risk_category]["exposure"] += app.loan_amount

    exposure_by_risk = [
        {
            "risk_category": cat,
            "count": d["count"],
            "exposure": round(d["exposure"], 2),
            "share_pct": round(d["exposure"] / scored_exposure * 100, 2) if scored_exposure else 0.0,
            "avg_loan": round(d["exposure"] / d["count"], 2) if d["count"] else 0.0,
        }
        for cat, d in exp_map.items()
    ]

    # 2. Employment Risk Analysis (counts + 100% stacked percentages, unscored tracked separately)
    employment_risk_analysis = _build_employment_risk_rows(rows)

    # 3. Loan Amount vs Predicted Default Probability (highlight High-Exposure & High-Risk)
    priority_points = []
    standard_points = []
    for app, pred in scored_rows:
        is_high_exp = app.loan_amount >= high_exposure_threshold and high_exposure_threshold > 0
        is_high_risk = pred.risk_category == "High"
        if is_high_exp and is_high_risk:
            group = "High Risk & High Exposure"
        elif is_high_risk:
            group = "High Risk"
        elif is_high_exp:
            group = "High Exposure"
        else:
            group = "Standard"

        pt = {
            "applicant_id": app.applicant_id,
            "applicant_name": app.applicant_name,
            "loan_amount": round(app.loan_amount, 2),
            "default_probability": round(pred.predicted_default_probability * 100, 2),
            "risk_category": pred.risk_category,
            "credit_score": app.credit_score,
            "is_high_exposure": is_high_exp,
            "is_high_risk": is_high_risk,
            "highlight_group": group,
        }
        if is_high_exp or is_high_risk:
            priority_points.append(pt)
        else:
            standard_points.append(pt)

    max_total_scatter = 240
    if len(priority_points) >= max_total_scatter:
        p_step = max(1, len(priority_points) // max_total_scatter)
        loan_vs_probability = priority_points[::p_step][:max_total_scatter]
    else:
        rem_slots = max_total_scatter - len(priority_points)
        s_step = max(1, len(standard_points) // max(1, rem_slots))
        loan_vs_probability = priority_points + standard_points[::s_step][:rem_slots]

    # 4. Credit Score Distribution
    score_bins = [
        ("300-499", "Poor", 300, 499),
        ("500-579", "Fair", 500, 579),
        ("580-649", "Moderate", 580, 649),
        ("650-699", "Good", 650, 699),
        ("700-749", "Very Good", 700, 749),
        ("750-850", "Excellent", 750, 850),
    ]
    credit_score_distribution = []
    for label, band_label, lo, hi in score_bins:
        bucket = [(app, pred) for app, pred in rows if lo <= app.credit_score <= hi]
        scored_bucket = [(app, pred) for app, pred in bucket if pred is not None]
        b_probs = [pred.predicted_default_probability for _, pred in scored_bucket]
        credit_score_distribution.append(
            {
                "range": label,
                "band_label": band_label,
                "range_label": f"{label} ({band_label})",
                "count": len(bucket),
                "scored_count": len(scored_bucket),
                "unscored_count": len(bucket) - len(scored_bucket),
                "avg_default_prob": round(sum(b_probs) / len(b_probs) * 100, 2) if b_probs else 0.0,
            }
        )

    # 5. Default probability histogram (10% decile bins)
    prob_bins = [(f"{i*10}-{(i+1)*10}%", i * 0.1, (i + 1) * 0.1) for i in range(10)]
    probability_histogram = []
    for label, lo, hi in prob_bins:
        if hi >= 1.0:
            cnt = sum(1 for _, pred in scored_rows if lo <= pred.predicted_default_probability <= hi)
        else:
            cnt = sum(1 for _, pred in scored_rows if lo <= pred.predicted_default_probability < hi)
        probability_histogram.append({"bucket": label, "count": cnt})

    # 6. Income-wise default trends (realistic INR brackets)
    inc_bins = [
        ("< ₹4 L", 0, 400000),
        ("₹4 L - ₹8 L", 400000, 800000),
        ("₹8 L - ₹14 L", 800000, 1400000),
        ("₹14 L - ₹22 L", 1400000, 2200000),
        ("> ₹22 L", 2200000, 10**9),
    ]
    income_bracket_trends = []
    for label, lo, hi in inc_bins:
        bucket = [(app, pred) for app, pred in rows if lo <= app.annual_income < hi]
        b_probs = [pred.predicted_default_probability for _, pred in bucket if pred]
        income_bracket_trends.append(
            {
                "bracket": label,
                "count": len(bucket),
                "scored_count": len(b_probs),
                "avg_default_prob": round(sum(b_probs) / len(b_probs) * 100, 2) if b_probs else 0.0,
                "avg_loan": round(sum(a.loan_amount for a, _ in bucket) / len(bucket), 2) if bucket else 0.0,
            }
        )

    # 7. Loan purpose analysis
    purp_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "scored": 0, "exposure": 0.0, "prob_sum": 0.0, "high_risk": 0}
    )
    for app, pred in rows:
        p = app.loan_purpose
        purp_map[p]["count"] += 1
        purp_map[p]["exposure"] += app.loan_amount
        if pred:
            purp_map[p]["scored"] += 1
            purp_map[p]["prob_sum"] += pred.predicted_default_probability
            if pred.risk_category == "High":
                purp_map[p]["high_risk"] += 1
    loan_purpose_analysis = [
        {
            "loan_purpose": p,
            "count": d["count"],
            "scored_count": d["scored"],
            "exposure": round(d["exposure"], 2),
            "avg_default_prob": round(d["prob_sum"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
            "high_risk_count": d["high_risk"],
        }
        for p, d in sorted(purp_map.items(), key=lambda x: x[1]["exposure"], reverse=True)
    ]

    # 8. Employment comparison summary
    emp_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "scored": 0, "prob_sum": 0.0, "score_sum": 0, "exposure": 0.0}
    )
    for app, pred in rows:
        e = app.employment_status
        emp_map[e]["count"] += 1
        emp_map[e]["score_sum"] += app.credit_score
        emp_map[e]["exposure"] += app.loan_amount
        if pred:
            emp_map[e]["scored"] += 1
            emp_map[e]["prob_sum"] += pred.predicted_default_probability
    employment_comparison = [
        {
            "employment_status": e,
            "count": d["count"],
            "avg_default_prob": round(d["prob_sum"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
            "avg_credit_score": round(d["score_sum"] / d["count"], 1) if d["count"] else 0.0,
            "exposure": round(d["exposure"], 2),
        }
        for e, d in sorted(emp_map.items())
    ]

    # 9. Regional comparison (clearly marked Synthetic)
    reg_map: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "scored": 0, "unscored": 0, "exposure": 0.0, "prob_sum": 0.0, "high_risk": 0}
    )
    for app, pred in rows:
        r = app.region or "Central"
        reg_map[r]["count"] += 1
        reg_map[r]["exposure"] += app.loan_amount
        if pred:
            reg_map[r]["scored"] += 1
            reg_map[r]["prob_sum"] += pred.predicted_default_probability
            if pred.risk_category == "High":
                reg_map[r]["high_risk"] += 1
        else:
            reg_map[r]["unscored"] += 1

    regional_comparison = [
        {
            "region": r,
            "region_label": f"{r} (Synthetic)",
            "count": d["count"],
            "scored_count": d["scored"],
            "unscored_count": d["unscored"],
            "exposure": round(d["exposure"], 2),
            "avg_default_prob": round(d["prob_sum"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
            "high_risk_count": d["high_risk"],
            "high_risk_pct": round(d["high_risk"] / d["scored"] * 100, 2) if d["scored"] else 0.0,
        }
        for r, d in sorted(reg_map.items())
    ]

    # 10. Interactive Risk Matrix Heatmap (strictly scored applications)
    prob_tiers = ["Low", "Medium", "High"]
    impact_tiers = ["Low", "Medium", "High", "Critical"]
    matrix_counts: Dict[Tuple[str, str], Dict[str, Any]] = {
        (p, i): {"count": 0, "exposure": 0.0} for p in prob_tiers for i in impact_tiers
    }
    for app, pred in scored_rows:
        if pred.risk_category not in prob_tiers:
            continue
        p_tier = pred.risk_category
        pot_impact = app.loan_amount * 0.45
        if pot_impact >= 500000:
            i_tier = "Critical"
        elif pot_impact >= 250000:
            i_tier = "High"
        elif pot_impact >= 100000:
            i_tier = "Medium"
        else:
            i_tier = "Low"
        matrix_counts[(p_tier, i_tier)]["count"] += 1
        matrix_counts[(p_tier, i_tier)]["exposure"] += app.loan_amount

    risk_matrix_heatmap = [
        {
            "probability_tier": p,
            "impact_tier": i,
            "count": matrix_counts[(p, i)]["count"],
            "exposure": round(matrix_counts[(p, i)]["exposure"], 2),
        }
        for p in prob_tiers
        for i in impact_tiers
    ]

    return {
        "total_applications": total_applications,
        "scored_applications": scored_applications,
        "missing_predictions_count": missing_predictions_count,
        "missing_predictions_exposure": missing_predictions_exposure,
        "total_exposure": total_exposure,
        "scored_exposure": scored_exposure,
        "high_risk_exposure": high_risk_exposure,
        "average_loan_amount": average_loan_amount,
        "expected_loss_estimate": expected_loss,
        "high_exposure_threshold": high_exposure_threshold,
        "exposure_by_risk": exposure_by_risk,
        "employment_risk_analysis": employment_risk_analysis,
        "loan_vs_probability": loan_vs_probability,
        "credit_score_distribution": credit_score_distribution,
        "probability_histogram": probability_histogram,
        "income_bracket_trends": income_bracket_trends,
        "loan_purpose_analysis": loan_purpose_analysis,
        "employment_comparison": employment_comparison,
        "regional_comparison": regional_comparison,
        "risk_matrix_heatmap": risk_matrix_heatmap,
    }
