"""Outgoing messages (email and SMS), their wording, scheduled jobs and announcements."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Channel(StrEnum):
    EMAIL = "email"
    SMS = "sms"


class MessageStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"  # gave up after the last retry
    CANCELLED = "cancelled"


class OutboundMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One email or SMS. Written in the same transaction as the action that caused
    it, then sent by the delivery worker, so nothing is lost if a provider is down.
    """

    __tablename__ = "outbound_messages"
    __table_args__ = (
        CheckConstraint("channel IN ('email', 'sms')", name="channel_valid"),
        CheckConstraint("status IN ('queued', 'sent', 'failed', 'cancelled')", name="status_valid"),
        # The worker's query: queued messages whose next attempt is due.
        Index(
            "ix_outbound_messages_due",
            "next_attempt_at",
            postgresql_where="status = 'queued'",
        ),
        Index("ix_outbound_messages_created_at", "created_at"),
    )

    channel: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default=MessageStatus.QUEUED, index=True)
    to: Mapped[str] = mapped_column(String(254), index=True)
    subject: Mapped[str] = mapped_column(String(300), default="", server_default="")
    body: Mapped[str] = mapped_column(Text)
    # What kind of message this is, e.g. "renewal.reminder", "announcement".
    category: Mapped[str] = mapped_column(String(60), default="general", index=True)
    # Contains a sign-in or password link: staff see that it was sent, never its text.
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Which backend handled it ("smtp", "firestore", "console", ...). "console"
    # means it was only written to the server log, not delivered.
    backend: Mapped[str | None] = mapped_column(String(20))
    provider_ref: Mapped[str | None] = mapped_column(String(300))
    announcement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("announcements.id", ondelete="SET NULL"), index=True
    )


class OutboundAttachment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "outbound_attachments"

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_messages.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(100))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class MessageTemplate(Base):
    """Staff-edited wording for a message. Without a row, the built-in default is used."""

    __tablename__ = "message_templates"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    # Null = no SMS for this message.
    sms_body: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JobRun(UUIDPrimaryKeyMixin, Base):
    """One run of a daily job. The unique key stops two servers running it twice."""

    __tablename__ = "job_runs"
    __table_args__ = (UniqueConstraint("job", "run_date"),)

    job: Mapped[str] = mapped_column(String(60))
    run_date: Mapped[date] = mapped_column(Date)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[str | None] = mapped_column(Text)


class SentReminder(UUIDPrimaryKeyMixin, Base):
    """Remembers each scheduled message sent, so a job can run any number of times
    and still send each reminder once. `key` identifies the occasion, e.g. the
    reminder's days-before or the birthday's year.
    """

    __tablename__ = "sent_reminders"
    __table_args__ = (UniqueConstraint("kind", "subject_id", "key"),)

    kind: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    key: Mapped[str] = mapped_column(String(40))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnnouncementStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    SENT = "sent"
    REJECTED = "rejected"


class AnnouncementAudience(StrEnum):
    ALL_MEMBERS = "all_members"
    GOOD_STANDING = "good_standing"
    NOT_GOOD_STANDING = "not_good_standing"
    EVENT_ATTENDEES = "event_attendees"


class Announcement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A message to many members at once. Management approves it before it goes out."""

    __tablename__ = "announcements"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'sent', 'rejected')", name="status_valid"
        ),
        CheckConstraint(
            "audience IN ('all_members', 'good_standing', 'not_good_standing', 'event_attendees')",
            name="audience_valid",
        ),
        CheckConstraint("send_email OR send_sms OR post_notice", name="has_channel"),
    )

    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    sms_body: Mapped[str | None] = mapped_column(String(480))
    audience: Mapped[str] = mapped_column(String(20), default=AnnouncementAudience.ALL_MEMBERS)
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id"))
    send_email: Mapped[bool] = mapped_column(Boolean, default=True)
    send_sms: Mapped[bool] = mapped_column(Boolean, default=False)
    post_notice: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default=AnnouncementStatus.DRAFT, index=True)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("approval_requests.id")
    )
    notice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("portal_notices.id"))
    email_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sms_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
