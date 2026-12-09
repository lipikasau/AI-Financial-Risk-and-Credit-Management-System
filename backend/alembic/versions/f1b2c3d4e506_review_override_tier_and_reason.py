"""add override tier, decision, and reason category to assessment_reviews

Revision ID: f1b2c3d4e506
Revises: e9a1c3f4b010
Create Date: 2026-12-07 17:55:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1b2c3d4e506"
down_revision: Union[str, Sequence[str], None] = "e9a1c3f4b010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("assessment_reviews", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("decision", sa.String(length=20), nullable=False, server_default="Agree")
        )
        batch_op.add_column(sa.Column("final_risk_tier", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("override_reason_category", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_assessment_reviews_final_risk_tier", ["final_risk_tier"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("assessment_reviews", schema=None) as batch_op:
        batch_op.drop_index("ix_assessment_reviews_final_risk_tier")
        batch_op.drop_column("override_reason_category")
        batch_op.drop_column("final_risk_tier")
        batch_op.drop_column("decision")
