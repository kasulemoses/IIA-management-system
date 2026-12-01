"""Member portal: profile change requests, notices and support requests."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChangeStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class ProfileChangeRequest(UUIDPrimaryKeyMixin, Base):
    """Changes to identity details (name, email, ID...) that staff check first."""

    __tablename__ = "profile_change_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'withdrawn')", name="status_valid"
        ),
        # One request waiting for review per member keeps reviews simple.
        Index(
            "uq_profile_change_requests_pending",
            "member_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    # {field: {"from": str | None, "to": str | None}}
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default=ChangeStatus.PENDING, index=True)
    requested_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class NoticeAudience(StrEnum):
    ALL_MEMBERS = "all_members"
    GOOD_STANDING = "good_standing"


class Notice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A message shown in the member portal (email/SMS announcements come later)."""

    __tablename__ = "portal_notices"
    __table_args__ = (
        CheckConstraint("audience IN ('all_members', 'good_standing')", name="audience_valid"),
    )

    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(20), default=NoticeAudience.ALL_MEMBERS)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Null = draft. Shown from this moment until expires_at.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class NoticeRead(Base):
    __tablename__ = "portal_notice_reads"

    notice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portal_notices.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), primary_key=True
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SupportCategory(StrEnum):
    MEMBERSHIP = "membership"
    BILLING = "billing"
    EVENTS = "events"
    CPD = "cpd"
    ACCOUNT = "account"
    OTHER = "other"


class SupportStatus(StrEnum):
    OPEN = "open"  # waiting for staff
    ANSWERED = "answered"  # waiting for the member
    CLOSED = "closed"


class SupportRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "support_requests"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'answered', 'closed')", name="status_valid"),
        CheckConstraint(
            "category IN ('membership', 'billing', 'events', 'cpd', 'account', 'other')",
            name="category_valid",
        ),
    )

    reference: Mapped[str] = mapped_column(String(40), unique=True)
    member_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    subject: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=SupportStatus.OPEN, index=True)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class SupportMessage(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "support_messages"

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("support_requests.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    from_staff: Mapped[bool] = mapped_column(Boolean)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
