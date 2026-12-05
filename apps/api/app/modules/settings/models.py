"""Organisation-wide settings (a single row) and gap-free document numbering."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class OrganisationSettings(Base):
    __tablename__ = "organisation_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint(
            "membership_year_start_month BETWEEN 1 AND 12", name="year_start_month_valid"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    legal_name: Mapped[str] = mapped_column(String(200))
    short_name: Mapped[str] = mapped_column(String(50))
    tin: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str] = mapped_column(Text, default="", server_default="")
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(254))
    website: Mapped[str | None] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3), default="UGX", server_default="UGX")
    # 6 = membership year runs June-May.
    membership_year_start_month: Mapped[int] = mapped_column(Integer, default=6)
    invoice_prefix: Mapped[str] = mapped_column(String(10), default="INV")
    receipt_prefix: Mapped[str] = mapped_column(String(10), default="RCT")
    invoice_due_days: Mapped[int] = mapped_column(Integer, default=30)
    # Shown on invoices: bank account(s), MTN/Airtel merchant codes, etc.
    payment_instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    invoice_footer: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Maker-checker for manually recorded payments: the person confirming a
    # payment must not be the person who recorded it.
    payments_require_second_person: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    # Days after a membership year ends during which a member stays in good standing.
    grace_period_days: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    # Lapsed for longer than this: the member pays the reactivation fee (questionnaire 5.7).
    reactivation_after_years: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    # Renewal reminders: days before the paid-up date (negative = days after it).
    renewal_reminder_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer),
        default=lambda: [60, 30, 14, 7, 0, -30],
        server_default="{60,30,14,7,0,-30}",
    )
    # Event reminders: days before the event starts, to confirmed attendees.
    event_reminder_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), default=lambda: [7, 1], server_default="{7,1}"
    )
    # Unpaid event registrations get a payment reminder every this many days (0 = off).
    event_payment_reminder_every_days: Mapped[int] = mapped_column(
        Integer, default=3, server_default="3"
    )
    birthday_greetings: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Hour of the day (Kampala time) when reminders and greetings go out.
    daily_jobs_hour: Mapped[int] = mapped_column(Integer, default=8, server_default="8")
    # CPD hours each member should earn per calendar year (0 = no target yet).
    cpd_annual_target_hours: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Month (1-12) from which members below the target get one reminder a year (0 = off).
    cpd_reminder_month: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    # Who signs letters of good standing and attendance certificates.
    letter_signatory_name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    letter_signatory_title: Mapped[str] = mapped_column(
        String(200), default="Chief Executive Officer", server_default="Chief Executive Officer"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DocumentSequence(Base):
    """Next number per document type and year. Rows are locked while numbering,
    so numbers are unique and have no gaps even under concurrent requests."""

    __tablename__ = "document_sequences"

    key: Mapped[str] = mapped_column(String(30), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    next_value: Mapped[int] = mapped_column(Integer, default=1)
