from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


AssessmentReviewStatus = Literal["Pending Human Review", "Reviewed-Agreed", "Reviewed-Overridden"]
ReviewDecision = Literal["Agree", "Override"]
RiskTier = Literal["Low", "Medium", "High"]
OverrideReasonCategory = Literal["Additional information", "Model limitation", "Policy exception"]


class ContributingFeature(BaseModel):
    feature: str
    display_name: str
    feature_value: Any
    shap_value: float
    impact_direction: str  # "increases_risk" | "reduces_risk"
    explanation: str


class PredictionRequest(BaseModel):
    application_id: Optional[int] = None
    applicant_name: Optional[str] = None
    age: Optional[int] = Field(None, ge=18, le=100)
    annual_income: Optional[float] = Field(None, gt=0)
    employment_status: Optional[str] = None
    employment_duration: Optional[float] = Field(None, ge=0)
    loan_amount: Optional[float] = Field(None, gt=0)
    loan_purpose: Optional[str] = None
    existing_debt: Optional[float] = Field(None, ge=0)
    credit_history_length: Optional[float] = Field(None, ge=0)
    previous_defaults: Optional[int] = Field(None, ge=0)
    existing_loans_count: Optional[int] = Field(None, ge=0)
    debt_to_income_ratio: Optional[float] = Field(None, ge=0)
    credit_score: Optional[int] = Field(None, ge=300, le=850)
    region: Optional[str] = "Central"
    persist: bool = True
    is_simulation: bool = False

    @model_validator(mode="after")
    def validate_inline_consistency(self):
        if self.application_id is not None:
            return self
        if self.age is not None:
            if self.employment_duration is not None and self.employment_duration > self.age - 16:
                raise ValueError(
                    f"employment_duration ({self.employment_duration}) cannot exceed age - 16 ({self.age - 16} yrs)."
                )
            if self.credit_history_length is not None and self.credit_history_length > self.age - 18:
                raise ValueError(
                    f"credit_history_length ({self.credit_history_length}) cannot exceed age - 18 ({self.age - 18} yrs)."
                )
        return self


class AssessmentReviewRequest(BaseModel):
    decision: Optional[ReviewDecision] = None
    review_status: Optional[Literal["Reviewed-Agreed", "Reviewed-Overridden"]] = None
    final_risk_tier: Optional[RiskTier] = None
    reason_category: Optional[OverrideReasonCategory] = None
    review_comment: str = Field(..., min_length=3, max_length=1000)

    @model_validator(mode="after")
    def validate_review_decision(self):
        if self.decision == "Override" or self.review_status == "Reviewed-Overridden":
            self.decision = "Override"
            self.review_status = "Reviewed-Overridden"
            if not self.final_risk_tier:
                raise ValueError("Overriding a model prediction requires selecting a final risk tier (Low, Medium, or High).")
            if not self.reason_category:
                raise ValueError(
                    "Overriding a model prediction requires a reason category (Additional information, Model limitation, or Policy exception)."
                )
            if len(self.review_comment.strip()) < 15:
                raise ValueError("Overriding a model prediction requires a review comment of at least 15 characters.")
        elif self.decision == "Agree" or self.review_status == "Reviewed-Agreed":
            self.decision = "Agree"
            self.review_status = "Reviewed-Agreed"
        else:
            raise ValueError("Provide decision ('Agree' or 'Override') or review_status ('Reviewed-Agreed' or 'Reviewed-Overridden').")
        return self


class CreditPredictionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    assessment_id: Optional[str] = None
    application_id: int
    applicant_id: Optional[str] = None
    applicant_name: Optional[str] = None

    # Separated statuses: Application workflow status vs Independent Assessment Review status
    application_status: str = "Pending Review"
    assessment_review_status: str = "Pending Human Review"
    human_review_status: str = "Pending Human Review"  # Kept in sync with assessment_review_status
    review_decision: Optional[str] = None
    final_risk_tier: Optional[str] = None
    override_reason_category: Optional[str] = None
    review_comment: Optional[str] = None
    reviewer_id: Optional[int] = None
    reviewed_by_username: Optional[str] = None
    reviewed_at: Optional[datetime] = None

    run_by_id: Optional[int] = None
    run_by_username: Optional[str] = None
    is_seeded: bool = False
    is_simulation: bool = False
    rescored_from_id: Optional[int] = None
    rescore_label: Optional[str] = None

    model_version: str
    predicted_default_probability: float
    predicted_class: int
    risk_category: str
    top_contributing_features: List[ContributingFeature]
    base_value: Optional[float] = None
    baseline_probability: Optional[float] = None
    final_log_odds: Optional[float] = None
    shap_output_scale: str = "log_odds"
    total_shap_adjustment: Optional[float] = None
    threshold_config: Dict[str, float]
    applicant_profile: Optional[Dict[str, Any]] = None
    status: str
    predicted_at: datetime
    created_at: datetime
    decision_support_notice: str = (
        "Decision-support estimate only. Configurable risk thresholds are not banking standards; mandatory human credit officer review is required."
    )
    causation_disclaimer: str = (
        "SHAP values represent statistical feature contributions to the model's prediction, not causal proof."
    )


class PaginatedPredictionsResponse(BaseModel):
    items: List[CreditPredictionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int = 1
    available_model_versions: List[str] = []


class IndividualPdfExportRequest(BaseModel):
    assessment_id: Optional[str] = "ASM-SIM"
    applicant_id: Optional[str] = "SIMULATION"
    applicant_name: str = "What-If Simulation"
    human_review_status: str = "Pending Human Review"
    application_status: str = "Simulation"
    model_version: str
    predicted_default_probability: float
    risk_category: str
    base_value: Optional[float] = None
    baseline_probability: Optional[float] = None
    final_log_odds: Optional[float] = None
    shap_output_scale: str = "log_odds"
    is_simulation: bool = True
    threshold_config: Dict[str, float] = {}
    top_contributing_features: List[ContributingFeature] = []
    applicant_profile: Optional[Dict[str, Any]] = None
    predicted_at: Optional[datetime] = None
