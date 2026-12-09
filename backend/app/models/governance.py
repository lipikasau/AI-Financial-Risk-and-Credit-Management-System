from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DDL, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, event, inspect
from sqlalchemy.orm import relationship, validates

from app.database.base import Base


class AnomalyAlert(Base):
    __tablename__ = "anomaly_alerts"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    anomaly_score = Column(Float, nullable=False, index=True)
    is_potential_anomaly = Column(Boolean, nullable=False, default=True, index=True)
    detection_method = Column(String(64), nullable=False, default="IsolationForest+Statistical")
    flag_reasons = Column(JSON, nullable=False, default=list)
    review_status = Column(String(32), nullable=False, default="Open", index=True)  # Open | Under Review | Resolved | False Positive
    reviewer_notes = Column(Text, nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    detected_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    application = relationship("LoanApplication", back_populates="anomaly_alerts")
    reviewer = relationship("User")

    __table_args__ = (
        Index("ix_anomaly_status_score", "review_status", "anomaly_score"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    sequence_no = Column(Integer, nullable=False, unique=True, index=True)
    previous_hash = Column(String(64), nullable=False)
    entry_hash = Column(String(64), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username = Column(String(64), nullable=True)
    user_role = Column(String(32), nullable=True, index=True)
    action = Column(String(80), nullable=False, index=True)
    entity_type = Column(String(64), nullable=False, index=True)
    entity_id = Column(String(64), nullable=True, index=True)
    application_id = Column(Integer, nullable=True, index=True)
    model_version = Column(String(40), nullable=True)
    previous_values = Column(JSON, nullable=True)
    updated_values = Column(JSON, nullable=True)
    ip_address = Column(String(64), nullable=True)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)

    @validates("created_at")
    def _validate_write_once_created_at(self, key, value):
        current = getattr(self, key, None)
        if current is not None and inspect(self).has_identity and value != current:
            raise ValueError("AuditLog.created_at is write-once and cannot be updated.")
        return value

    user = relationship("User", back_populates="audit_logs")

    __table_args__ = (
        Index("ix_audit_action_ts", "action", "timestamp"),
    )


def _reject_audit_mutation(mapper, connection, target):
    raise RuntimeError("AuditLog is append-only; UPDATE and DELETE are prohibited in application code.")


event.listen(AuditLog, "before_update", _reject_audit_mutation)
event.listen(AuditLog, "before_delete", _reject_audit_mutation)

_SQLITE_AUDIT_NO_UPDATE_TRIGGER = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_write_once
    BEFORE UPDATE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is strictly append-only; created_at is write-once and UPDATE is prohibited');
    END;
    """
).execute_if(dialect="sqlite")

_SQLITE_AUDIT_NO_DELETE_TRIGGER = DDL(
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'audit_logs is strictly append-only; DELETE is prohibited');
    END;
    """
).execute_if(dialect="sqlite")

event.listen(AuditLog.__table__, "after_create", _SQLITE_AUDIT_NO_UPDATE_TRIGGER)
event.listen(AuditLog.__table__, "after_create", _SQLITE_AUDIT_NO_DELETE_TRIGGER)

_PG_AUDIT_WRITE_ONCE_TRIGGER = DDL(
    """
    CREATE OR REPLACE FUNCTION fn_audit_logs_write_once() RETURNS TRIGGER AS $$
    BEGIN
        RAISE EXCEPTION 'audit_logs is strictly append-only; UPDATE and DELETE are prohibited';
    END;
    $$ LANGUAGE plpgsql;
    DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs;
    CREATE TRIGGER trg_audit_logs_write_once
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION fn_audit_logs_write_once();
    """
).execute_if(dialect="postgresql")

event.listen(AuditLog.__table__, "after_create", _PG_AUDIT_WRITE_ONCE_TRIGGER)
