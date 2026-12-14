"""Regression tests for bounded-query repository/service paths.

These tests use a small async-session double so they run without a live
PostgreSQL instance. Database integration and EXPLAIN tests belong in staging.
"""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from app.repositories.cbt_repository import CBTRepository
from app.repositories.setup_repository import AcademicSetupRepository
from app.services.finance.accounting import AccountingService


class FakeResult:
    def __init__(self, *, scalar_rows=None, rows=None):
        self._scalar_rows = list(scalar_rows or [])
        self._rows = list(rows or [])

    def scalars(self):
        return self

    def all(self):
        return self._rows if self._rows else self._scalar_rows

    def scalar_one_or_none(self):
        return self._scalar_rows[0] if self._scalar_rows else None

    def one(self):
        return self._rows[0]


class FakeAsyncSession:
    def __init__(self, results):
        self._results = list(results)
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        if not self._results:
            raise AssertionError("Unexpected additional database query")
        return self._results.pop(0)



def test_finance_ledger_query_count_is_constant_for_page_size():
    async def run():
        entries = [SimpleNamespace(id=uuid4()) for _ in range(100)]
        line_rows = []
        expected_line_count = 0
        for entry in entries:
            for line_index in range(3):
                line = SimpleNamespace(
                    entry_id=entry.id,
                    account_id=uuid4(),
                    description=f"line {line_index}",
                    debit=Decimal("10.00"),
                    credit=Decimal("0.00"),
                )
                account = SimpleNamespace(code="1000", name="Cash")
                line_rows.append((line, account))
                expected_line_count += 1

        db = FakeAsyncSession(
            [FakeResult(scalar_rows=entries), FakeResult(rows=line_rows)]
        )
        result = await AccountingService().ledger(db, uuid4(), limit=100)

        assert len(db.statements) == 2
        assert len(result) == 100
        assert sum(len(item["lines"]) for item in result) == expected_line_count

    asyncio.run(run())


def test_trial_balance_query_count_does_not_grow_with_accounts():
    async def run():
        accounts = [
            SimpleNamespace(
                id=uuid4(), code=f"{1000 + index}", name=f"Account {index}",
                account_type="ASSET",
            )
            for index in range(150)
        ]
        aggregate_rows = [
            (accounts[0].id, Decimal("120.00"), Decimal("20.00")),
            (accounts[1].id, Decimal("0.00"), Decimal("75.00")),
        ]
        db = FakeAsyncSession(
            [FakeResult(scalar_rows=accounts), FakeResult(rows=aggregate_rows)]
        )
        result = await AccountingService().trial_balance(db, uuid4())

        assert len(db.statements) == 2
        assert len(result["accounts"]) == 150
        assert result["accounts"][0]["net_debit"] == Decimal("100.00")
        assert result["accounts"][1]["net_debit"] == Decimal("-75.00")
        assert result["accounts"][2]["debit"] == Decimal("0.00")

    asyncio.run(run())


def test_batched_academic_subject_lookup_is_one_query():
    async def run():
        subject_a_id = uuid4()
        subject_b_id = uuid4()
        subject_a = SimpleNamespace(id=uuid4(), template_subject_id=subject_a_id)
        subject_b = SimpleNamespace(id=uuid4(), template_subject_id=subject_b_id)
        db = FakeAsyncSession([FakeResult(scalar_rows=[subject_a, subject_b])])

        result = await AcademicSetupRepository().get_subjects_by_template_ids(
            db, uuid4(), [subject_a_id, subject_b_id]
        )

        assert len(db.statements) == 1
        assert result == {
            subject_a_id: subject_a,
            subject_b_id: subject_b,
        }

    asyncio.run(run())


def test_student_cbt_attempt_stats_are_loaded_for_all_exams_at_once():
    async def run():
        exam_a = uuid4()
        exam_b = uuid4()
        student_id = uuid4()
        db = FakeAsyncSession(
            [
                FakeResult(
                    rows=[
                        (exam_a, 3, 85),
                        (exam_b, 1, 0),
                    ]
                )
            ]
        )

        result = await CBTRepository().get_student_exam_attempt_stats_bulk(
            db, [exam_a, exam_b], student_id
        )

        assert len(db.statements) == 1
        assert result == {exam_a: (3, 85), exam_b: (1, 0)}

    asyncio.run(run())


def test_cbt_replacement_attempts_are_loaded_for_many_students_once():
    async def run():
        first_student = uuid4()
        second_student = uuid4()
        attempts = [
            SimpleNamespace(student_id=first_student, attempt_number=2),
            SimpleNamespace(student_id=first_student, attempt_number=1),
            SimpleNamespace(student_id=second_student, attempt_number=1),
        ]
        db = FakeAsyncSession([FakeResult(scalar_rows=attempts)])

        result = await CBTRepository().get_remaining_student_assessment_attempts_for_students(
            db,
            school_id=uuid4(),
            session_id=uuid4(),
            term_id=uuid4(),
            class_id=uuid4(),
            subject_id=uuid4(),
            student_ids=[first_student, second_student],
        )

        assert len(db.statements) == 1
        assert len(result[first_student]) == 2
        assert len(result[second_student]) == 1

    asyncio.run(run())


def test_assignment_subject_validation_loads_ids_once():
    async def run():
        first_id = uuid4()
        second_id = uuid4()
        first = SimpleNamespace(id=first_id)
        second = SimpleNamespace(id=second_id)
        db = FakeAsyncSession([FakeResult(scalar_rows=[first, second])])

        result = await AcademicSetupRepository().get_subjects_by_ids(
            db,
            [first_id, second_id],
        )

        assert len(db.statements) == 1
        assert result == {first_id: first, second_id: second}

    asyncio.run(run())


def test_finance_dashboard_uses_one_aggregate_round_trip():
    async def run():
        aggregate_row = SimpleNamespace(
            invoice_total=Decimal("1000.00"),
            fees_collected=Decimal("750.00"),
            expenses=Decimal("100.00"),
            salaries_paid=Decimal("200.00"),
            outstanding_fees=Decimal("250.00"),
        )
        db = FakeAsyncSession([FakeResult(rows=[aggregate_row])])
        result = await AccountingService().dashboard(db, uuid4())

        assert len(db.statements) == 1
        assert result["invoice_total"] == Decimal("1000.00")
        assert result["outstanding_fees"] == Decimal("250.00")
        assert result["total_outflow"] == Decimal("300.00")
        assert result["net_cash_movement"] == Decimal("450.00")

    asyncio.run(run())
