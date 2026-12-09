"""add configurable school exam and CA score ratio

Revision ID: d7a2c9e14b60
Revises: c2f91a7b6d40
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d7a2c9e14b60"
down_revision: Union[str, Sequence[str], None] = "c2f91a7b6d40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Both defaults preserve the application's existing allocation: Exam 60, CA 40.
    op.add_column(
        "schools",
        sa.Column(
            "result_score_ratio",
            sa.String(length=5),
            nullable=False,
            server_default="60:40",
        ),
    )
    op.add_column(
        "result_batches",
        sa.Column(
            "score_ratio",
            sa.String(length=5),
            nullable=False,
            server_default="60:40",
        ),
    )


def downgrade() -> None:
    op.drop_column("result_batches", "score_ratio")
    op.drop_column("schools", "result_score_ratio")
