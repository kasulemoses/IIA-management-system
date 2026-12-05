"""Add and read members' in-app notifications.

Other modules call `notify` in the same transaction as the change it reports,
so a rolled-back action leaves no notification behind. Emails still go out as
before; the bell is an extra, never the only channel.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import EmailSender
from app.modules.billing import hooks
from app.modules.billing.models import Invoice, InvoiceStatus
from app.modules.billing.money import format_amount
from app.modules.notifications.models import MemberNotification

LIST_LIMIT = 50


def notify(
    db: Session,
    member_id: uuid.UUID | None,
    *,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
) -> MemberNotification | None:
    if member_id is None:
        return None
    item = MemberNotification(
        member_id=member_id,
        kind=kind,
        title=title[:200],
        body=body,
        link=link,
        created_at=utcnow(),
    )
    db.add(item)
    return item


def latest(db: Session, member_id: uuid.UUID, limit: int = 20) -> Sequence[MemberNotification]:
    return db.scalars(
        select(MemberNotification)
        .where(MemberNotification.member_id == member_id)
        .order_by(MemberNotification.created_at.desc())
        .limit(min(limit, LIST_LIMIT))
    ).all()


def unread_count(db: Session, member_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).where(
                MemberNotification.member_id == member_id, MemberNotification.read_at.is_(None)
            )
        )
        or 0
    )


def mark_read(db: Session, member_id: uuid.UUID, ids: list[uuid.UUID] | None) -> int:
    """Mark the given notifications (or all of them) read. Returns how many changed."""
    stmt = (
        update(MemberNotification)
        .where(MemberNotification.member_id == member_id, MemberNotification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    if ids is not None:
        stmt = stmt.where(MemberNotification.id.in_(ids))
    return db.execute(stmt).rowcount or 0  # type: ignore[attr-defined]


# --- Billing ---------------------------------------------------------------------------


def invoice_issued(db: Session, invoice: Invoice) -> None:
    notify(
        db,
        invoice.member_id,
        kind="invoice.issued",
        title=f"Invoice {invoice.number} is ready",
        body=f"{format_amount(invoice.total, invoice.currency)}"
        + (f", due {invoice.due_date:%-d %b %Y}" if invoice.due_date else ""),
        link="/portal/billing",
    )


@hooks.on_invoice_status_change
def _invoice_paid(db: Session, invoice: Invoice, _sender: EmailSender | None) -> None:
    if invoice.status == InvoiceStatus.PAID:
        notify(
            db,
            invoice.member_id,
            kind="invoice.paid",
            title=f"Payment received for {invoice.number}",
            body="Thank you. Your receipt is under Invoices & receipts.",
            link="/portal/billing",
        )
