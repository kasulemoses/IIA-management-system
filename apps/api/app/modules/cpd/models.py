"""Continuing professional development (CPD) hours and attendance certificates."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CpdSource(StrEnum):
    EVENT = "event"  # credited automatically for attending a paid IIA Uganda event
    EXTERNAL = "external"  # submitted by the member with evidence
    MANUAL = "manual"  # added by staff


class CpdStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ActivityType(StrEnum):
    CONFERENCE = "conference"
    TRAINING = "training"
    WORKSHOP = "workshop"
    WEBINAR = "webinar"
    SELF_STUDY = "self_study"
    TEACHING = "teaching"
    OTHER = "other"


ACTIVITY_LABELS: dict[str, str] = {
    ActivityType.CONFERENCE: "Conference or seminar",
    ActivityType.TRAINING: "Training course",
    ActivityType.WORKSHOP: "Workshop",
    ActivityType.WEBINAR: "Webinar",
    ActivityType.SELF_STUDY: "Structured self-study",
    ActivityType.TEACHING: "Teaching or presenting",
    ActivityType.OTHER: "Other",
}


class CpdRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Hours of CPD for one member. Only approved records count."""

    __tablename__ = "cpd_records"
    __table_args__ = (
        CheckConstraint("source IN ('event', 'external', 'manual')", name="source_valid"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status_valid"),
        CheckConstraint("hours > 0", name="hours_positive"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(300))
    provider: Mapped[str | None] = mapped_column(String(200))
    activity_type: Mapped[str] = mapped_column(String(30), default=ActivityType.OTHER)
    activity_date: Mapped[date] = mapped_column(Date, index=True)
    hours: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    # Hours the member asked for, when a reviewer approved a different number.
    hours_claimed: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    description: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id"), index=True)
    # One event credit per ticket.
    attendee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("event_attendees.id"), unique=True
    )
    evidence_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id"))
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)


class AttendanceCertificate(UUIDPrimaryKeyMixin, Base):
    """Certificate of attendance for one ticket, issued once the event has ended."""

    __tablename__ = "attendance_certificates"

    attendee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("event_attendees.id"), unique=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"), index=True)
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"), index=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    # Random code behind the QR on the certificate, for the public check.
    verify_code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    cpd_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    # True when management cleared an attendee who had not paid.
    cleared: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
