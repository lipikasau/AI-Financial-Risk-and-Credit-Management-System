from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database.base import Base


class LoanApplication(Base):
    __tablename__ = "loan_applications"

    id = Column(Integer, primary_key=True, index=True)
    applicant_id = Column(String(40), unique=True, nullable=False, index=True)
    applicant_name = Column(String(120), nullable=False, index=True)
    age = Column(Integer, nullable=False)
    annual_income = Column(Float, nullable=False)
    employment_status = Column(String(50), nullable=False, index=True)
    employment_duration = Column(Float, nullable=False)
    loan_amount = Column(Float, nullable=False)
    loan_purpose = Column(String(80), nullable=False, index=True)
    existing_debt = Column(Float, nullable=False)
    credit_history_length = Column(Float, nullable=False)
    previous_defaults = Column(Integer, nullable=False, default=0)
    existing_loans_count = Column(Integer, nullable=False, default=0)
    debt_to_income_ratio = Column(Float, nullable=False)
    credit_score = Column(Integer, nullable=False, index=True)
    region = Column(String(40), nullable=False, default="Central", index=True)

    # Human-reviewed workflow status (never auto-decided for real loans)
    application_status = Column(String(40), nullable=False, default="Pending Review", index=True)

    # Optional ground-truth label ONLY for offline synthetic/historical evaluation
    actual_default_label = Column(Integer, nullable=True)
    is_synthetic = Column(Boolean, nullable=False, default=True)

    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    creator = relationship("User", back_populates="applications")
    predictions = relationship("CreditPrediction", back_populates="application", passive_deletes=True)
    anomaly_alerts = relationship("AnomalyAlert", back_populates="application", cascade="all, delete-orphan")
    risk_assessments = relationship("RiskAssessment", back_populates="application", cascade="all, delete-orphan")
    reviews = relationship("ApplicationReview", back_populates="application", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_loan_app_status_created", "application_status", "created_at"),
        Index("ix_loan_app_emp_purpose", "employment_status", "loan_purpose"),
    )


class ApplicationReview(Base):
    __tablename__ = "application_reviews"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    previous_status = Column(String(40), nullable=False)
    new_status = Column(String(40), nullable=False)
    decision_rationale = Column(Text, nullable=False)
    override_model_risk = Column(Boolean, nullable=False, default=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    application = relationship("LoanApplication", back_populates="reviews")
    reviewer = relationship("User")
