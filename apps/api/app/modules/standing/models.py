"""Letters of good standing."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin


class LetterStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    ISSUED = "issued"
    CANCELLED = "cancelled"


class GoodStandingLetter(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "good_standing_letters"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_payment', 'issued', 'cancelled')", name="status_valid"
        ),
    )

    number: Mapped[str] = mapped_column(String(40), unique=True)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default=LetterStatus.PENDING_PAYMENT)
    # Random code behind the QR on the letter, for the public check.
    verify_code: Mapped[str] = mapped_column(String(16), unique=True)
    addressed_to: Mapped[str | None] = mapped_column(String(300))
    purpose: Mapped[str | None] = mapped_column(Text)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The member's paid-up date when the letter was issued.
    valid_until: Mapped[date | None] = mapped_column(Date)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
