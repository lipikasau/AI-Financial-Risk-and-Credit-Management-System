import csv
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
from typing import Any, Dict, List

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from sqlalchemy.orm import Session

from app.analytics.service import get_overview_analytics, get_portfolio_analytics
from app.ml.predictor import format_inr_indian
from app.models.governance import AnomalyAlert
from app.models.loan_application import LoanApplication
from app.models.prediction import CreditPrediction, ModelVersion


def build_report_summary_data(db: Session) -> Dict[str, Any]:
    """Assemble executive risk report data directly from database and model outputs."""
    overview = get_overview_analytics(db)
    portfolio = get_portfolio_analytics(db)

    active_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.training_date.desc())
        .first()
    )

    # Top 15 high-risk applications (strictly excluding simulations)
    high_risk_rows = (
        db.query(LoanApplication, CreditPrediction)
        .join(CreditPrediction, CreditPrediction.application_id == LoanApplication.id)
        .filter(
            CreditPrediction.risk_category == "High",
            CreditPrediction.status == "success",
            CreditPrediction.is_simulation.is_(False),
            ~LoanApplication.applicant_id.startswith("SIM-"),
        )
        .order_by(CreditPrediction.predicted_default_probability.desc())
        .limit(15)
        .all()
    )
    high_risk_summary = [
        {
            "applicant_id": app.applicant_id,
            "applicant_name": app.applicant_name,
            "loan_amount": round(app.loan_amount, 2),
            "annual_income": round(app.annual_income, 2),
            "credit_score": app.credit_score,
            "dti": app.debt_to_income_ratio,
            "predicted_prob": round(pred.predicted_default_probability, 4),
            "status": app.application_status,
        }
        for app, pred in high_risk_rows
    ]

    # Anomaly summary
    total_anomalies = db.query(AnomalyAlert).count()
    anom_by_status = {}
    for status_name in ["Open", "Under Review", "Resolved", "False Positive"]:
        anom_by_status[status_name] = (
            db.query(AnomalyAlert).filter(AnomalyAlert.review_status == status_name).count()
        )

    global_importance = active_model.global_feature_importance[:6] if active_model else []
    model_metrics = active_model.metrics if active_model else {}

    kpis = overview["kpis"]
    recommended_controls = [
        "Enforce mandatory secondary analyst sign-off for High-Risk predictions (PD >= configured threshold) and large exposure tiers.",
        "Require income and debt verification documents whenever Isolation Forest or rule checks flag Potential Anomaly (e.g., loan-to-income > 1.8x).",
        "Monitor Population Stability Index (PSI) monthly across Debt-to-Income Ratio, Credit Score, and Loan Amount to catch distribution shifts early.",
        "Maintain immutable audit trails for all manual risk overrides and periodic recalibration of decision-support thresholds.",
    ]

    disclaimers = [
        "All dataset records and analytical figures in this demonstration are 100% synthetic and do not reflect real customer or banking data.",
        "Risk categories (Low, Medium, High) rely on configurable thresholds (0.30 / 0.65) for illustration and do not represent regulatory banking standards.",
        "Model predictions are decision-support outputs only; human credit officer review is required before any lending decision.",
        "SHAP feature attributions represent statistical contributions to model output, not causal relationships.",
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "kpis": kpis,
        "total_exposure": portfolio["total_exposure"],
        "expected_loss_estimate": portfolio["expected_loss_estimate"],
        "risk_distribution": overview["risk_distribution"],
        "high_risk_summary": high_risk_summary,
        "model_version": active_model.version if active_model else "N/A",
        "model_algorithm": active_model.algorithm if active_model else "N/A",
        "model_evaluation": {
            "accuracy": model_metrics.get("accuracy", 0.0),
            "precision": model_metrics.get("precision", 0.0),
            "recall": model_metrics.get("recall", 0.0),
            "f1_score": model_metrics.get("f1_score", 0.0),
            "roc_auc": model_metrics.get("roc_auc", 0.0),
            "pr_auc": model_metrics.get("pr_auc", 0.0),
        },
        "anomaly_summary": {
            "total_flagged": total_anomalies,
            "by_status": anom_by_status,
        },
        "top_risk_factors": global_importance,
        "recommended_controls": recommended_controls,
        "disclaimers": disclaimers,
    }


def _safe_text(text: str) -> str:
    return text.encode("latin-1", "replace").decode("latin-1")


class CreditGuardPDF(FPDF):
    def header(self):
        self.set_fill_color(15, 23, 42)
        self.rect(0, 0, 210, 22, "F")
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(255, 255, 255)
        self.set_xy(12, 6)
        self.cell(
            0,
            6,
            "CreditGuard AI - Credit Risk & Governance Executive Report",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        self.set_font("Helvetica", "", 8)
        self.set_text_color(148, 163, 184)
        self.set_x(12)
        self.cell(
            0,
            5,
            "Intelligent Credit Risk Assessment & Monitoring | Synthetic Portfolio Demonstration",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )
        self.ln(6)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 10, f"CreditGuard AI | Confidential Risk Consulting Demonstration | Page {self.page_no()}", align="C")


def generate_pdf_report(summary: Dict[str, Any], save_path: Path | None = None) -> bytes:
    """Render a clean executive PDF report using fpdf2."""
    pdf = CreditGuardPDF()
    pdf.set_left_margin(12)
    pdf.set_right_margin(12)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_xy(pdf.l_margin, 28)

    def section_title(title: str):
        pdf.ln(3)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(15, 23, 42)
        pdf.set_fill_color(241, 245, 249)
        pdf.cell(
            pdf.epw,
            8,
            _safe_text(f"  {title}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            fill=True,
        )
        pdf.ln(2)

    kpis = summary["kpis"]
    eval_m = summary["model_evaluation"]
    anom = summary["anomaly_summary"]

    # 1. Executive Summary
    section_title("1. Executive Summary")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(30, 41, 59)
    exec_text = (
        f"Report Generated (UTC): {summary['generated_at']}\n"
        f"Active Risk Model: {summary['model_algorithm']} ({summary['model_version']})\n"
        f"Total Applications Analysed: {kpis['total_applications']:,} | "
        f"Approved: {kpis['approved_applications']:,} | Rejected: {kpis['rejected_applications']:,} | "
        f"Pending Review: {kpis['pending_review_applications']:,}\n"
        f"Portfolio Exposure: INR {summary['total_exposure']:,.2f} | "
        f"Illustrative Expected Loss (45% LGD proxy): INR {summary['expected_loss_estimate']:,.2f}\n"
        f"Average Predicted Default Probability: {kpis['average_default_probability'] * 100:.2f}%"
    )
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 5.5, _safe_text(exec_text))

    # 2. Risk Distribution
    section_title("2. Portfolio Credit Risk Distribution")
    pdf.set_font("Helvetica", "", 9.5)
    for row in summary["risk_distribution"]:
        pct = (row["count"] / kpis["total_applications"] * 100) if kpis["total_applications"] else 0.0
        pdf.set_x(pdf.l_margin)
        pdf.cell(
            pdf.epw,
            6,
            _safe_text(f"- {row['risk_category']} Risk: {row['count']:,} applications ({pct:.1f}%)"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

    # 3. Model Evaluation
    section_title("3. Model Evaluation Metrics (Held-Out Test Set)")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        5.5,
        _safe_text(
            f"Accuracy: {eval_m['accuracy']:.4f} | Precision (Default): {eval_m['precision']:.4f} | "
            f"Recall (Default): {eval_m['recall']:.4f} | F1-Score: {eval_m['f1_score']:.4f} | "
            f"ROC-AUC: {eval_m['roc_auc']:.4f} | PR-AUC: {eval_m['pr_auc']:.4f}"
        ),
    )

    # 4. Top SHAP Risk Factors
    section_title("4. Identified Global Risk Drivers (SHAP Importance)")
    pdf.set_font("Helvetica", "", 9.5)
    for item in summary["top_risk_factors"]:
        pdf.set_x(pdf.l_margin)
        pdf.cell(
            pdf.epw,
            5.5,
            _safe_text(
                f"- {item['display_name']}: mean |SHAP| = {item['mean_abs_shap']:.4f} "
                f"(avg directional shift: {item['mean_signed_shap']:+.4f})"
            ),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
        )

    # 5. Anomaly Detection Summary
    section_title("5. Potential Anomaly Detection Summary")
    pdf.set_font("Helvetica", "", 9.5)
    status_str = " | ".join(f"{k}: {v}" for k, v in anom["by_status"].items())
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        5.5,
        _safe_text(
            f"Total Potential Anomalies Flagged: {anom['total_flagged']:,}\n"
            f"Review Breakdown -> {status_str}\n"
            "Note: Flagged alerts indicate statistical or rule-based deviations ('Potential Anomaly') and do not represent confirmed fraud."
        ),
    )

    # 6. High-Risk Applications Sample
    section_title("6. Top High-Risk Applications Requiring Enhanced Review")
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.cell(28, 6, "Applicant ID", border=1)
    pdf.cell(44, 6, "Name", border=1)
    pdf.cell(28, 6, "Loan (INR)", border=1)
    pdf.cell(22, 6, "Score", border=1)
    pdf.cell(24, 6, "Pred PD", border=1)
    pdf.cell(34, 6, "Status", border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font("Helvetica", "", 8.5)
    if summary["high_risk_summary"]:
        for item in summary["high_risk_summary"][:10]:
            pdf.set_x(pdf.l_margin)
            pdf.cell(28, 6, _safe_text(str(item["applicant_id"])), border=1)
            pdf.cell(44, 6, _safe_text(str(item["applicant_name"])[:22]), border=1)
            pdf.cell(28, 6, f"INR {item['loan_amount']:,.0f}", border=1)
            pdf.cell(22, 6, str(item["credit_score"]), border=1)
            pdf.cell(24, 6, f"{item['predicted_prob']*100:.1f}%", border=1)
            pdf.cell(34, 6, _safe_text(str(item["status"])), border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.set_x(pdf.l_margin)
        pdf.cell(180, 6, "No high-risk applications recorded in current sample.", border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # 7. Recommended Internal Control Improvements
    section_title("7. Recommended Control Improvements")
    pdf.set_font("Helvetica", "", 9.5)
    for idx, rec in enumerate(summary["recommended_controls"], start=1):
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.2, _safe_text(f"{idx}. {rec}"))

    # 8. Limitations & Disclaimers
    section_title("8. Limitations & Governance Disclaimers")
    pdf.set_font("Helvetica", "", 9)
    for disc in summary["disclaimers"]:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.0, _safe_text(f"- {disc}"))

    pdf_bytes = bytes(pdf.output())
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_bytes(pdf_bytes)
    return pdf_bytes


def generate_csv_report(db: Session, save_path: Path | None = None) -> str:
    """Export application-level credit risk & anomaly summary as CSV."""
    rows = (
        db.query(LoanApplication, CreditPrediction, AnomalyAlert)
        .outerjoin(
            CreditPrediction,
            (CreditPrediction.application_id == LoanApplication.id) & CreditPrediction.is_simulation.is_(False),
        )
        .outerjoin(AnomalyAlert, AnomalyAlert.application_id == LoanApplication.id)
        .filter(~LoanApplication.applicant_id.startswith("SIM-"))
        .order_by(LoanApplication.id.asc())
        .all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "applicant_id",
            "applicant_name",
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
            "debt_to_income_ratio",
            "credit_score",
            "region",
            "application_status",
            "predicted_default_probability",
            "risk_category",
            "anomaly_score",
            "anomaly_review_status",
            "created_at",
        ]
    )

    seen_app_ids = set()
    for app, pred, anom in rows:
        if app.id in seen_app_ids:
            continue
        seen_app_ids.add(app.id)
        writer.writerow(
            [
                app.applicant_id,
                app.applicant_name,
                app.age,
                app.annual_income,
                app.employment_status,
                app.employment_duration,
                app.loan_amount,
                app.loan_purpose,
                app.existing_debt,
                app.credit_history_length,
                app.previous_defaults,
                app.existing_loans_count,
                app.debt_to_income_ratio,
                app.credit_score,
                app.region,
                app.application_status,
                round(pred.predicted_default_probability, 5) if pred else "",
                pred.risk_category if pred else "",
                round(anom.anomaly_score, 4) if anom else "",
                anom.review_status if anom else "",
                app.created_at.isoformat() if app.created_at else "",
            ]
        )

    csv_text = output.getvalue()
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(csv_text, encoding="utf-8")
    return csv_text


def _format_ist(iso_val: Any) -> str:
    if not iso_val:
        return "N/A"
    try:
        dt = datetime.fromisoformat(str(iso_val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ist_dt = dt.astimezone(timezone(timedelta(hours=5, minutes=30)))
        return ist_dt.strftime("%d %b %Y, %I:%M:%S %p IST")
    except Exception:
        return str(iso_val)


def generate_individual_assessment_pdf(
    assessment_data: Dict[str, Any],
    save_path: Path | None = None,
) -> bytes:
    """Render an individual applicant Credit Risk Assessment PDF report using fpdf2."""
    pdf = CreditGuardPDF()
    pdf.set_left_margin(12)
    pdf.set_right_margin(12)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    is_sim = (
        bool(assessment_data.get("is_simulation"))
        or str(assessment_data.get("assessment_id", "")).startswith("ASM-SIM")
        or assessment_data.get("applicant_id") == "SIMULATION"
    )
    if is_sim:
        with pdf.rotation(45, x=105, y=155):
            pdf.set_font("Helvetica", "B", 60)
            pdf.set_text_color(220, 226, 235)
            pdf.text(42, 165, "SIMULATION")

    pdf.set_xy(pdf.l_margin, 28)

    def section_title(title: str):
        pdf.ln(3)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(15, 23, 42)
        pdf.set_fill_color(241, 245, 249)
        pdf.cell(
            pdf.epw,
            8,
            _safe_text(f"  {title}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            fill=True,
        )
        pdf.ln(2)

    section_title("1. Individual Credit Risk Assessment Summary")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(30, 41, 59)

    thresh = assessment_data.get("threshold_config") or {}
    low_max = float(thresh.get("low_max", 0.30)) * 100
    med_max = float(thresh.get("medium_max", 0.65)) * 100
    prob_pct = float(assessment_data.get("predicted_default_probability", 0.0)) * 100
    base_val = assessment_data.get("base_value")
    scale = assessment_data.get("shap_output_scale", "probability")

    header_block = (
        f"Assessment ID: {assessment_data.get('assessment_id', 'N/A')} | "
        f"Model Version: {assessment_data.get('model_version', 'N/A')} | "
        f"Run By: {assessment_data.get('run_by_username', 'N/A')}\n"
        f"Applicant: {assessment_data.get('applicant_name', 'N/A')} "
        f"({assessment_data.get('applicant_id', 'N/A')})\n"
        f"Prediction Timestamp (IST): {_format_ist(assessment_data.get('predicted_at'))}\n"
        f"Predicted Default Probability: {prob_pct:.2f}% | "
        f"Risk Category: {assessment_data.get('risk_category', 'N/A')}\n"
        f"Assessment Review Status: {assessment_data.get('assessment_review_status', 'Pending Human Review')} | "
        f"Application Status: {assessment_data.get('application_status', 'Pending Review')}\n"
        f"Configurable Thresholds (Non-Standard): Low < {low_max:.0f}% | "
        f"Medium {low_max:.0f}%-{med_max:.0f}% | High >= {med_max:.0f}%"
    )
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 5.5, _safe_text(header_block))

    profile = assessment_data.get("applicant_profile") or {}
    if profile:
        section_title("2. Applicant Financial Profile (Synthetic Data - INR)")
        pdf.set_font("Helvetica", "", 9.5)
        prof_text = (
            f"Age: {profile.get('age', 'N/A')} yrs | "
            f"Employment: {profile.get('employment_status', 'N/A')} "
            f"({float(profile.get('employment_duration') or 0):.1f} yrs)\n"
            f"Annual Income: {format_inr_indian(profile.get('annual_income') or 0)} | "
            f"Loan Amount: {format_inr_indian(profile.get('loan_amount') or 0)} | "
            f"Existing Debt: {format_inr_indian(profile.get('existing_debt') or 0)}\n"
            f"Credit Score: {profile.get('credit_score', 'N/A')} | "
            f"Credit History: {float(profile.get('credit_history_length') or 0):.1f} yrs | "
            f"Previous Defaults: {profile.get('previous_defaults', 'N/A')} | "
            f"DTI Ratio: {float(profile.get('debt_to_income_ratio') or 0) * 100:.2f}%"
        )
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.5, _safe_text(prof_text))

    section_title("3. SHAP Feature Contributions & Scale Reconciliation")
    pdf.set_font("Helvetica", "", 9.5)
    features = assessment_data.get("top_contributing_features") or []
    if base_val is not None:
        if scale == "log_odds":
            net_lo = sum(float(f.get("shap_value", 0.0)) for f in features)
            final_lo = float(base_val) + net_lo
            import math
            base_p = (1.0 / (1.0 + math.exp(-float(base_val)))) * 100
            final_p = (1.0 / (1.0 + math.exp(-final_lo))) * 100
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                5.5,
                _safe_text(
                    f"Output Scale: Log-Odds | Baseline: {float(base_val):.4f} log-odds (p = {base_p:.2f}%) | "
                    f"Net SHAP: {net_lo:+.4f} log-odds | Final: {final_lo:.4f} log-odds (p = {final_p:.2f}%)"
                ),
            )
        else:
            net_adj = (float(assessment_data.get("predicted_default_probability", 0.0)) - float(base_val)) * 100
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                5.5,
                _safe_text(
                    f"Output Scale: Probability (%) | Baseline Prediction: {float(base_val)*100:.2f}% | "
                    f"Net SHAP Adjustment: {net_adj:+.2f} pp | Final Prediction: {prob_pct:.2f}%"
                ),
            )
        pdf.ln(1)
    for f in features:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.2, _safe_text(f"- {f.get('explanation', '')}"))

    section_title("4. Governance & Methodology Disclaimers")
    pdf.set_font("Helvetica", "", 9)
    disclaimers = [
        "Decision-Support Notice: Predictions never automatically approve or reject loans. Mandatory human credit analyst review is required.",
        "SHAP Correlation Notice: Feature contributions quantify statistical model sensitivity, not causal relationships.",
        "Synthetic Data Notice: Applicant attributes and INR figures are synthetic and do not represent actual banking customers.",
    ]
    for d in disclaimers:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.0, _safe_text(f"- {d}"))

    pdf_bytes = bytes(pdf.output())
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_bytes(pdf_bytes)
    return pdf_bytes
