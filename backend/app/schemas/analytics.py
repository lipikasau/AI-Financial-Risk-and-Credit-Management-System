from typing import Any, Dict, List
from pydantic import BaseModel


class KPISummary(BaseModel):
    total_applications: int
    approved_applications: int
    rejected_applications: int
    pending_review_applications: int
    high_risk_applications: int
    medium_risk_applications: int
    low_risk_applications: int
    unscored_applications: int = 0
    scored_applications: int = 0
    total_loan_exposure: float = 0.0
    high_risk_loan_exposure: float = 0.0
    average_loan_amount: float = 0.0
    average_default_probability: float
    model_accuracy: float
    model_roc_auc: float
    model_default_recall: float
    open_anomaly_alerts: int


class OverviewAnalyticsResponse(BaseModel):
    kpis: KPISummary
    approval_distribution: List[Dict[str, Any]]
    risk_distribution: List[Dict[str, Any]]
    monthly_trends: List[Dict[str, Any]]
    risk_by_employment: List[Dict[str, Any]]
    loan_vs_probability: List[Dict[str, Any]]
    credit_score_distribution: List[Dict[str, Any]]
    regional_risk: List[Dict[str, Any]]


class PortfolioAnalyticsResponse(BaseModel):
    total_applications: int
    scored_applications: int
    missing_predictions_count: int
    missing_predictions_exposure: float
    total_exposure: float
    scored_exposure: float
    high_risk_exposure: float
    average_loan_amount: float
    expected_loss_estimate: float
    high_exposure_threshold: float
    exposure_by_risk: List[Dict[str, Any]]
    employment_risk_analysis: List[Dict[str, Any]]
    loan_vs_probability: List[Dict[str, Any]]
    credit_score_distribution: List[Dict[str, Any]]
    probability_histogram: List[Dict[str, Any]]
    income_bracket_trends: List[Dict[str, Any]]
    loan_purpose_analysis: List[Dict[str, Any]]
    employment_comparison: List[Dict[str, Any]]
    regional_comparison: List[Dict[str, Any]]
    risk_matrix_heatmap: List[Dict[str, Any]]
