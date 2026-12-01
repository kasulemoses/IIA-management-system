"""Membership categories, members, organisations and membership periods."""

import uuid
from datetime import date, datetime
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
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MembershipCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "membership_categories"

    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    requirements: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Fees are catalog items, so prices change in one place (with approval).
    joining_fee_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_items.id"))
    annual_fee_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("catalog_items.id"))
    reactivation_fee_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("catalog_items.id")
    )


class Lifecycle(StrEnum):
    """Set by staff. Everything else about standing is derived from payments."""

    MEMBER = "member"
    SUSPENDED = "suspended"
    RESIGNED = "resigned"
    DECEASED = "deceased"


class PeriodStatus(StrEnum):
    PENDING = "pending"  # invoiced, not yet paid
    PAID = "paid"
    CANCELLED = "cancelled"  # invoice voided


class PeriodSource(StrEnum):
    INVOICE = "invoice"
    IMPORT = "import"
    MANUAL = "manual"  # recorded by staff with approval (e.g. paid before this system)


class Organisation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An employer or corporate payer."""

    __tablename__ = "organisations"

    name: Mapped[str] = mapped_column(CITEXT, unique=True)
    tin: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(String(120))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)


class Member(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "members"
    __table_args__ = (
        CheckConstraint(
            "lifecycle IN ('member', 'suspended', 'resigned', 'deceased')", name="lifecycle_valid"
        ),
        Index("uq_members_email", "email", unique=True, postgresql_where=text("email IS NOT NULL")),
        Index(
            "uq_members_iia_global_id",
            "iia_global_id",
            unique=True,
            postgresql_where=text("iia_global_id IS NOT NULL"),
        ),
        Index(
            "ix_members_full_name_trgm",
            "full_name",
            postgresql_using="gin",
            postgresql_ops={"full_name": "gin_trgm_ops"},
        ),
        Index("ix_members_paid_through", "paid_through"),
    )

    # Membership number issued by IIA Global (this system never generates one).
    iia_global_id: Mapped[str | None] = mapped_column(CITEXT)
    title: Mapped[str | None] = mapped_column(String(30))
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    other_names: Mapped[str | None] = mapped_column(String(100))
    full_name: Mapped[str] = mapped_column(String(320))  # kept in sync for search and display
    email: Mapped[str | None] = mapped_column(CITEXT)
    phone: Mapped[str | None] = mapped_column(String(50))
    alt_phone: Mapped[str | None] = mapped_column(String(50))
    gender: Mapped[str | None] = mapped_column(String(30))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str | None] = mapped_column(String(80))
    national_id: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str | None] = mapped_column(String(80))

    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id"), index=True
    )
    employer_name: Mapped[str | None] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(200))
    sector: Mapped[str | None] = mapped_column(String(120))

    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("membership_categories.id"), index=True
    )
    lifecycle: Mapped[str] = mapped_column(String(20), default=Lifecycle.MEMBER)
    lifecycle_reason: Mapped[str | None] = mapped_column(Text)
    lifecycle_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Last day covered by a paid membership period (derived from periods).
    paid_through: Mapped[date | None] = mapped_column(Date)
    first_joined_on: Mapped[date | None] = mapped_column(Date)

    newsletter_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source: Mapped[str] = mapped_column(
        String(20), default="manual"
    )  # manual | import | application
    notes: Mapped[str | None] = mapped_column(Text)
    # Member-portal login (Phase 6).
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    # Random code behind the QR on the membership card (public verification page).
    verify_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    # Passport photo, e.g. carried over from the membership application.
    photo_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class MembershipPeriod(UUIDPrimaryKeyMixin, Base):
    """One membership year for one member, and how it was paid."""

    __tablename__ = "membership_periods"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'paid', 'cancelled')", name="status_valid"),
        CheckConstraint("year_end > year_start", name="valid_period"),
        Index(
            "uq_membership_periods_member_year",
            "member_id",
            "year_start",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("membership_categories.id"))
    year_start: Mapped[date] = mapped_column(Date)
    year_end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default=PeriodStatus.PENDING)
    source: Mapped[str] = mapped_column(String(20), default=PeriodSource.INVOICE)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    paid_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class MemberImport(UUIDPrimaryKeyMixin, Base):
    """A committed member-list import, with its row-by-row report."""

    __tablename__ = "member_imports"

    filename: Mapped[str] = mapped_column(String(255))
    column_mapping: Mapped[dict[str, Any]] = mapped_column(JSONB)
    row_count: Mapped[int] = mapped_column(Integer)
    created_count: Mapped[int] = mapped_column(Integer)
    updated_count: Mapped[int] = mapped_column(Integer)
    skipped_count: Mapped[int] = mapped_column(Integer)
    report: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    imported_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
