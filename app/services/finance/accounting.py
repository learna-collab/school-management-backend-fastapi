from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance.expense import Expense
from app.models.finance.operations import (
    FinanceAccount,
    FinanceInvoice,
    FinanceInvoicePayment,
    FinanceJournalEntry,
    FinanceJournalLine,
    PayrollRecord,
)
from app.services.finance.common import ensure_default_accounts, money


class AccountingService:
    async def initialize_accounts(self, db, school_id):
        await ensure_default_accounts(db, school_id)
        return await self.list_accounts(db, school_id)

    async def list_accounts(self, db, school_id):
        result = await db.execute(
            select(FinanceAccount)
            .where(FinanceAccount.school_id == school_id)
            .order_by(FinanceAccount.code)
        )
        return result.scalars().all()

    async def create_account(self, db: AsyncSession, school_id: UUID, payload):
        code = payload.code.strip().upper()
        exists = (
            await db.execute(
                select(FinanceAccount.id).where(
                    FinanceAccount.school_id == school_id,
                    FinanceAccount.code == code,
                )
            )
        ).scalar_one_or_none()
        if exists:
            raise HTTPException(409, "An account with this code already exists.")

        row = FinanceAccount(
            school_id=school_id,
            code=code,
            name=payload.name.strip(),
            account_type=payload.account_type,
            description=payload.description,
            is_active=True,
            is_system=False,
        )
        db.add(row)
        await db.flush()
        return row

    async def ledger(
        self,
        db,
        school_id,
        from_date=None,
        to_date=None,
        account_id=None,
        limit=200,
        offset=0,
    ):
        """Return paginated journal entries and all their lines in two queries.

        The previous implementation ran one ledger-line query per entry. Query
        count is now constant with respect to page size.
        """
        stmt = select(FinanceJournalEntry).where(
            FinanceJournalEntry.school_id == school_id
        )
        if from_date:
            stmt = stmt.where(FinanceJournalEntry.entry_date >= from_date)
        if to_date:
            stmt = stmt.where(FinanceJournalEntry.entry_date <= to_date)
        if account_id:
            stmt = stmt.where(
                FinanceJournalEntry.id.in_(
                    select(FinanceJournalLine.entry_id).where(
                        FinanceJournalLine.school_id == school_id,
                        FinanceJournalLine.account_id == account_id,
                    )
                )
            )

        # Keep the caller's established pagination contract unchanged.
        entries = (
            await db.execute(
                stmt.order_by(
                    FinanceJournalEntry.entry_date.desc(),
                    FinanceJournalEntry.created_at.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()

        if not entries:
            return []

        entry_ids = [entry.id for entry in entries]
        line_rows = await db.execute(
            select(FinanceJournalLine, FinanceAccount)
            .join(
                FinanceAccount,
                FinanceAccount.id == FinanceJournalLine.account_id,
            )
            .where(
                FinanceJournalLine.school_id == school_id,
                FinanceJournalLine.entry_id.in_(entry_ids),
            )
            .order_by(FinanceJournalLine.created_at.asc())
        )

        lines_by_entry = defaultdict(list)
        for line, account in line_rows.all():
            lines_by_entry[line.entry_id].append(
                {
                    "account_id": line.account_id,
                    "account_code": account.code,
                    "account_name": account.name,
                    "description": line.description,
                    "debit": line.debit,
                    "credit": line.credit,
                }
            )

        return [
            {"entry": entry, "lines": lines_by_entry.get(entry.id, [])}
            for entry in entries
        ]

    async def trial_balance(self, db, school_id, as_of=None):
        """Aggregate posted journal lines in SQL instead of querying per account."""
        accounts = (
            await db.execute(
                select(FinanceAccount)
                .where(
                    FinanceAccount.school_id == school_id,
                    FinanceAccount.is_active.is_(True),
                )
                .order_by(FinanceAccount.code)
            )
        ).scalars().all()

        aggregate_stmt = (
            select(
                FinanceJournalLine.account_id,
                func.coalesce(func.sum(FinanceJournalLine.debit), 0).label("debit"),
                func.coalesce(func.sum(FinanceJournalLine.credit), 0).label("credit"),
            )
            .join(
                FinanceJournalEntry,
                FinanceJournalEntry.id == FinanceJournalLine.entry_id,
            )
            .where(
                FinanceJournalLine.school_id == school_id,
                FinanceJournalEntry.school_id == school_id,
                FinanceJournalEntry.status == "POSTED",
            )
            .group_by(FinanceJournalLine.account_id)
        )
        if as_of:
            aggregate_stmt = aggregate_stmt.where(
                FinanceJournalEntry.entry_date <= as_of
            )

        aggregate_rows = (await db.execute(aggregate_stmt)).all()
        totals_by_account = {
            account_id: (money(debit), money(credit))
            for account_id, debit, credit in aggregate_rows
        }

        rows = []
        total_debit = Decimal("0.00")
        total_credit = Decimal("0.00")
        for account in accounts:
            debit, credit = totals_by_account.get(
                account.id,
                (Decimal("0.00"), Decimal("0.00")),
            )
            rows.append(
                {
                    "account_id": account.id,
                    "code": account.code,
                    "name": account.name,
                    "account_type": account.account_type,
                    "debit": debit,
                    "credit": credit,
                    "net_debit": money(debit - credit),
                }
            )
            total_debit += debit
            total_credit += credit

        return {
            "as_of": as_of,
            "accounts": rows,
            "total_debit": money(total_debit),
            "total_credit": money(total_credit),
            "balanced": money(total_debit) == money(total_credit),
        }

    async def dashboard(self, db, school_id, from_date=None, to_date=None):
        """Fetch finance dashboard aggregates in a single database round trip."""

        def ranged_total(model, amount_field, date_field, status_value=None):
            stmt = select(
                func.coalesce(func.sum(getattr(model, amount_field)), 0)
            ).where(model.school_id == school_id)
            if status_value:
                stmt = stmt.where(model.status == status_value)
            if from_date:
                stmt = stmt.where(getattr(model, date_field) >= from_date)
            if to_date:
                stmt = stmt.where(getattr(model, date_field) <= to_date)
            return stmt.scalar_subquery()

        invoice_total = ranged_total(
            FinanceInvoice, "total_amount", "issue_date"
        )
        fees_collected = ranged_total(
            FinanceInvoicePayment, "amount", "payment_date"
        )
        expenses = ranged_total(Expense, "amount", "expense_date")
        salaries_paid = ranged_total(
            PayrollRecord, "net_pay", "payment_date", "PAID"
        )
        outstanding_fees = (
            select(
                func.coalesce(
                    func.sum(
                        FinanceInvoice.total_amount - FinanceInvoice.amount_paid
                    ),
                    0,
                )
            )
            .where(
                FinanceInvoice.school_id == school_id,
                FinanceInvoice.status.in_(
                    ["ISSUED", "PART_PAID", "OVERDUE"]
                ),
            )
            .scalar_subquery()
        )

        row = (
            await db.execute(
                select(
                    invoice_total.label("invoice_total"),
                    fees_collected.label("fees_collected"),
                    expenses.label("expenses"),
                    salaries_paid.label("salaries_paid"),
                    outstanding_fees.label("outstanding_fees"),
                )
            )
        ).one()

        totals = {
            "invoice_total": money(row.invoice_total),
            "fees_collected": money(row.fees_collected),
            "expenses": money(row.expenses),
            "salaries_paid": money(row.salaries_paid),
            "outstanding_fees": money(row.outstanding_fees),
        }
        totals.update(
            {
                "total_outflow": money(totals["expenses"] + totals["salaries_paid"]),
                "net_cash_movement": money(
                    totals["fees_collected"]
                    - totals["expenses"]
                    - totals["salaries_paid"]
                ),
                "from_date": from_date,
                "to_date": to_date,
            }
        )
        return totals

    async def reconciliation(self, db, school_id, from_date=None, to_date=None):
        stmt = select(FinanceInvoicePayment).where(
            FinanceInvoicePayment.school_id == school_id
        )
        if from_date:
            stmt = stmt.where(FinanceInvoicePayment.payment_date >= from_date)
        if to_date:
            stmt = stmt.where(FinanceInvoicePayment.payment_date <= to_date)
        payments = (await db.execute(stmt)).scalars().all()
        matched = [payment for payment in payments if payment.journal_entry_id]
        unmatched = [payment for payment in payments if not payment.journal_entry_id]
        return {
            "from_date": from_date,
            "to_date": to_date,
            "payment_count": len(payments),
            "reconciled_count": len(matched),
            "unreconciled_count": len(unmatched),
            "reconciled_amount": money(
                sum((payment.amount for payment in matched), Decimal("0.00"))
            ),
            "unreconciled_amount": money(
                sum((payment.amount for payment in unmatched), Decimal("0.00"))
            ),
            "unreconciled_payments": [
                {
                    "id": payment.id,
                    "invoice_id": payment.invoice_id,
                    "reference": payment.reference,
                    "amount": payment.amount,
                    "payment_date": payment.payment_date,
                }
                for payment in unmatched
            ],
        }


accounting_service = AccountingService()
