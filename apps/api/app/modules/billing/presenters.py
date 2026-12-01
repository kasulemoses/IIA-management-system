import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.billing.invoice_service import OPEN_STATUSES, get_lines
from app.modules.billing.models import (
    CatalogItem,
    Invoice,
    Payment,
    PaymentAllocation,
    Receipt,
    StatementImport,
    StatementLine,
)
from app.modules.billing.schemas import (
    AllocationOut,
    CatalogItemOut,
    CategoryOut,
    InvoiceLineOut,
    InvoiceOut,
    InvoicePayment,
    InvoiceSummary,
    PaymentOut,
    StatementImportOut,
    StatementLineOut,
)
from app.modules.identity.schemas import UserRef
from app.modules.identity.service import users_by_id
from app.modules.membership.models import MembershipCategory
from app.modules.settings.service import local_today


def _refs(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, UserRef]:
    users = users_by_id(db, {i for i in ids if i})
    return {k: UserRef.model_validate(v) for k, v in users.items()}


def _summary_fields(invoice: Invoice) -> dict[str, object]:
    return {
        "id": invoice.id,
        "number": invoice.number,
        "status": invoice.status,
        "customer_name": invoice.customer_name,
        "customer_email": invoice.customer_email,
        "customer_reference": invoice.customer_reference,
        "member_id": invoice.member_id,
        "organisation_id": invoice.organisation_id,
        "currency": invoice.currency,
        "total": invoice.total,
        "amount_paid": invoice.amount_paid,
        "balance": invoice.balance,
        "issue_date": invoice.issue_date,
        "due_date": invoice.due_date,
        "is_overdue": bool(
            invoice.status in OPEN_STATUSES
            and invoice.due_date
            and invoice.due_date < local_today()
        ),
        "source": invoice.source,
        "created_at": invoice.created_at,
    }


def invoice_summaries(invoices: Sequence[Invoice]) -> list[InvoiceSummary]:
    return [InvoiceSummary.model_validate(_summary_fields(i)) for i in invoices]


def invoice_detail(db: Session, invoice: Invoice) -> InvoiceOut:
    refs = _refs(db, {invoice.issued_by_id, invoice.created_by_id})
    rows = db.execute(
        select(PaymentAllocation, Payment, Receipt.number)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .outerjoin(Receipt, Receipt.payment_id == Payment.id)
        .where(PaymentAllocation.invoice_id == invoice.id)
        .order_by(Payment.received_on)
    )
    payments = [
        InvoicePayment(
            payment_id=p.id,
            amount=a.amount,
            status=p.status,
            method=p.method,
            received_on=p.received_on,
            external_reference=p.external_reference,
            receipt_number=number,
        )
        for a, p, number in rows
    ]
    return InvoiceOut.model_validate(
        {
            **_summary_fields(invoice),
            "customer_phone": invoice.customer_phone,
            "customer_address": invoice.customer_address,
            "customer_tin": invoice.customer_tin,
            "notes": invoice.notes,
            "subtotal": invoice.subtotal,
            "tax_total": invoice.tax_total,
            "source_ref": invoice.source_ref,
            "lines": [InvoiceLineOut.model_validate(line) for line in get_lines(db, invoice.id)],
            "payments": payments,
            "issued_at": invoice.issued_at,
            "issued_by": refs.get(invoice.issued_by_id) if invoice.issued_by_id else None,
            "created_by": refs.get(invoice.created_by_id) if invoice.created_by_id else None,
            "voided_at": invoice.voided_at,
            "void_reason": invoice.void_reason,
        }
    )


def payments_out(db: Session, payments: Sequence[Payment]) -> list[PaymentOut]:
    ids = [p.id for p in payments]
    allocations: dict[uuid.UUID, list[AllocationOut]] = {i: [] for i in ids}
    receipts: dict[uuid.UUID, str] = {}
    if ids:
        for alloc, invoice in db.execute(
            select(PaymentAllocation, Invoice)
            .join(Invoice, Invoice.id == PaymentAllocation.invoice_id)
            .where(PaymentAllocation.payment_id.in_(ids))
        ):
            allocations[alloc.payment_id].append(
                AllocationOut(
                    invoice_id=invoice.id,
                    invoice_number=invoice.number,
                    customer_name=invoice.customer_name,
                    amount=alloc.amount,
                )
            )
        receipts = dict(
            db.execute(
                select(Receipt.payment_id, Receipt.number).where(Receipt.payment_id.in_(ids))
            ).all()
        )
    refs = _refs(db, {p.recorded_by_id for p in payments} | {p.confirmed_by_id for p in payments})
    out = []
    for p in payments:
        allocated = sum((a.amount for a in allocations[p.id]), Decimal(0))
        out.append(
            PaymentOut(
                id=p.id,
                method=p.method,
                status=p.status,
                source=p.source,
                amount=p.amount,
                currency=p.currency,
                allocated=allocated,
                unallocated=p.amount - allocated,
                received_on=p.received_on,
                payer_name=p.payer_name,
                payer_phone=p.payer_phone,
                external_reference=p.external_reference,
                notes=p.notes,
                statement_verified=p.statement_verified,
                allocations=allocations[p.id],
                receipt_number=receipts.get(p.id),
                recorded_by=refs.get(p.recorded_by_id) if p.recorded_by_id else None,
                confirmed_by=refs.get(p.confirmed_by_id) if p.confirmed_by_id else None,
                confirmed_at=p.confirmed_at,
                rejected_reason=p.rejected_reason,
                reversal_reason=p.reversal_reason,
                created_at=p.created_at,
            )
        )
    return out


def categories_out(db: Session, categories: Sequence[MembershipCategory]) -> list[CategoryOut]:
    item_ids = {
        i
        for c in categories
        for i in (c.joining_fee_item_id, c.annual_fee_item_id, c.reactivation_fee_item_id)
        if i
    }
    items = (
        {
            i.id: CatalogItemOut.model_validate(i)
            for i in db.scalars(select(CatalogItem).where(CatalogItem.id.in_(item_ids)))
        }
        if item_ids
        else {}
    )
    return [
        CategoryOut(
            id=c.id,
            code=c.code,
            name=c.name,
            description=c.description,
            requirements=c.requirements,
            is_active=c.is_active,
            sort_order=c.sort_order,
            joining_fee=items.get(c.joining_fee_item_id) if c.joining_fee_item_id else None,
            annual_fee=items.get(c.annual_fee_item_id) if c.annual_fee_item_id else None,
            reactivation_fee=items.get(c.reactivation_fee_item_id)
            if c.reactivation_fee_item_id
            else None,
        )
        for c in categories
    ]


def imports_out(db: Session, batches: Sequence[StatementImport]) -> list[StatementImportOut]:
    refs = _refs(db, {b.uploaded_by_id for b in batches})
    return [
        StatementImportOut.model_validate(
            {
                **{
                    k: getattr(b, k)
                    for k in (
                        "id",
                        "source",
                        "filename",
                        "row_count",
                        "credit_count",
                        "matched_count",
                        "duplicate_count",
                        "uploaded_at",
                    )
                },
                "uploaded_by": refs.get(b.uploaded_by_id) if b.uploaded_by_id else None,
            }
        )
        for b in batches
    ]


def lines_out(db: Session, lines: Sequence[StatementLine]) -> list[StatementLineOut]:
    invoice_ids = {line.suggested_invoice_id for line in lines if line.suggested_invoice_id}
    numbers = (
        dict(
            db.execute(select(Invoice.id, Invoice.number).where(Invoice.id.in_(invoice_ids))).all()
        )
        if invoice_ids
        else {}
    )
    return [
        StatementLineOut(
            id=line.id,
            import_id=line.import_id,
            source=line.source,
            line_number=line.line_number,
            transaction_date=line.transaction_date,
            amount=line.amount,
            reference=line.reference,
            payer_name=line.payer_name,
            payer_phone=line.payer_phone,
            narration=line.narration,
            status=line.status,
            payment_id=line.payment_id,
            suggested_invoice_id=line.suggested_invoice_id,
            suggested_invoice_number=numbers.get(line.suggested_invoice_id)
            if line.suggested_invoice_id
            else None,
            error=line.error,
        )
        for line in lines
    ]
