"""track whether a teacher actually entered a result score

Revision ID: c4a7f8d92e31
Revises: 8f36e3924314
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4a7f8d92e31"
down_revision: Union[str, Sequence[str], None] = "8f36e3924314"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column_name in ("is_entered", "ca_entered", "exam_entered"):
        op.add_column(
            "result_records",
            sa.Column(
                column_name,
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )

    # Legacy rows have no per-field completion metadata. Non-zero scores,
    # comments, and already approved/published batches are preserved. For
    # editable batches, a zero score is treated as blank unless other evidence
    # indicates that the teacher entered it.
    op.execute(
        sa.text(
            """
            UPDATE result_records AS rr
            SET ca_entered = CASE
                    WHEN rr.ca_score <> 0
                         OR NULLIF(BTRIM(COALESCE(rr.teacher_comment, '')), '') IS NOT NULL
                         OR EXISTS (
                             SELECT 1 FROM result_batches AS rb
                             WHERE rb.id = rr.batch_id
                               AND rb.status IN ('APPROVED', 'PUBLISHED')
                         )
                    THEN TRUE ELSE FALSE END,
                exam_entered = CASE
                    WHEN rr.exam_score <> 0
                         OR NULLIF(BTRIM(COALESCE(rr.teacher_comment, '')), '') IS NOT NULL
                         OR EXISTS (
                             SELECT 1 FROM result_batches AS rb
                             WHERE rb.id = rr.batch_id
                               AND rb.status IN ('APPROVED', 'PUBLISHED')
                         )
                    THEN TRUE ELSE FALSE END,
                is_entered = CASE
                    WHEN (
                        rr.ca_score <> 0
                        OR NULLIF(BTRIM(COALESCE(rr.teacher_comment, '')), '') IS NOT NULL
                        OR EXISTS (
                            SELECT 1 FROM result_batches AS rb
                            WHERE rb.id = rr.batch_id
                              AND rb.status IN ('APPROVED', 'PUBLISHED')
                        )
                    ) AND (
                        rr.exam_score <> 0
                        OR NULLIF(BTRIM(COALESCE(rr.teacher_comment, '')), '') IS NOT NULL
                        OR EXISTS (
                            SELECT 1 FROM result_batches AS rb
                            WHERE rb.id = rr.batch_id
                              AND rb.status IN ('APPROVED', 'PUBLISHED')
                        )
                    )
                    THEN TRUE ELSE FALSE END
            """
        )
    )

    for column_name in ("is_entered", "ca_entered", "exam_entered"):
        op.alter_column("result_records", column_name, server_default=None)


def downgrade() -> None:
    op.drop_column("result_records", "exam_entered")
    op.drop_column("result_records", "ca_entered")
    op.drop_column("result_records", "is_entered")
