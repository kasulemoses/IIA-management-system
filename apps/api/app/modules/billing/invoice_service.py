"""Invoices: draft → issued (numbered, emailed) → partially paid → paid, or void.

Prices come from the catalog. They can't be overridden (no discounts, per IIA
policy) except for items that allow a custom amount, such as donations. Ad-hoc
lines without a catalog item are allowed for one-off charges like sponsorship
packages.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import Attachment, EmailMessage, EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.billing import hooks
from app.modules.billing.models import (
    CatalogItem,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    Payment,
    PaymentAllocation,
    PaymentStatus,
)
from app.modules.billing.money import ZERO, format_amount, line_amounts, q
from app.modules.billing.pdf import invoice_pdf
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.notifications import service as notifications
from app.modules.settings.models import OrganisationSettings
from app.modules.settings.service import get_org, local_today, next_number

VOID_INVOICE = "billing.void_invoice"
OPEN_STATUSES = (InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID)


@dataclass(frozen=True)
class LineInput:
    catalog_item_id: uuid.UUID | None
    description: str | None
    quantity: Decimal
    unit_price: Decimal | None


@dataclass(frozen=True)
class InvoiceInput:
    customer_name: str
    customer_email: str | None
    customer_phone: str | None
    customer_address: str | None
    customer_tin: str | None
    customer_reference: str | None
    notes: str | None
    lines: list[LineInput]


def get_invoice(db: Session, invoice_id: uuid.UUID, *, lock: bool = False) -> Invoice:
    stmt = select(Invoice).where(Invoice.id == invoice_id)
    if lock:
        stmt = stmt.with_for_update()
    invoice = db.scalar(stmt)
    if invoice is None:
        raise NotFoundError("Invoice not found.")
    return invoice


def get_lines(db: Session, invoice_id: uuid.UUID) -> list[InvoiceLine]:
    return list(
        db.scalars(
            select(InvoiceLine)
            .where(InvoiceLine.invoice_id == invoice_id)
            .order_by(InvoiceLine.position)
        )
    )


def _build_lines(db: Session, invoice: Invoice, lines: list[LineInput], currency: str) -> None:
    if not lines:
        raise BusinessRuleError("An invoice needs at least one line.")
    for existing in get_lines(db, invoice.id):
        db.delete(existing)
    db.flush()

    subtotal = tax = ZERO
    for position, line in enumerate(lines, start=1):
        tax_rate = ZERO
        if line.catalog_item_id is not None:
            item = db.get(CatalogItem, line.catalog_item_id)
            if item is None or not item.is_active:
                raise BusinessRuleError(f"Line {position}: that fee item is not available.")
            if item.currency != currency:
                raise BusinessRuleError(f"Line {position}: all lines must be in {currency}.")
            description = line.description or item.name
            if item.allow_custom_amount:
                if line.unit_price is None or line.unit_price <= 0:
                    raise BusinessRuleError(f"Line {position}: enter the amount for {item.name}.")
                unit_price = q(line.unit_price)
            else:
                if line.unit_price is not None and q(line.unit_price) != item.unit_price:
                    raise BusinessRuleError(
                        f"Line {position}: {item.name} costs {format_amount(item.unit_price)}. "
                        "Prices can only be changed in the fee catalog."
                    )
                unit_price = item.unit_price
            tax_rate = item.tax_rate
        else:
            if not line.description or line.unit_price is None or line.unit_price <= 0:
                raise BusinessRuleError(
                    f"Line {position}: a line without a fee item needs a description and a price."
                )
            description = line.description
            unit_price = q(line.unit_price)

        line_sub, line_tax, line_total = line_amounts(line.quantity, unit_price, tax_rate)
        db.add(
            InvoiceLine(
                invoice_id=invoice.id,
                position=position,
                catalog_item_id=line.catalog_item_id,
                description=description[:300],
                quantity=line.quantity,
                unit_price=unit_price,
                tax_rate=tax_rate,
                line_subtotal=line_sub,
                line_tax=line_tax,
                line_total=line_total,
            )
        )
        subtotal += line_sub
        tax += line_tax
    invoice.subtotal = subtotal
    invoice.tax_total = tax
    invoice.total = subtotal + tax


def _apply_header(invoice: Invoice, data: InvoiceInput) -> None:
    invoice.customer_name = data.customer_name.strip()
    invoice.customer_email = data.customer_email
    invoice.customer_phone = data.customer_phone
    invoice.customer_address = data.customer_address
    invoice.customer_tin = data.customer_tin
    invoice.customer_reference = data.customer_reference
    invoice.notes = data.notes


def create_draft(
    db: Session,
    *,
    actor: User | None,
    data: InvoiceInput,
    meta: RequestMeta,
    source: str = "manual",
    source_ref: str | None = None,
) -> Invoice:
    org = get_org(db)
    invoice = Invoice(
        status=InvoiceStatus.DRAFT,
        currency=org.currency,
        source=source,
        source_ref=source_ref,
        created_by_id=actor.id if actor else None,
        customer_name="",
    )
    _apply_header(invoice, data)
    db.add(invoice)
    db.flush()
    _build_lines(db, invoice, data.lines, org.currency)
    audit.record(
        db,
        action="billing.invoice_drafted",
        summary=f"Drafted invoice for {invoice.customer_name} ({format_amount(invoice.total, invoice.currency)})",
        actor=actor,
        actor_label=None if actor else "system",
        meta=meta,
        entity_type="invoice",
        entity_id=invoice.id,
    )
    return invoice


def update_draft(
    db: Session, *, actor: User, invoice_id: uuid.UUID, data: InvoiceInput, meta: RequestMeta
) -> Invoice:
    invoice = get_invoice(db, invoice_id, lock=True)
    if invoice.status != InvoiceStatus.DRAFT:
        raise ConflictError("Only draft invoices can be edited.")
    _apply_header(invoice, data)
    _build_lines(db, invoice, data.lines, invoice.currency)
    audit.record(
        db,
        action="billing.invoice_draft_updated",
        summary=f"Edited draft invoice for {invoice.customer_name}",
        actor=actor,
        meta=meta,
        entity_type="invoice",
        entity_id=invoice.id,
    )
    return invoice


def delete_draft(db: Session, *, actor: User, invoice_id: uuid.UUID, meta: RequestMeta) -> None:
    invoice = get_invoice(db, invoice_id, lock=True)
    if invoice.status != InvoiceStatus.DRAFT:
        raise ConflictError(
            "Only draft invoices can be deleted. Issued invoices are voided instead."
        )
    audit.record(
        db,
        action="billing.invoice_draft_deleted",
        summary=f"Deleted draft invoice for {invoice.customer_name}",
        actor=actor,
        meta=meta,
        entity_type="invoice",
        entity_id=invoice.id,
    )
    db.delete(invoice)


def invoice_email(org: OrganisationSettings, invoice: Invoice, pdf: bytes) -> EmailMessage:
    assert invoice.customer_email and invoice.number  # noqa: S101 - checked by caller
    return EmailMessage(
        category="billing.invoice",
        to=invoice.customer_email,
        subject=f"Invoice {invoice.number} from {org.short_name}",
        text=(
            f"Dear {invoice.customer_name},\n\n"
            f"Please find attached invoice {invoice.number} for "
            f"{format_amount(invoice.total, invoice.currency)}, due on "
            f"{invoice.due_date:%d %b %Y}.\n\n"
            + (f"How to pay:\n{org.payment_instructions}\n\n" if org.payment_instructions else "")
            + f"Please quote {invoice.number} as your payment reference.\n\n{org.legal_name}"
        ),
        attachments=(Attachment(filename=f"{invoice.number}.pdf", content=pdf),),
    )


def issue(
    db: Session,
    *,
    actor: User | None,
    invoice_id: uuid.UUID,
    sender: EmailSender,
    meta: RequestMeta,
    send_email: bool = True,
) -> Invoice:
    invoice = get_invoice(db, invoice_id, lock=True)
    if invoice.status != InvoiceStatus.DRAFT:
        raise ConflictError("This invoice has already been issued.")
    if invoice.total <= 0:
        raise BusinessRuleError("An invoice must have a total above zero.")
    org = get_org(db)
    today = local_today()
    invoice.number = next_number(db, key="invoice", prefix=org.invoice_prefix, on=today)
    invoice.status = InvoiceStatus.ISSUED
    invoice.issue_date = today
    invoice.due_date = today + timedelta(days=org.invoice_due_days)
    invoice.issued_at = utcnow()
    invoice.issued_by_id = actor.id if actor else None
    audit.record(
        db,
        action="billing.invoice_issued",
        summary=f"Issued invoice {invoice.number} to {invoice.customer_name} "
        f"for {format_amount(invoice.total, invoice.currency)}",
        actor=actor,
        actor_label=None if actor else "system",
        meta=meta,
        entity_type="invoice",
        entity_id=invoice.id,
    )
    notifications.invoice_issued(db, invoice)
    if send_email and invoice.customer_email:
        pdf = invoice_pdf(org, invoice, get_lines(db, invoice.id))
        sender.send(invoice_email(org, invoice, pdf))
    return invoice


def refresh_status(db: Session, invoice: Invoice, *, sender: EmailSender | None = None) -> None:
    """Recompute issued/part-paid/paid from the amount paid, and tell listeners if it changed."""
    if invoice.status in (InvoiceStatus.DRAFT, InvoiceStatus.VOID):
        return
    before = invoice.status
    if invoice.amount_paid >= invoice.total:
        invoice.status = InvoiceStatus.PAID
    elif invoice.amount_paid > 0:
        invoice.status = InvoiceStatus.PARTIALLY_PAID
    else:
        invoice.status = InvoiceStatus.ISSUED
    if invoice.status != before:
        hooks.notify(db, invoice, sender)


# --- Void (maker-checker) --------------------------------------------------------


def _blocking_payments(db: Session, invoice_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(PaymentAllocation)
            .join(Payment, Payment.id == PaymentAllocation.payment_id)
            .where(
                PaymentAllocation.invoice_id == invoice_id,
                Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.CONFIRMED]),
            )
        )
        or 0
    )


def request_void(
    db: Session, *, actor: Principal, invoice_id: uuid.UUID, reason: str, meta: RequestMeta
) -> ApprovalRequest:
    invoice = get_invoice(db, invoice_id)
    if invoice.status not in OPEN_STATUSES and invoice.status != InvoiceStatus.PAID:
        raise BusinessRuleError("Only issued invoices can be voided.")
    if _blocking_payments(db, invoice.id):
        raise BusinessRuleError(
            "This invoice has payments. Reverse or reject them before voiding the invoice."
        )
    pending = db.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.status == "pending",
            ApprovalRequest.action == VOID_INVOICE,
            ApprovalRequest.entity_id == str(invoice.id),
        )
    )
    if pending:
        raise ConflictError("A request to void this invoice is already waiting for approval.")
    return approvals.create_request(
        db,
        action=VOID_INVOICE,
        summary=f"Void invoice {invoice.number} ({invoice.customer_name}, "
        f"{format_amount(invoice.total, invoice.currency)})",
        payload={"invoice_id": str(invoice.id), "reason": reason},
        requested_by=actor.user,
        meta=meta,
        entity_type="invoice",
        entity_id=str(invoice.id),
        note=reason,
    )


def _execute_void(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    invoice = get_invoice(db, uuid.UUID(request.payload["invoice_id"]), lock=True)
    if invoice.status == InvoiceStatus.VOID:
        raise ConflictError("This invoice is already void.")
    if _blocking_payments(db, invoice.id):
        raise BusinessRuleError(
            "Payments were added to this invoice since the request. Reverse them first."
        )
    invoice.status = InvoiceStatus.VOID
    invoice.voided_at = utcnow()
    invoice.voided_by_id = decider.user.id
    invoice.void_reason = request.payload["reason"]
    hooks.notify(db, invoice)
    audit.record(
        db,
        action="billing.invoice_voided",
        summary=f"Voided invoice {invoice.number}",
        actor=decider.user,
        meta=meta,
        entity_type="invoice",
        entity_id=invoice.id,
        changes={"reason": invoice.void_reason, "approval_request_id": str(request.id)},
    )
    return {"invoice_id": str(invoice.id)}


approvals.register_handler(VOID_INVOICE, _execute_void)


# --- Listing -------------------------------------------------------------------


@dataclass(frozen=True)
class InvoiceFilters:
    status: InvoiceStatus | None = None
    q: str | None = None
    overdue: bool = False


def query_invoices(filters: InvoiceFilters) -> Select[Invoice]:
    stmt = select(Invoice).order_by(Invoice.created_at.desc())
    if filters.status:
        stmt = stmt.where(Invoice.status == filters.status)
    if filters.q:
        like = f"%{filters.q.strip()}%"
        stmt = stmt.where(
            or_(
                Invoice.number.ilike(like),
                Invoice.customer_name.ilike(like),
                Invoice.customer_email.ilike(like),
                Invoice.customer_reference.ilike(like),
            )
        )
    if filters.overdue:
        stmt = stmt.where(Invoice.status.in_(OPEN_STATUSES), Invoice.due_date < local_today())
    return stmt


def find_open_invoice_by_number(db: Session, number: str) -> Invoice | None:
    return db.scalar(
        select(Invoice).where(
            func.upper(Invoice.number) == number.upper(), Invoice.status.in_(OPEN_STATUSES)
        )
    )
