"""Billing: catalog, invoices, payments, allocations, receipts, bank/mobile-money statements.

Amounts are NUMERIC(14,2) in the invoice/payment currency (UGX by default).
Issued invoices and confirmed payments are never edited; corrections are
voids and reversals, each approved by a second person.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

Money = Numeric(14, 2)


class ItemKind(StrEnum):
    MEMBERSHIP_JOINING = "membership_joining"
    MEMBERSHIP_SUBSCRIPTION = "membership_subscription"
    MEMBERSHIP_REACTIVATION = "membership_reactivation"
    EVENT = "event"
    TRAINING = "training"
    LETTER = "letter"
    DONATION = "donation"
    SPONSORSHIP = "sponsorship"
    ADVERTISING = "advertising"
    OTHER = "other"


class InvoiceStatus(StrEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    VOID = "void"


class PaymentMethod(StrEnum):
    MTN_MOBILE_MONEY = "mtn_mobile_money"
    AIRTEL_MONEY = "airtel_money"
    BANK_TRANSFER = "bank_transfer"
    CASH = "cash"
    CHEQUE = "cheque"
    CARD = "card"
    OTHER = "other"


class PaymentStatus(StrEnum):
    PENDING = "pending"  # recorded, waiting for Finance to confirm
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    REVERSED = "reversed"


class PaymentSource(StrEnum):
    MANUAL = "manual"  # recorded by staff (cash, cheque, bank slip)
    STATEMENT = "statement"  # created from an imported statement line
    SUBMITTED = "submitted"  # transaction ID submitted by the payer (Phase 6)
    GATEWAY = "gateway"  # online payment gateway (Phase 12)


class StatementSource(StrEnum):
    MTN = "mtn"
    AIRTEL = "airtel"
    BANK = "bank"


class StatementLineStatus(StrEnum):
    UNMATCHED = "unmatched"
    MATCHED = "matched"  # linked to a payment
    IGNORED = "ignored"  # debit / zero / not ours
    DUPLICATE = "duplicate"  # already imported in an earlier file


class CatalogItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Something IIA Uganda charges for, with its current price."""

    __tablename__ = "catalog_items"
    __table_args__ = (
        CheckConstraint("unit_price >= 0", name="price_not_negative"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="tax_rate_valid"),
    )

    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    kind: Mapped[str] = mapped_column(String(40))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="UGX", server_default="UGX")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(0), server_default="0")
    # Donations: the payer chooses the amount.
    allow_custom_amount: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Ledger/ERP account code for exports to the accounting system.
    revenue_account: Mapped[str | None] = mapped_column(String(50))


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','issued','partially_paid','paid','void')", name="status_valid"
        ),
        CheckConstraint("amount_paid >= 0 AND amount_paid <= total", name="paid_within_total"),
        CheckConstraint("status = 'draft' OR number IS NOT NULL", name="issued_has_number"),
    )

    number: Mapped[str | None] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20), default=InvoiceStatus.DRAFT, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="UGX")

    # Who is billed: a snapshot, plus optional links to the member / organisation record.
    customer_name: Mapped[str] = mapped_column(String(200))
    customer_email: Mapped[str | None] = mapped_column(String(254))
    customer_phone: Mapped[str | None] = mapped_column(String(50))
    customer_address: Mapped[str | None] = mapped_column(Text)
    customer_tin: Mapped[str | None] = mapped_column(String(30))
    # Free-text reference the payer may quote, e.g. membership number.
    customer_reference: Mapped[str | None] = mapped_column(String(100))
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"), index=True)
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id"), index=True
    )

    issue_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    subtotal: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    tax_total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    amount_paid: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    notes: Mapped[str | None] = mapped_column(Text)

    # What created it: "manual", "membership_application", "event_registration", ...
    source: Mapped[str] = mapped_column(String(40), default="manual")
    source_ref: Mapped[str | None] = mapped_column(String(100))

    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    issued_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)

    @property
    def balance(self) -> Decimal:
        return self.total - self.amount_paid


class InvoiceLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="price_not_negative"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    catalog_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_items.id"))
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(0))
    line_subtotal: Mapped[Decimal] = mapped_column(Money)
    line_tax: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "status IN ('pending','confirmed','rejected','reversed')", name="status_valid"
        ),
        # A transaction ID can only be used once per payment method.
        Index(
            "uq_payments_method_reference",
            "method",
            "external_reference",
            unique=True,
            postgresql_where=text("external_reference IS NOT NULL AND status <> 'rejected'"),
        ),
    )

    method: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default=PaymentStatus.PENDING, index=True)
    source: Mapped[str] = mapped_column(String(20), default=PaymentSource.MANUAL)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="UGX")
    received_on: Mapped[date] = mapped_column(Date)
    payer_name: Mapped[str | None] = mapped_column(String(200))
    payer_phone: Mapped[str | None] = mapped_column(String(50))
    # Mobile money transaction ID, bank reference, cheque number...
    external_reference: Mapped[str | None] = mapped_column(CITEXT)
    notes: Mapped[str | None] = mapped_column(Text)
    # True once the money is seen on an imported statement.
    statement_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    confirmed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversal_reason: Mapped[str | None] = mapped_column(Text)


class PaymentAllocation(UUIDPrimaryKeyMixin, Base):
    """How much of a payment settles which invoice. Only counts once the payment is confirmed."""

    __tablename__ = "payment_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        UniqueConstraint("payment_id", "invoice_id"),
    )

    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Receipt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "receipts"

    number: Mapped[str] = mapped_column(String(40), unique=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    issued_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StatementImport(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "statement_imports"

    source: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(255))
    column_mapping: Mapped[dict[str, Any]] = mapped_column(JSONB)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    credit_count: Mapped[int] = mapped_column(Integer, default=0)
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class StatementLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "statement_lines"
    __table_args__ = (
        # The same transaction can't be imported twice from the same channel.
        Index(
            "uq_statement_lines_source_reference",
            "source",
            "reference",
            unique=True,
            postgresql_where=text("reference IS NOT NULL AND status <> 'duplicate'"),
        ),
    )

    import_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("statement_imports.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(20))
    line_number: Mapped[int] = mapped_column(Integer)
    transaction_date: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal | None] = mapped_column(Money)
    reference: Mapped[str | None] = mapped_column(CITEXT)
    payer_name: Mapped[str | None] = mapped_column(String(200))
    payer_phone: Mapped[str | None] = mapped_column(String(50))
    narration: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id"))
    # Invoice number spotted in the reference/narration, to speed up matching.
    suggested_invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"))
    error: Mapped[str | None] = mapped_column(Text)
