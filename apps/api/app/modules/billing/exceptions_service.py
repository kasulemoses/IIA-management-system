"""What Finance needs to look at (questionnaire 2.14: duplicated, under/over-paid,
reversed or unmatched payments are flagged to the administrator)."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.modules.billing.invoice_service import OPEN_STATUSES
from app.modules.billing.models import (
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentStatus,
    StatementLine,
    StatementLineStatus,
)
from app.modules.billing.payment_service import PaymentFilters, query_payments
from app.modules.settings.service import local_today


@dataclass(frozen=True)
class BillingAttention:
    payments_awaiting_confirmation: int
    payments_with_unallocated_credit: int
    unmatched_statement_lines: int
    statement_lines_with_suggested_invoice: int
    partially_paid_invoices: int
    overdue_invoices: int


def _count(db: Session, stmt: Select[Any]) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


def summary(db: Session) -> BillingAttention:
    unmatched = select(StatementLine.id).where(
        StatementLine.status == StatementLineStatus.UNMATCHED
    )
    return BillingAttention(
        payments_awaiting_confirmation=_count(
            db, select(Payment.id).where(Payment.status == PaymentStatus.PENDING)
        ),
        payments_with_unallocated_credit=_count(
            db, query_payments(PaymentFilters(unallocated=True))
        ),
        unmatched_statement_lines=_count(db, unmatched),
        statement_lines_with_suggested_invoice=_count(
            db, unmatched.where(StatementLine.suggested_invoice_id.is_not(None))
        ),
        partially_paid_invoices=_count(
            db, select(Invoice.id).where(Invoice.status == InvoiceStatus.PARTIALLY_PAID)
        ),
        overdue_invoices=_count(
            db,
            select(Invoice.id).where(
                Invoice.status.in_(OPEN_STATUSES), Invoice.due_date < local_today()
            ),
        ),
    )
