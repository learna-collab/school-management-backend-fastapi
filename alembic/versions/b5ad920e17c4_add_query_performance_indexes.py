"""add composite indexes for school rosters, results, attendance and finance

Revision ID: b5ad920e17c4
Revises: f81a20d4bc73
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op

revision: str = "b5ad920e17c4"
down_revision: Union[str, Sequence[str], None] = "f81a20d4bc73"
branch_labels = None
depends_on = None


_INDEXES = (
    (
        "ix_school_academic_periods_school_current_updated",
        "school_academic_periods",
        ("school_id", "is_current", "updated_at"),
    ),
    (
        "ix_enrollments_school_class_session_current",
        "student_enrollments",
        ("school_id", "class_id", "session_id", "is_current"),
    ),
    (
        "ix_result_batches_school_class_period",
        "result_batches",
        ("school_id", "class_id", "session_id", "term_id", "created_at"),
    ),
    (
        "ix_result_summaries_batch_position",
        "result_summaries",
        ("batch_id", "position"),
    ),
    (
        "ix_attendance_student_status",
        "attendance_records",
        ("student_id", "status"),
    ),
    (
        "ix_fin_invoices_school_status_issue_date",
        "finance_invoices",
        ("school_id", "status", "issue_date"),
    ),
    (
        "ix_fin_invoice_payments_school_date",
        "finance_invoice_payments",
        ("school_id", "payment_date"),
    ),
    (
        "ix_fin_journal_entries_school_status_date",
        "finance_journal_entries",
        ("school_id", "status", "entry_date"),
    ),
    (
        "ix_fin_journal_lines_school_entry_account",
        "finance_journal_lines",
        ("school_id", "entry_id", "account_id"),
    ),
    (
        "ix_fin_journal_lines_school_account_entry",
        "finance_journal_lines",
        ("school_id", "account_id", "entry_id"),
    ),
    (
        "ix_fin_expenses_school_date",
        "expenses",
        ("school_id", "expense_date"),
    ),
    (
        "ix_fin_payroll_school_status_payment_date",
        "finance_payroll_records",
        ("school_id", "status", "payment_date"),
    ),
)


def upgrade() -> None:
    # Concurrent builds avoid long write-blocking table locks. Drop first so
    # a retry also recovers from an invalid index left by an interrupted
    # CREATE INDEX CONCURRENTLY operation.
    with op.get_context().autocommit_block():
        for index_name, table_name, columns in _INDEXES:
            column_sql = ", ".join(columns)
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {index_name}")
            op.execute(
                f"CREATE INDEX CONCURRENTLY {index_name} "
                f"ON {table_name} ({column_sql})"
            )


def downgrade() -> None:
    # Keep index removal non-blocking as well.
    with op.get_context().autocommit_block():
        for index_name, _table_name, _columns in reversed(_INDEXES):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {index_name}")
