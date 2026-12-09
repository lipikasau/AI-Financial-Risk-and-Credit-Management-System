"""Add assessment review status, seed/sim flags

Revision ID: 2bdbe5b41b6c
Revises: f21e655f89c3
Create Date: 2026-12-06 16:17:46.968678

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2bdbe5b41b6c"
down_revision: Union[str, None] = "f21e655f89c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("credit_predictions") as batch_op:
        batch_op.add_column(
            sa.Column("is_seeded", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("is_simulation", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column(
                "assessment_review_status",
                sa.String(length=40),
                nullable=False,
                server_default="Pending Human Review",
            )
        )
        batch_op.add_column(sa.Column("review_comment", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(
            "ix_credit_predictions_assessment_review_status",
            ["assessment_review_status"],
            unique=False,
        )
        batch_op.create_index("ix_credit_predictions_is_seeded", ["is_seeded"], unique=False)
        batch_op.create_index("ix_credit_predictions_is_simulation", ["is_simulation"], unique=False)
        batch_op.create_foreign_key(
            "fk_credit_predictions_reviewed_by_users",
            "users",
            ["reviewed_by"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("credit_predictions") as batch_op:
        batch_op.drop_constraint("fk_credit_predictions_reviewed_by_users", type_="foreignkey")
        batch_op.drop_index("ix_credit_predictions_is_simulation")
        batch_op.drop_index("ix_credit_predictions_is_seeded")
        batch_op.drop_index("ix_credit_predictions_assessment_review_status")
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by")
        batch_op.drop_column("review_comment")
        batch_op.drop_column("assessment_review_status")
        batch_op.drop_column("is_simulation")
        batch_op.drop_column("is_seeded")
