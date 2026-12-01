"""Events, programme, ticket types and registrations."""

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
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

Money = Numeric(14, 2)


class EventStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"  # registration closed, event still shown
    CANCELLED = "cancelled"


class Visibility(StrEnum):
    PUBLIC = "public"  # listed on the events page
    UNLISTED = "unlisted"  # only people with the link (invitation-only events)


class EventMode(StrEnum):
    IN_PERSON = "in_person"
    ONLINE = "online"
    HYBRID = "hybrid"


class Audience(StrEnum):
    MEMBER = "member"  # IIA Uganda members in good standing
    NON_MEMBER = "non_member"
    STUDENT = "student"
    ANYONE = "anyone"
    COMPLIMENTARY = "complimentary"  # staff-issued only: speakers, guests, sponsors


class RegistrationStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class RegistrationSource(StrEnum):
    ONLINE = "online"
    STAFF = "staff"
    WALK_IN = "walk_in"


class Event(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        CheckConstraint(
            "status IN ('draft', 'published', 'closed', 'cancelled')", name="status_valid"
        ),
        CheckConstraint("visibility IN ('public', 'unlisted')", name="visibility_valid"),
        CheckConstraint("mode IN ('in_person', 'online', 'hybrid')", name="mode_valid"),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity_positive"),
    )

    slug: Mapped[str] = mapped_column(CITEXT, unique=True)
    title: Mapped[str] = mapped_column(String(200))
    theme: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    banner_url: Mapped[str | None] = mapped_column(String(500))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    registration_opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    registration_closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mode: Mapped[str] = mapped_column(String(20), default=EventMode.IN_PERSON)
    venue_name: Mapped[str | None] = mapped_column(String(200))
    venue_address: Mapped[str | None] = mapped_column(Text)
    map_url: Mapped[str | None] = mapped_column(String(500))
    online_url: Mapped[str | None] = mapped_column(String(500))  # shared with registered attendees
    cpd_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    capacity: Mapped[int | None] = mapped_column(Integer)
    visibility: Mapped[str] = mapped_column(String(20), default=Visibility.PUBLIC)
    status: Mapped[str] = mapped_column(String(20), default=EventStatus.DRAFT, index=True)
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    accommodation_info: Mapped[str | None] = mapped_column(Text)
    accessibility_info: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_reason: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class EventSession(UUIDPrimaryKeyMixin, Base):
    """A programme item: talk, panel, break… Multi-day events have sessions on several days."""

    __tablename__ = "event_sessions"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ends_after_start"),)

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    track: Mapped[str | None] = mapped_column(String(100))
    room: Mapped[str | None] = mapped_column(String(100))
    speakers: Mapped[str | None] = mapped_column(String(500))
    cpd_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))


class Speaker(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "event_speakers"

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str | None] = mapped_column(String(200))
    organisation: Mapped[str | None] = mapped_column(String(200))
    bio: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(String(500))
    position: Mapped[int] = mapped_column(Integer, default=0)


class Sponsor(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "event_sponsors"

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    tier: Mapped[str | None] = mapped_column(String(50))  # e.g. Platinum, Gold, Exhibitor
    logo_url: Mapped[str | None] = mapped_column(String(500))
    website: Mapped[str | None] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer, default=0)


class TicketType(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "event_ticket_types"
    __table_args__ = (
        CheckConstraint("price >= 0", name="price_not_negative"),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="capacity_positive"),
        CheckConstraint(
            "audience IN ('member', 'non_member', 'student', 'anyone', 'complimentary')",
            name="audience_valid",
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    audience: Mapped[str] = mapped_column(String(20))
    price: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="UGX")
    capacity: Mapped[int | None] = mapped_column(Integer)
    # Sales window: early-bird is a ticket type that stops selling on a date.
    sales_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sales_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    position: Mapped[int] = mapped_column(Integer, default=0)


class Registration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One booking: who registered, who pays, and the attendees it covers."""

    __tablename__ = "event_registrations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_payment', 'confirmed', 'cancelled')", name="status_valid"
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"), index=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    source: Mapped[str] = mapped_column(String(20), default=RegistrationSource.ONLINE)
    booker_name: Mapped[str] = mapped_column(String(200))
    booker_email: Mapped[str] = mapped_column(CITEXT)
    booker_phone: Mapped[str | None] = mapped_column(String(50))
    # Optional: invoice an organisation instead of the booker (LPO / pay later).
    bill_to_name: Mapped[str | None] = mapped_column(String(200))
    bill_to_email: Mapped[str | None] = mapped_column(String(254))
    bill_to_tin: Mapped[str | None] = mapped_column(String(30))
    bill_to_address: Mapped[str | None] = mapped_column(Text)
    purchase_order: Mapped[str | None] = mapped_column(String(100))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal(0))
    currency: Mapped[str] = mapped_column(String(3), default="UGX")
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    tickets_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attendee(UUIDPrimaryKeyMixin, Base):
    """One person attending, with their own ticket."""

    __tablename__ = "event_attendees"
    __table_args__ = (
        CheckConstraint("unit_price >= 0", name="price_not_negative"),
        Index("ix_event_attendees_event_email", "event_id", "email"),
    )

    registration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("event_registrations.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"), index=True)
    ticket_type_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("event_ticket_types.id"), index=True
    )
    ticket_code: Mapped[str] = mapped_column(String(20), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    certificate_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(CITEXT)
    phone: Mapped[str | None] = mapped_column(String(50))
    organisation: Mapped[str | None] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(200))
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"), index=True)
    membership_ref: Mapped[str | None] = mapped_column(String(100))  # as typed by the registrant
    attendance_mode: Mapped[str] = mapped_column(String(20), default=EventMode.IN_PERSON)
    dietary_needs: Mapped[str | None] = mapped_column(String(300))
    accessibility_needs: Mapped[str | None] = mapped_column(String(300))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(20), index=True)  # mirrors the registration
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# Partial index: fast "places taken" counts that ignore cancelled attendees.
Index(
    "ix_event_attendees_active",
    Attendee.event_id,
    Attendee.ticket_type_id,
    postgresql_where=text("status <> 'cancelled'"),
)


class CheckInMethod(StrEnum):
    SCAN = "scan"  # QR scanned by camera or a handheld scanner
    SEARCH = "search"  # found by name at the desk
    MANUAL = "manual"  # ticket code typed in


class CheckInResult(StrEnum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"  # already checked in for this day/session
    REJECTED = "rejected"


class RejectReason(StrEnum):
    UNKNOWN_TICKET = "unknown_ticket"
    OTHER_EVENT = "other_event"
    CANCELLED = "cancelled"
    PAYMENT_PENDING = "payment_pending"
    NOT_EVENT_DAY = "not_event_day"
    UNKNOWN_SESSION = "unknown_session"


class CheckIn(Base):
    """One scan or desk look-up, accepted or not.

    The id is generated by the scanning device, so a scan made offline and
    synced twice is stored once. Attendance is the set of accepted, not-undone
    rows: one per attendee per day (session_id NULL) or per session.
    """

    __tablename__ = "event_checkins"
    __table_args__ = (
        CheckConstraint("method IN ('scan', 'search', 'manual')", name="method_valid"),
        CheckConstraint("result IN ('accepted', 'duplicate', 'rejected')", name="result_valid"),
        Index(
            "uq_event_checkins_once",
            "attendee_id",
            "day",
            "session_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("result = 'accepted' AND undone_at IS NULL"),
        ),
        Index("ix_event_checkins_event_received", "event_id", "received_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id"))
    attendee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("event_attendees.id"), index=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("event_sessions.id"))
    code: Mapped[str | None] = mapped_column(String(64))  # what was scanned or typed
    day: Mapped[date] = mapped_column(Date)  # Kampala calendar day of the scan
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # device clock
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    desk: Mapped[str] = mapped_column(String(60))
    method: Mapped[str] = mapped_column(String(10))
    result: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(30))
    override: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    scanned_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    undone_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    undo_reason: Mapped[str | None] = mapped_column(Text)
