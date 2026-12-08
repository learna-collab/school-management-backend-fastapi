"""add report-card position visibility and official stamp settings

Revision ID: a8f41c2d9e70
Revises: c4a7f8d92e31
Create Date: 2026-12-08
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a8f41c2d9e70"
down_revision: Union[str, Sequence[str], None] = "c4a7f8d92e31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "schools",
        sa.Column("official_stamp_url", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "schools",
        sa.Column(
            "show_result_positions",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("schools", "show_result_positions")
    op.drop_column("schools", "official_stamp_url")
