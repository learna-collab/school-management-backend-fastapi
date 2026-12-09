"""preserve legacy non-result CBT assessments with zero contribution marks

Revision ID: f81a20d4bc73
Revises: e4b6d1f8a920
Create Date: 2026-12-09
"""

from typing import Sequence, Union

from alembic import op


revision: str = "f81a20d4bc73"
down_revision: Union[str, Sequence[str], None] = "e4b6d1f8a920"
branch_labels = None
depends_on = None


# The SQLAlchemy metadata naming convention turns the model's explicit
# ``ck_cbt_exam_assessment_allocation`` into this physical PostgreSQL name.
# Older databases may have the shorter name, or may not have the constraint
# at all. Discover and drop the existing allocation check by its definition
# instead of assuming a particular historical name.
_ASSESSMENT_CHECK_NAME = "ck_cbt_exams_ck_cbt_exam_assessment_allocation"


def _replace_assessment_allocation_check(expression: str) -> None:
    op.execute(
        """
        DO $alembic$
        DECLARE
            existing_check RECORD;
        BEGIN
            FOR existing_check IN
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'cbt_exams'::regclass
                  AND contype = 'c'
                  AND pg_get_constraintdef(oid) ILIKE '%contribution_marks%'
                  AND pg_get_constraintdef(oid) ILIKE '%is_result_assessment%'
            LOOP
                EXECUTE format(
                    'ALTER TABLE %s DROP CONSTRAINT %I',
                    'cbt_exams'::regclass,
                    existing_check.conname
                );
            END LOOP;
        END
        $alembic$;
        """
    )
    # Use explicit SQL so SQLAlchemy's naming convention cannot prefix the
    # already-normalized constraint name a second time.
    op.execute(
        f"ALTER TABLE cbt_exams ADD CONSTRAINT {_ASSESSMENT_CHECK_NAME} "
        f"CHECK ({expression})"
    )


def upgrade() -> None:
    # Retain legacy non-result CBT exams with zero contribution marks while allowing configurable official result contributions.
    _replace_assessment_allocation_check(
        "(is_result_assessment = FALSE AND contribution_marks BETWEEN 0 AND 100) "
        "OR (is_result_assessment = TRUE AND ("
        "(assessment_type = 'CA' AND assessment_number IS NOT NULL AND contribution_marks BETWEEN 1 AND 100) "
        "OR (assessment_type = 'EXAM' AND assessment_number IS NULL AND contribution_marks BETWEEN 1 AND 100)))"
    )


def downgrade() -> None:
    # Retain the legacy zero-mark exemption while restoring the former fixed CA/Exam allocation.
    _replace_assessment_allocation_check(
        "(is_result_assessment = FALSE AND contribution_marks BETWEEN 0 AND 100) "
        "OR (is_result_assessment = TRUE AND ("
        "(assessment_type = 'CA' AND assessment_number IS NOT NULL AND contribution_marks BETWEEN 1 AND 40) "
        "OR (assessment_type = 'EXAM' AND assessment_number IS NULL AND contribution_marks = 60)))"
    )
