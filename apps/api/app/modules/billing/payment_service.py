"""Payments: record → confirm (receipt issued) → optionally reversed.

A payment can be split across several invoices (e.g. one employer paying for
many staff, or a renewal plus an event ticket). Allocations only count towards
an invoice once Finance confirms the payment. Money not allocated to any
invoice stays on the payment as credit and is flagged for Finance.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import Attachment, EmailMessage, EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.request_meta import RequestMeta
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.billing.invoice_service import (
    OPEN_STATUSES,
    get_invoice,
    get_lines,
    refresh_status,
)
from app.modules.billing.models import (
    Invoice,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    PaymentSource,
    PaymentStatus,
    Receipt,
)
from app.modules.billing.money import ZERO, format_amount, q
from app.modules.billing.pdf import ReceiptLine, receipt_pdf
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org, next_number

REVERSE_PAYMENT = "billing.reverse_payment"


@dataclass(frozen=True)
class AllocationInput:
    invoice_id: uuid.UUID
    amount: Decimal


@dataclass(frozen=True)
class PaymentInput:
    method: PaymentMethod
    amount: Decimal
    received_on: Any  # date
    payer_name: str | None
    payer_phone: str | None
    external_reference: str | None
    notes: str | None
    allocations: list[AllocationInput]


def get_payment(db: Session, payment_id: uuid.UUID, *, lock: bool = False) -> Payment:
    stmt = select(Payment).where(Payment.id == payment_id)
    if lock:
        stmt = stmt.with_for_update()
    payment = db.scalar(stmt)
    if payment is None:
        raise NotFoundError("Payment not found.")
    return payment


def get_allocations(db: Session, payment_id: uuid.UUID) -> list[PaymentAllocation]:
    return list(
        db.scalars(
            select(PaymentAllocation)
            .where(PaymentAllocation.payment_id == payment_id)
            .order_by(PaymentAllocation.created_at)
        )
    )


def allocated_total(db: Session, payment_id: uuid.UUID) -> Decimal:
    return (
        db.scalar(
            select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
                PaymentAllocation.payment_id == payment_id
            )
        )
        or ZERO
    )


def find_by_reference(db: Session, method: str, reference: str) -> Payment | None:
    return db.scalar(
        select(Payment).where(
            Payment.method == method,
            Payment.external_reference == reference,
            Payment.status != PaymentStatus.REJECTED,
        )
    )


def _validate_allocations(
    db: Session, amount: Decimal, currency: str, allocations: list[AllocationInput]
) -> list[tuple[Invoice, Decimal]]:
    seen: set[uuid.UUID] = set()
    result: list[tuple[Invoice, Decimal]] = []
    total = ZERO
    for alloc in allocations:
        if alloc.invoice_id in seen:
            raise BusinessRuleError("The same invoice appears twice in this payment.")
        seen.add(alloc.invoice_id)
        invoice = get_invoice(db, alloc.invoice_id)
        value = q(alloc.amount)
        if invoice.status not in OPEN_STATUSES:
            raise BusinessRuleError(f"Invoice {invoice.number or 'draft'} is not open for payment.")
        if invoice.currency != currency:
            raise BusinessRuleError(f"Invoice {invoice.number} is in {invoice.currency}.")
        if value <= 0:
            raise BusinessRuleError("Each allocation must be more than zero.")
        if value > invoice.balance:
            raise BusinessRuleError(
                f"Invoice {invoice.number} only has {format_amount(invoice.balance, currency)} outstanding."
            )
        total += value
        result.append((invoice, value))
    if total > amount:
        raise BusinessRuleError("The allocations add up to more than the payment.")
    return result


def record_payment(
    db: Session,
    *,
    actor: User,
    data: PaymentInput,
    meta: RequestMeta,
    source: PaymentSource = PaymentSource.MANUAL,
) -> Payment:
    org = get_org(db)
    reference = data.external_reference.strip() if data.external_reference else None
    if reference:
        existing = find_by_reference(db, data.method, reference)
        if existing:
            raise ConflictError(
                f"Transaction {reference} was already recorded "
                f"({format_amount(existing.amount, existing.currency)} on {existing.received_on:%d %b %Y}).",
                details={"payment_id": str(existing.id)},
            )
    amount = q(data.amount)
    if amount <= 0:
        raise BusinessRuleError("The amount must be more than zero.")
    allocations = _validate_allocations(db, amount, org.currency, data.allocations)

    payment = Payment(
        method=data.method,
        status=PaymentStatus.PENDING,
        source=source,
        amount=amount,
        currency=org.currency,
        received_on=data.received_on,
        payer_name=data.payer_name,
        payer_phone=data.payer_phone,
        external_reference=reference,
        notes=data.notes,
        recorded_by_id=actor.id,
    )
    db.add(payment)
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent duplicate reference
        raise ConflictError(f"Transaction {reference} was already recorded.") from exc
    for invoice, value in allocations:
        db.add(
            PaymentAllocation(
                payment_id=payment.id, invoice_id=invoice.id, amount=value, created_by_id=actor.id
            )
        )
    db.flush()
    audit.record(
        db,
        action="billing.payment_recorded",
        summary=f"Recorded {format_amount(amount, payment.currency)} by {data.method.replace('_', ' ')}"
        + (f" ({reference})" if reference else "")
        + (f" from {data.payer_name}" if data.payer_name else ""),
        actor=actor,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
        changes={"invoices": [i.number for i, _ in allocations]},
    )
    return payment


def _apply_allocation(
    db: Session, allocation: PaymentAllocation, sender: EmailSender | None = None
) -> Invoice:
    invoice = get_invoice(db, allocation.invoice_id, lock=True)
    if invoice.status not in OPEN_STATUSES:
        raise BusinessRuleError(f"Invoice {invoice.number} is no longer open ({invoice.status}).")
    if allocation.amount > invoice.balance:
        raise BusinessRuleError(
            f"Invoice {invoice.number} now only has {format_amount(invoice.balance, invoice.currency)} "
            "outstanding. Adjust the allocation before confirming."
        )
    invoice.amount_paid += allocation.amount
    refresh_status(db, invoice, sender=sender)
    return invoice


def confirm_payment(
    db: Session,
    *,
    actor: Principal,
    payment_id: uuid.UUID,
    sender: EmailSender,
    meta: RequestMeta,
    skip_second_person_check: bool = False,
) -> Payment:
    payment = get_payment(db, payment_id, lock=True)
    if payment.status != PaymentStatus.PENDING:
        raise ConflictError(f"This payment is already {payment.status}.")
    org = get_org(db)
    if (
        not skip_second_person_check
        and org.payments_require_second_person
        and payment.source == PaymentSource.MANUAL
        and payment.recorded_by_id == actor.user.id
    ):
        raise PermissionDeniedError(
            "Another finance staff member must confirm a payment you recorded."
        )

    invoices = [_apply_allocation(db, a, sender) for a in get_allocations(db, payment.id)]
    now = utcnow()
    payment.status = PaymentStatus.CONFIRMED
    payment.confirmed_at = now
    payment.confirmed_by_id = actor.user.id
    receipt = Receipt(
        number=next_number(db, key="receipt", prefix=org.receipt_prefix),
        payment_id=payment.id,
        issued_at=now,
        issued_by_id=actor.user.id,
    )
    db.add(receipt)
    db.flush()
    audit.record(
        db,
        action="billing.payment_confirmed",
        summary=f"Confirmed {format_amount(payment.amount, payment.currency)} and issued receipt {receipt.number}",
        actor=actor.user,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
        changes={
            "receipt": receipt.number,
            "invoices": {i.number: i.status for i in invoices},
        },
    )

    email = invoices[0].customer_email if invoices else None
    if email:
        pdf = render_receipt(db, receipt, payment)
        sender.send(
            EmailMessage(
                category="billing.receipt",
                to=email,
                subject=f"Receipt {receipt.number} from {org.short_name}",
                text=(
                    f"Dear {invoices[0].customer_name},\n\n"
                    f"Thank you. We have received {format_amount(payment.amount, payment.currency)}. "
                    f"Your official receipt {receipt.number} is attached.\n\n{org.legal_name}"
                ),
                attachments=(Attachment(filename=f"{receipt.number}.pdf", content=pdf),),
            )
        )
    return payment


def reject_payment(
    db: Session, *, actor: Principal, payment_id: uuid.UUID, reason: str, meta: RequestMeta
) -> Payment:
    payment = get_payment(db, payment_id, lock=True)
    if payment.status != PaymentStatus.PENDING:
        raise ConflictError(f"This payment is already {payment.status}.")
    payment.status = PaymentStatus.REJECTED
    payment.rejected_reason = reason
    audit.record(
        db,
        action="billing.payment_rejected",
        summary=f"Rejected payment of {format_amount(payment.amount, payment.currency)}",
        actor=actor.user,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
        changes={"reason": reason},
    )
    return payment


def allocate_credit(
    db: Session,
    *,
    actor: Principal,
    payment_id: uuid.UUID,
    invoice_id: uuid.UUID,
    amount: Decimal,
    meta: RequestMeta,
    sender: EmailSender | None = None,
) -> PaymentAllocation:
    """Apply unallocated money on a confirmed payment to an invoice."""
    payment = get_payment(db, payment_id, lock=True)
    if payment.status != PaymentStatus.CONFIRMED:
        raise BusinessRuleError("Credit can only be applied from a confirmed payment.")
    available = payment.amount - allocated_total(db, payment.id)
    value = q(amount)
    if value <= 0 or value > available:
        raise BusinessRuleError(
            f"Only {format_amount(available, payment.currency)} of this payment is unallocated."
        )
    existing = db.scalar(
        select(PaymentAllocation).where(
            PaymentAllocation.payment_id == payment.id, PaymentAllocation.invoice_id == invoice_id
        )
    )
    invoice = get_invoice(db, invoice_id, lock=True)
    if invoice.status not in OPEN_STATUSES:
        raise BusinessRuleError(f"Invoice {invoice.number} is not open for payment.")
    if value > invoice.balance:
        raise BusinessRuleError(
            f"Invoice {invoice.number} only has {format_amount(invoice.balance, invoice.currency)} outstanding."
        )
    if existing:
        existing.amount += value
        allocation = existing
    else:
        allocation = PaymentAllocation(
            payment_id=payment.id, invoice_id=invoice.id, amount=value, created_by_id=actor.user.id
        )
        db.add(allocation)
    invoice.amount_paid += value
    refresh_status(db, invoice, sender=sender)
    db.flush()
    audit.record(
        db,
        action="billing.credit_applied",
        summary=f"Applied {format_amount(value, payment.currency)} of credit to invoice {invoice.number}",
        actor=actor.user,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
        changes={"invoice": invoice.number},
    )
    return allocation


# --- Reversal (maker-checker) ------------------------------------------------------


def request_reversal(
    db: Session, *, actor: Principal, payment_id: uuid.UUID, reason: str, meta: RequestMeta
) -> ApprovalRequest:
    payment = get_payment(db, payment_id)
    if payment.status != PaymentStatus.CONFIRMED:
        raise BusinessRuleError("Only confirmed payments can be reversed.")
    if db.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.status == "pending",
            ApprovalRequest.action == REVERSE_PAYMENT,
            ApprovalRequest.entity_id == str(payment.id),
        )
    ):
        raise ConflictError("A reversal for this payment is already waiting for approval.")
    receipt = db.scalar(select(Receipt).where(Receipt.payment_id == payment.id))
    return approvals.create_request(
        db,
        action=REVERSE_PAYMENT,
        summary=f"Reverse payment {receipt.number if receipt else ''} of "
        f"{format_amount(payment.amount, payment.currency)}",
        payload={"payment_id": str(payment.id), "reason": reason},
        requested_by=actor.user,
        meta=meta,
        entity_type="payment",
        entity_id=str(payment.id),
        note=reason,
    )


def _execute_reversal(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    payment = get_payment(db, uuid.UUID(request.payload["payment_id"]), lock=True)
    if payment.status != PaymentStatus.CONFIRMED:
        raise ConflictError(f"This payment is {payment.status}.")
    for allocation in get_allocations(db, payment.id):
        invoice = get_invoice(db, allocation.invoice_id, lock=True)
        invoice.amount_paid = max(ZERO, invoice.amount_paid - allocation.amount)
        refresh_status(db, invoice)
    now = utcnow()
    payment.status = PaymentStatus.REVERSED
    payment.reversed_at = now
    payment.reversal_reason = request.payload["reason"]
    receipt = db.scalar(select(Receipt).where(Receipt.payment_id == payment.id))
    if receipt:
        receipt.voided_at = now
    audit.record(
        db,
        action="billing.payment_reversed",
        summary=f"Reversed payment of {format_amount(payment.amount, payment.currency)}"
        + (f"; receipt {receipt.number} voided" if receipt else ""),
        actor=decider.user,
        meta=meta,
        entity_type="payment",
        entity_id=payment.id,
        changes={"reason": payment.reversal_reason, "approval_request_id": str(request.id)},
    )
    return {"payment_id": str(payment.id)}


approvals.register_handler(REVERSE_PAYMENT, _execute_reversal)


# --- Receipts --------------------------------------------------------------------


def render_receipt(db: Session, receipt: Receipt, payment: Payment) -> bytes:
    lines: list[ReceiptLine] = []
    received_from = payment.payer_name
    for allocation in get_allocations(db, payment.id):
        invoice = get_invoice(db, allocation.invoice_id)
        received_from = received_from or invoice.customer_name
        items = ", ".join(line.description for line in get_lines(db, invoice.id))
        lines.append(ReceiptLine(invoice.number, items, allocation.amount))
    confirmer = db.get(User, payment.confirmed_by_id) if payment.confirmed_by_id else None
    return receipt_pdf(
        get_org(db),
        receipt,
        payment,
        lines,
        received_from=received_from or "—",
        confirmed_by=confirmer.full_name if confirmer else None,
    )


def get_receipt_for_payment(db: Session, payment_id: uuid.UUID) -> Receipt:
    receipt = db.scalar(select(Receipt).where(Receipt.payment_id == payment_id))
    if receipt is None:
        raise NotFoundError("No receipt yet. Receipts are issued when the payment is confirmed.")
    return receipt


# --- Listing -------------------------------------------------------------------


@dataclass(frozen=True)
class PaymentFilters:
    status: PaymentStatus | None = None
    method: PaymentMethod | None = None
    q: str | None = None
    invoice_id: uuid.UUID | None = None
    unallocated: bool = False


def query_payments(filters: PaymentFilters) -> Select[Payment]:
    stmt = select(Payment).order_by(Payment.received_on.desc(), Payment.created_at.desc())
    if filters.status:
        stmt = stmt.where(Payment.status == filters.status)
    if filters.method:
        stmt = stmt.where(Payment.method == filters.method)
    if filters.q:
        like = f"%{filters.q.strip()}%"
        stmt = stmt.where(
            or_(
                Payment.external_reference.ilike(like),
                Payment.payer_name.ilike(like),
                Payment.payer_phone.ilike(like),
            )
        )
    if filters.invoice_id:
        stmt = stmt.where(
            Payment.id.in_(
                select(PaymentAllocation.payment_id).where(
                    PaymentAllocation.invoice_id == filters.invoice_id
                )
            )
        )
    if filters.unallocated:
        allocated = (
            select(func.coalesce(func.sum(PaymentAllocation.amount), 0))
            .where(PaymentAllocation.payment_id == Payment.id)
            .scalar_subquery()
        )
        stmt = stmt.where(Payment.status == PaymentStatus.CONFIRMED, Payment.amount > allocated)
    return stmt
