"""append only assessment reviews and rescore tracking

Revision ID: d4e812a9c002
Revises: 9c4f8a21d013
Create Date: 2026-12-07 12:50:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e812a9c002"
down_revision: Union[str, Sequence[str], None] = "9c4f8a21d013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("credit_predictions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("rescored_from_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("rescore_label", sa.String(length=120), nullable=True))
        batch_op.create_index("ix_credit_predictions_rescored_from_id", ["rescored_from_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_credit_predictions_rescored_from_id",
            "credit_predictions",
            ["rescored_from_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "assessment_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("prediction_id", sa.Integer(), nullable=False),
        sa.Column("review_status", sa.String(length=40), nullable=False),
        sa.Column("review_comment", sa.Text(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["prediction_id"], ["credit_predictions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessment_reviews_id", "assessment_reviews", ["id"], unique=False)
    op.create_index("ix_assessment_reviews_prediction_id", "assessment_reviews", ["prediction_id"], unique=False)
    op.create_index("ix_assessment_reviews_review_status", "assessment_reviews", ["review_status"], unique=False)
    op.create_index("ix_assessment_reviews_reviewed_at", "assessment_reviews", ["reviewed_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_assessment_reviews_reviewed_at", table_name="assessment_reviews")
    op.drop_index("ix_assessment_reviews_review_status", table_name="assessment_reviews")
    op.drop_index("ix_assessment_reviews_prediction_id", table_name="assessment_reviews")
    op.drop_index("ix_assessment_reviews_id", table_name="assessment_reviews")
    op.drop_table("assessment_reviews")

    with op.batch_alter_table("credit_predictions", schema=None) as batch_op:
        batch_op.drop_constraint("fk_credit_predictions_rescored_from_id", type_="foreignkey")
        batch_op.drop_index("ix_credit_predictions_rescored_from_id")
        batch_op.drop_column("rescore_label")
        batch_op.drop_column("rescored_from_id")
