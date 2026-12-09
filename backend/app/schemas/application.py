from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


EmploymentStatus = Literal["Employed", "Self-Employed", "Contract", "Unemployed", "Retired"]
LoanPurpose = Literal[
    "Debt Consolidation",
    "Home Improvement",
    "Business",
    "Education",
    "Personal",
    "Auto",
    "Medical",
]
ApplicationStatus = Literal["Pending Review", "Under Review", "Approved", "Rejected"]
RegionType = Literal["North", "South", "East", "West", "Central"]


class LoanApplicationBase(BaseModel):
    applicant_id: Optional[str] = Field(None, min_length=3, max_length=40)
    applicant_name: str = Field(..., min_length=2, max_length=120)
    age: int = Field(..., ge=18, le=100)
    annual_income: float = Field(..., gt=0, le=50_000_000)
    employment_status: EmploymentStatus
    employment_duration: float = Field(..., ge=0, le=60)
    loan_amount: float = Field(..., gt=0, le=20_000_000)
    loan_purpose: LoanPurpose
    existing_debt: float = Field(..., ge=0, le=50_000_000)
    credit_history_length: float = Field(..., ge=0, le=70)
    previous_defaults: int = Field(..., ge=0, le=30)
    existing_loans_count: int = Field(..., ge=0, le=50)
    debt_to_income_ratio: float = Field(..., ge=0, le=5.0)
    credit_score: int = Field(..., ge=300, le=850)
    region: RegionType = "Central"

    @field_validator("applicant_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Applicant name must contain at least 2 non-space characters.")
        return cleaned


class LoanApplicationCreate(LoanApplicationBase):
    application_status: ApplicationStatus = "Pending Review"


class LoanApplicationUpdate(BaseModel):
    applicant_name: Optional[str] = Field(None, min_length=2, max_length=120)
    age: Optional[int] = Field(None, ge=18, le=100)
    annual_income: Optional[float] = Field(None, gt=0, le=50_000_000)
    employment_status: Optional[EmploymentStatus] = None
    employment_duration: Optional[float] = Field(None, ge=0, le=60)
    loan_amount: Optional[float] = Field(None, gt=0, le=20_000_000)
    loan_purpose: Optional[LoanPurpose] = None
    existing_debt: Optional[float] = Field(None, ge=0, le=50_000_000)
    credit_history_length: Optional[float] = Field(None, ge=0, le=70)
    previous_defaults: Optional[int] = Field(None, ge=0, le=30)
    existing_loans_count: Optional[int] = Field(None, ge=0, le=50)
    debt_to_income_ratio: Optional[float] = Field(None, ge=0, le=5.0)
    credit_score: Optional[int] = Field(None, ge=300, le=850)
    region: Optional[RegionType] = None
    application_status: Optional[ApplicationStatus] = None
    decision_rationale: Optional[str] = Field(None, max_length=1000)
    override_model_risk: bool = False


class ApplicationReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    reviewer_id: Optional[int]
    previous_status: str
    new_status: str
    decision_rationale: str
    override_model_risk: bool
    reviewed_at: datetime


class LoanApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    applicant_id: str
    applicant_name: str
    age: int
    annual_income: float
    employment_status: str
    employment_duration: float
    loan_amount: float
    loan_purpose: str
    existing_debt: float
    credit_history_length: float
    previous_defaults: int
    existing_loans_count: int
    debt_to_income_ratio: float
    credit_score: int
    region: str
    application_status: str
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime
    latest_risk_category: Optional[str] = None
    latest_default_probability: Optional[float] = None
    latest_anomaly_status: Optional[str] = None


class LoanApplicationDetailResponse(LoanApplicationResponse):
    reviews: List[ApplicationReviewResponse] = []


class PaginatedApplicationsResponse(BaseModel):
    items: List[LoanApplicationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
