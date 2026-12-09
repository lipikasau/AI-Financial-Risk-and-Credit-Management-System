"""add base_value to model_versions

Revision ID: 9c4f8a21d013
Revises: 2bdbe5b41b6c
Create Date: 2026-12-06 16:58:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c4f8a21d013"
down_revision: Union[str, Sequence[str], None] = "2bdbe5b41b6c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("model_versions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("base_value", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("model_versions", schema=None) as batch_op:
        batch_op.drop_column("base_value")
