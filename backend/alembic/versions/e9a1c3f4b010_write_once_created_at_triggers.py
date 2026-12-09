"""add write-once created_at columns and DB triggers

Revision ID: e9a1c3f4b010
Revises: d4e812a9c002
Create Date: 2026-12-07 15:05:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9a1c3f4b010"
down_revision: Union[str, Sequence[str], None] = "d4e812a9c002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add created_at to credit_predictions and audit_logs (nullable initially for backfill)
    with op.batch_alter_table("credit_predictions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))

    # 2. Backfill from predicted_at / timestamp before enforcing NOT NULL and triggers
    op.execute("UPDATE credit_predictions SET created_at = predicted_at WHERE created_at IS NULL")
    op.execute("UPDATE audit_logs SET created_at = timestamp WHERE created_at IS NULL")

    with op.batch_alter_table("credit_predictions", schema=None) as batch_op:
        batch_op.alter_column("created_at", existing_type=sa.DateTime(timezone=True), nullable=False)
        batch_op.create_index("ix_credit_predictions_created_at", ["created_at"], unique=False)

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.alter_column("created_at", existing_type=sa.DateTime(timezone=True), nullable=False)
        batch_op.create_index("ix_audit_logs_created_at", ["created_at"], unique=False)

    # 3. Create DB-level write-once / append-only UPDATE triggers
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(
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
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_assessment_reviews_write_once
            BEFORE UPDATE ON assessment_reviews
            FOR EACH ROW
            BEGIN
                SELECT RAISE(ABORT, 'assessment_reviews is append-only and updates are prohibited');
            END;
            """
        )
        op.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_write_once
            BEFORE UPDATE ON audit_logs
            FOR EACH ROW
            WHEN NEW.created_at IS NOT OLD.created_at
              OR NEW.timestamp IS NOT OLD.timestamp
              OR NEW.action IS NOT OLD.action
              OR NEW.entity_type IS NOT OLD.entity_type
              OR NEW.entity_id IS NOT OLD.entity_id
              OR NEW.details IS NOT OLD.details
            BEGIN
                SELECT RAISE(ABORT, 'audit_logs is append-only; created_at is write-once and updates are prohibited');
            END;
            """
        )
    elif bind.dialect.name == "postgresql":
        op.execute(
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

            CREATE OR REPLACE FUNCTION fn_audit_logs_write_once() RETURNS TRIGGER AS $$
            BEGIN
                IF NEW.created_at IS DISTINCT FROM OLD.created_at
                   OR NEW.timestamp IS DISTINCT FROM OLD.timestamp
                   OR NEW.action IS DISTINCT FROM OLD.action
                   OR NEW.entity_type IS DISTINCT FROM OLD.entity_type
                   OR NEW.entity_id IS DISTINCT FROM OLD.entity_id
                   OR NEW.details IS DISTINCT FROM OLD.details THEN
                    RAISE EXCEPTION 'audit_logs is append-only; created_at is write-once and updates are prohibited';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs;
            CREATE TRIGGER trg_audit_logs_write_once
            BEFORE UPDATE ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION fn_audit_logs_write_once();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once")
        op.execute("DROP TRIGGER IF EXISTS trg_assessment_reviews_write_once")
        op.execute("DROP TRIGGER IF EXISTS trg_credit_predictions_write_once")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_write_once ON audit_logs")
        op.execute("DROP TRIGGER IF EXISTS trg_credit_predictions_write_once ON credit_predictions")
        op.execute("DROP FUNCTION IF EXISTS fn_audit_logs_write_once()")
        op.execute("DROP FUNCTION IF EXISTS fn_credit_predictions_write_once()")

    with op.batch_alter_table("audit_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_logs_created_at")
        batch_op.drop_column("created_at")

    with op.batch_alter_table("credit_predictions", schema=None) as batch_op:
        batch_op.drop_index("ix_credit_predictions_created_at")
        batch_op.drop_column("created_at")
