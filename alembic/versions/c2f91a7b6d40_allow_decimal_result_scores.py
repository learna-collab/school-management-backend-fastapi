"""allow decimal scores in manual and stored student results

Revision ID: c2f91a7b6d40
Revises: a8f41c2d9e70
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c2f91a7b6d40"
down_revision: Union[str, Sequence[str], None] = "a8f41c2d9e70"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing integer values are represented exactly as floating-point values.
    # PostgreSQL uses DOUBLE PRECISION so fractional marks survive persistence.
    for table_name, column_names in (
        ("result_records", ("ca_score", "exam_score", "total_score")),
        ("result_summaries", ("total_score",)),
    ):
        for column_name in column_names:
            op.alter_column(
                table_name,
                column_name,
                existing_type=sa.Integer(),
                type_=sa.DOUBLE_PRECISION(),
                existing_nullable=False,
                postgresql_using=f"{column_name}::double precision",
            )


def downgrade() -> None:
    # Downgrading to integers necessarily rounds previously entered fractional
    # marks. Keep this explicit and deterministic if a rollback is required.
    for table_name, column_names in (
        ("result_summaries", ("total_score",)),
        ("result_records", ("total_score", "exam_score", "ca_score")),
    ):
        for column_name in column_names:
            op.alter_column(
                table_name,
                column_name,
                existing_type=sa.DOUBLE_PRECISION(),
                type_=sa.Integer(),
                existing_nullable=False,
                postgresql_using=f"ROUND({column_name})::integer",
            )
