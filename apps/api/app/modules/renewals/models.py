"""Renewal reminders already sent, so each one goes out once."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, UUIDPrimaryKeyMixin


class RenewalReminder(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "renewal_reminders"
    __table_args__ = (UniqueConstraint("member_id", "paid_through", "days_before"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    # The paid-up date the reminder was about, and how many days before it (negative = after).
    paid_through: Mapped[date] = mapped_column(Date)
    days_before: Mapped[int] = mapped_column(Integer)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
