from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DDL, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, event, inspect
from sqlalchemy.orm import relationship, validates

from app.database.base import Base


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True, index=True)
    version = Column(String(40), unique=True, nullable=False, index=True)
    algorithm = Column(String(80), nullable=False)
    dataset_version = Column(String(80), nullable=False)
    training_date = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    health_status = Column(String(32), nullable=False, default="Healthy")
    metrics = Column(JSON, nullable=False, default=dict)
    feature_baseline = Column(JSON, nullable=False, default=dict)
    global_feature_importance = Column(JSON, nullable=False, default=list)
    base_value = Column(Float, nullable=True)
    artifact_path = Column(String(255), nullable=False)
    documentation = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    predictions = relationship("CreditPrediction", back_populates="model_version")


class CreditPrediction(Base):
    __tablename__ = "credit_predictions"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    model_version_id = Column(Integer, ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False, index=True)
    predicted_default_probability = Column(Float, nullable=False, index=True)
    predicted_class = Column(Integer, nullable=False)
    risk_category = Column(String(20), nullable=False, index=True)  # Low | Medium | High
    top_contributing_features = Column(JSON, nullable=False, default=list)
    base_value = Column(Float, nullable=True)
    threshold_config = Column(JSON, nullable=False, default=dict)
    status = Column(String(24), nullable=False, default="success")  # success | failed
    error_message = Column(Text, nullable=True)
    missing_inputs_count = Column(Integer, nullable=False, default=0)
    is_seeded = Column(Boolean, nullable=False, default=False, index=True)
    is_simulation = Column(Boolean, nullable=False, default=False, index=True)
    rescored_from_id = Column(Integer, ForeignKey("credit_predictions.id", ondelete="SET NULL"), nullable=True, index=True)
    rescore_label = Column(String(120), nullable=True)

    # Initial assessment review workflow snapshot (updates are appended to assessment_reviews)
    assessment_review_status = Column(
        String(40), nullable=False, default="Pending Human Review", index=True
    )  # Pending Human Review | Reviewed-Agreed | Reviewed-Overridden | N/A - Simulation
    review_comment = Column(Text, nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    predicted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    predicted_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    @validates("created_at")
    def _validate_write_once_created_at(self, key, value):
        current = getattr(self, key, None)
        if current is not None and inspect(self).has_identity and value != current:
            raise ValueError("CreditPrediction.created_at is write-once and cannot be updated.")
        return value

    application = relationship("LoanApplication", back_populates="predictions")
    model_version = relationship("ModelVersion", back_populates="predictions")
    predictor = relationship("User", foreign_keys=[predicted_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])
    assessment_reviews = relationship(
        "AssessmentReview", back_populates="prediction", passive_deletes=True
    )

    __table_args__ = (
        Index("ix_pred_risk_date", "risk_category", "predicted_at"),
    )


class AssessmentReview(Base):
    """Append-only human review decisions for CreditPrediction assessments."""

    __tablename__ = "assessment_reviews"

    id = Column(Integer, primary_key=True, index=True)
    prediction_id = Column(Integer, ForeignKey("credit_predictions.id", ondelete="CASCADE"), nullable=False, index=True)
    decision = Column(String(20), nullable=False, default="Agree", server_default="Agree")
    review_status = Column(String(40), nullable=False, index=True)
    final_risk_tier = Column(String(20), nullable=True, index=True)
    override_reason_category = Column(String(64), nullable=True)
    review_comment = Column(Text, nullable=False)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    prediction = relationship("CreditPrediction", back_populates="assessment_reviews")
    reviewer = relationship("User")


def _reject_append_only_mutation(mapper, connection, target):
    raise RuntimeError(f"{target.__class__.__name__} is append-only; UPDATE and DELETE are prohibited in application code.")


event.listen(CreditPrediction, "before_update", _reject_append_only_mutation)
event.listen(CreditPrediction, "before_delete", _reject_append_only_mutation)
event.listen(AssessmentReview, "before_update", _reject_append_only_mutation)
event.listen(AssessmentReview, "before_delete", _reject_append_only_mutation)

_SQLITE_PREDICTION_WRITE_ONCE_TRIGGER = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_credit_predictions_write_once
    BEFORE UPDATE ON credit_predictions
    FOR EACH ROW
    WHEN NEW.created_at IS NOT OLD.created_at
      OR NEW.predicted_at IS NOT OLD.predicted_at
      OR NEW.model_version_id IS NOT OLD.model_version_id
      OR NEW.predicted_default_probability IS NOT OLD.predicted_default_probability
      OR NEW.risk_category IS NOT OLD.risk_category
    BEGIN
        SELECT RAISE(ABORT, 'credit_predictions is append-only; created_at is write-once and updates are prohibited');
    END;
    """
).execute_if(dialect="sqlite")

_SQLITE_REVIEW_WRITE_ONCE_TRIGGER = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_assessment_reviews_write_once
    BEFORE UPDATE ON assessment_reviews
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'assessment_reviews is append-only and updates are prohibited');
    END;
    """
).execute_if(dialect="sqlite")

event.listen(CreditPrediction.__table__, "after_create", _SQLITE_PREDICTION_WRITE_ONCE_TRIGGER)
event.listen(AssessmentReview.__table__, "after_create", _SQLITE_REVIEW_WRITE_ONCE_TRIGGER)

_PG_PREDICTION_WRITE_ONCE_TRIGGER = DDL(
    """
    CREATE OR REPLACE FUNCTION fn_credit_predictions_write_once() RETURNS TRIGGER AS $$
    BEGIN
        IF NEW.created_at IS DISTINCT FROM OLD.created_at
           OR NEW.predicted_at IS DISTINCT FROM OLD.predicted_at
           OR NEW.model_version_id IS DISTINCT FROM OLD.model_version_id
           OR NEW.predicted_default_probability IS DISTINCT FROM OLD.predicted_default_probability
           OR NEW.risk_category IS DISTINCT FROM OLD.risk_category THEN
            RAISE EXCEPTION 'credit_predictions is append-only; created_at is write-once and updates are prohibited';
        END IF;
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;
    DROP TRIGGER IF EXISTS trg_credit_predictions_write_once ON credit_predictions;
    CREATE TRIGGER trg_credit_predictions_write_once
    BEFORE UPDATE ON credit_predictions
    FOR EACH ROW EXECUTE FUNCTION fn_credit_predictions_write_once();
    """
).execute_if(dialect="postgresql")

event.listen(CreditPrediction.__table__, "after_create", _PG_PREDICTION_WRITE_ONCE_TRIGGER)


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    prediction_id = Column(Integer, ForeignKey("credit_predictions.id", ondelete="SET NULL"), nullable=True)
    probability_score = Column(Float, nullable=False)
    potential_financial_impact = Column(Float, nullable=False)
    impact_tier = Column(String(24), nullable=False)  # Low | Medium | High | Critical
    risk_category = Column(String(24), nullable=False)
    matrix_quadrant = Column(String(40), nullable=False)
    recommended_action = Column(String(80), nullable=False)
    notes = Column(Text, nullable=True)
    assessed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    application = relationship("LoanApplication", back_populates="risk_assessments")
    prediction = relationship("CreditPrediction")
