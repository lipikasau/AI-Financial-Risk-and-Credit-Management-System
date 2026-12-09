from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


AnomalyStatus = Literal["Open", "Under Review", "Resolved", "False Positive"]


class AnomalyAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    applicant_id: Optional[str] = None
    applicant_name: Optional[str] = None
    loan_amount: Optional[float] = None
    annual_income: Optional[float] = None
    anomaly_score: float
    is_potential_anomaly: bool
    detection_method: str
    flag_reasons: List[str]
    review_status: str
    reviewer_notes: Optional[str] = None
    reviewed_by: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    detected_at: datetime
    terminology_note: str = (
        "Flagged as Potential Anomaly only; requires analyst verification and does not constitute confirmed fraud."
    )


class AnomalyStatusUpdate(BaseModel):
    review_status: AnomalyStatus
    reviewer_notes: Optional[str] = Field(None, max_length=1000)


class ModelVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version: str
    algorithm: str
    dataset_version: str
    training_date: datetime
    is_active: bool
    health_status: str
    metrics: Dict[str, Any]
    global_feature_importance: List[Dict[str, Any]]
    base_value: Optional[float] = None
    documentation: Dict[str, Any]
    created_at: datetime


class DriftFeatureResult(BaseModel):
    feature: str
    baseline_mean: Optional[float] = None
    current_mean: Optional[float] = None
    psi: float
    ks_statistic: Optional[float] = None
    ks_p_value: Optional[float] = None
    status: str  # Stable | Warning | Drift Alert


class ModelDriftResponse(BaseModel):
    model_version: str
    sample_size: int
    overall_drift_status: str
    psi_thresholds: Dict[str, float]
    features: List[DriftFeatureResult]
    live_accuracy_note: str = (
        "Live production accuracy is not reported because verified post-origination default outcomes are not yet available."
    )


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sequence_no: int
    previous_hash: str
    entry_hash: str
    user_id: Optional[int]
    username: Optional[str]
    user_role: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[str]
    application_id: Optional[int]
    model_version: Optional[str]
    previous_values: Optional[Dict[str, Any]] = None
    updated_values: Optional[Dict[str, Any]] = None
    details: Optional[str] = None
    timestamp: datetime
    created_at: Optional[datetime] = None


class TamperedAuditEntry(BaseModel):
    id: int
    sequence_no: int
    action: str
    reasons: List[str]


class AuditChainVerifyResponse(BaseModel):
    valid: bool
    entries_checked: int
    first_broken_sequence_no: Optional[int] = None
    message: str
    total_entries: int
    checked_entries: int
    first_sequence_no: Optional[int] = None
    last_sequence_no: Optional[int] = None
    latest_entry_hash: Optional[str] = None
    tampered_entries: List[TamperedAuditEntry] = []


class PaginatedAuditLogsResponse(BaseModel):
    items: List[AuditLogResponse]
    total: int
    page: int
    page_size: int
