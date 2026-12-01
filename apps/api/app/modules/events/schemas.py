import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field

from app.modules.events.models import (
    Audience,
    CheckInMethod,
    CheckInResult,
    EventMode,
    EventStatus,
    RegistrationSource,
    RegistrationStatus,
    Visibility,
)

Url = Annotated[str, Field(max_length=500, pattern=r"^https?://")]
Short = Annotated[str, Field(max_length=200)]
LongText = Annotated[str, Field(max_length=20_000)]
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Hours = Annotated[Decimal, Field(ge=0, le=200, max_digits=5, decimal_places=1)]


# --- Events --------------------------------------------------------------------


class EventFieldsBase(BaseModel):
    theme: Annotated[str, Field(max_length=300)] | None = None
    summary: Annotated[str, Field(max_length=500)] | None = None
    description: LongText | None = None
    banner_url: Url | None = None
    registration_opens_at: AwareDatetime | None = None
    registration_closes_at: AwareDatetime | None = None
    mode: EventMode | None = None
    venue_name: Short | None = None
    venue_address: Annotated[str, Field(max_length=1000)] | None = None
    map_url: Url | None = None
    online_url: Url | None = None
    cpd_hours: Hours | None = None
    capacity: Annotated[int, Field(gt=0, le=100_000)] | None = None
    visibility: Visibility | None = None
    contact_name: Short | None = None
    contact_email: EmailStr | None = None
    contact_phone: Annotated[str, Field(max_length=50)] | None = None
    accommodation_info: LongText | None = None
    accessibility_info: LongText | None = None
    terms: LongText | None = None


class EventCreate(EventFieldsBase):
    title: Annotated[str, Field(min_length=3, max_length=200)]
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class EventUpdate(EventFieldsBase):
    title: Annotated[str, Field(min_length=3, max_length=200)] | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None


class EventStats(BaseModel):
    places_taken: int
    confirmed: int
    pending_payment: int
    registrations: int
    expected_income: Decimal


class EventSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    theme: str | None
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    mode: EventMode
    status: EventStatus
    visibility: Visibility
    capacity: int | None
    stats: EventStats | None = None


class SessionIn(BaseModel):
    title: Annotated[str, Field(min_length=2, max_length=200)]
    description: Annotated[str, Field(max_length=4000)] | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    track: Annotated[str, Field(max_length=100)] | None = None
    room: Annotated[str, Field(max_length=100)] | None = None
    speakers: Annotated[str, Field(max_length=500)] | None = None
    cpd_hours: Hours | None = None


class SessionUpdate(BaseModel):
    title: Annotated[str, Field(min_length=2, max_length=200)] | None = None
    description: Annotated[str, Field(max_length=4000)] | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    track: Annotated[str, Field(max_length=100)] | None = None
    room: Annotated[str, Field(max_length=100)] | None = None
    speakers: Annotated[str, Field(max_length=500)] | None = None
    cpd_hours: Hours | None = None


class SessionOut(SessionIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    starts_at: datetime
    ends_at: datetime


class SpeakerIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)]
    role: Short | None = None
    organisation: Short | None = None
    bio: Annotated[str, Field(max_length=4000)] | None = None
    photo_url: Url | None = None
    position: int = 0


class SpeakerUpdate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)] | None = None
    role: Short | None = None
    organisation: Short | None = None
    bio: Annotated[str, Field(max_length=4000)] | None = None
    photo_url: Url | None = None
    position: int | None = None


class SpeakerOut(SpeakerIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class SponsorIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)]
    tier: Annotated[str, Field(max_length=50)] | None = None
    logo_url: Url | None = None
    website: Url | None = None
    position: int = 0


class SponsorUpdate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=200)] | None = None
    tier: Annotated[str, Field(max_length=50)] | None = None
    logo_url: Url | None = None
    website: Url | None = None
    position: int | None = None


class SponsorOut(SponsorIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class TicketTypeIn(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    description: Annotated[str, Field(max_length=500)] | None = None
    audience: Audience
    price: Price
    capacity: Annotated[int, Field(gt=0, le=100_000)] | None = None
    sales_start_at: AwareDatetime | None = None
    sales_end_at: AwareDatetime | None = None
    is_active: bool = True
    position: int = 0


class TicketTypeUpdate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None
    audience: Audience | None = None
    price: Price | None = None
    capacity: Annotated[int, Field(gt=0, le=100_000)] | None = None
    sales_start_at: AwareDatetime | None = None
    sales_end_at: AwareDatetime | None = None
    is_active: bool | None = None
    position: int | None = None


class TicketTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    audience: Audience
    price: Decimal
    currency: str
    capacity: int | None
    sales_start_at: datetime | None
    sales_end_at: datetime | None
    is_active: bool
    position: int
    sold: int = 0
    on_sale: bool = False


class EventOut(EventSummary):
    summary: str | None
    description: str
    banner_url: str | None
    registration_opens_at: datetime | None
    registration_closes_at: datetime | None
    venue_address: str | None
    map_url: str | None
    online_url: str | None
    cpd_hours: Decimal | None
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    accommodation_info: str | None
    accessibility_info: str | None
    terms: str | None
    published_at: datetime | None
    cancelled_reason: str | None
    created_at: datetime
    registration_open: bool
    registration_closed_reason: str | None
    sessions: list[SessionOut]
    speakers: list[SpeakerOut]
    sponsors: list[SponsorOut]
    ticket_types: list[TicketTypeOut]


class CancelEvent(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=2000)]


# --- Public --------------------------------------------------------------------


class PublicTicket(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    audience: Audience
    price: Decimal
    currency: str
    sales_end_at: datetime | None
    remaining: int | None
    sold_out: bool


class PublicEventSummary(BaseModel):
    slug: str
    title: str
    theme: str | None
    summary: str | None
    banner_url: str | None
    starts_at: datetime
    ends_at: datetime
    mode: EventMode
    venue_name: str | None
    cpd_hours: Decimal | None
    from_price: Decimal | None
    currency: str
    registration_open: bool
    registration_closed_reason: str | None
    places_left: int | None


class PublicEvent(PublicEventSummary):
    description: str
    venue_address: str | None
    map_url: str | None
    registration_closes_at: datetime | None
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    accommodation_info: str | None
    accessibility_info: str | None
    terms: str | None
    sessions: list[SessionOut]
    speakers: list[SpeakerOut]
    sponsors: list[SponsorOut]
    tickets: list[PublicTicket]


class MemberCheckIn(BaseModel):
    email: EmailStr | None = None
    membership_ref: Annotated[str, Field(max_length=100)] | None = None


class MemberCheckOut(BaseModel):
    eligible: bool
    message: str


# --- Registrations ---------------------------------------------------------------


class AttendeeIn(BaseModel):
    ticket_type_id: uuid.UUID
    full_name: Annotated[str, Field(min_length=2, max_length=200)]
    email: EmailStr | None = None
    phone: Annotated[str, Field(max_length=50)] | None = None
    certificate_name: Short | None = None
    organisation: Short | None = None
    job_title: Short | None = None
    membership_ref: Annotated[str, Field(max_length=100)] | None = None
    attendance_mode: EventMode = EventMode.IN_PERSON
    dietary_needs: Annotated[str, Field(max_length=300)] | None = None
    accessibility_needs: Annotated[str, Field(max_length=300)] | None = None


class BookingIn(BaseModel):
    booker_name: Annotated[str, Field(min_length=2, max_length=200)]
    booker_email: EmailStr
    booker_phone: Annotated[str, Field(max_length=50)] | None = None
    bill_to_name: Short | None = None
    bill_to_email: EmailStr | None = None
    bill_to_tin: Annotated[str, Field(max_length=30)] | None = None
    bill_to_address: Annotated[str, Field(max_length=1000)] | None = None
    purchase_order: Annotated[str, Field(max_length=100)] | None = None
    attendees: Annotated[list[AttendeeIn], Field(min_length=1, max_length=50)]


class StaffBookingIn(BookingIn):
    source: RegistrationSource = RegistrationSource.STAFF
    notes: Annotated[str, Field(max_length=2000)] | None = None


class AttendeeOut(BaseModel):
    id: uuid.UUID
    full_name: str
    certificate_name: str | None
    email: str | None
    phone: str | None
    organisation: str | None
    job_title: str | None
    ticket_type: str
    ticket_code: str
    unit_price: Decimal
    is_member: bool
    attendance_mode: str
    dietary_needs: str | None
    accessibility_needs: str | None
    status: RegistrationStatus


class BookingConfirmation(BaseModel):
    """Shown to the person who registered online."""

    reference: str
    status: RegistrationStatus
    event_title: str
    event_slug: str
    total: Decimal
    currency: str
    invoice_number: str | None
    invoice_balance: Decimal | None
    payment_instructions: str | None
    attendees: list[AttendeeOut]


class RegistrationOut(BaseModel):
    id: uuid.UUID
    reference: str
    status: RegistrationStatus
    source: RegistrationSource
    booker_name: str
    booker_email: str
    booker_phone: str | None
    bill_to_name: str | None
    purchase_order: str | None
    total: Decimal
    currency: str
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    invoice_status: str | None
    notes: str | None
    created_at: datetime
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    tickets_sent_at: datetime | None
    attendees: list[AttendeeOut]


class CancelRegistration(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=2000)]


class SendTicketsOut(BaseModel):
    registrations: int
    emails: int


# --- Tickets (public) ------------------------------------------------------------


class PublicTicketView(BaseModel):
    """What the holder of a ticket link sees."""

    code: str
    display_code: str
    attendee_name: str
    organisation: str | None
    ticket_type: str
    status: RegistrationStatus
    reference: str
    event_title: str
    event_slug: str
    starts_at: datetime
    ends_at: datetime
    mode: EventMode
    venue_name: str | None
    venue_address: str | None
    map_url: str | None
    online_url: str | None  # only once confirmed


# --- Check-in --------------------------------------------------------------------


class CheckInEventOut(BaseModel):
    id: uuid.UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    status: EventStatus
    is_today: bool


class ManifestSession(BaseModel):
    id: uuid.UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    room: str | None


class ManifestTicketType(BaseModel):
    id: uuid.UUID
    name: str


class ManifestAttendeeOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    organisation: str | None
    email: str | None
    ticket_type_id: uuid.UUID
    status: RegistrationStatus
    reference: str
    online_only: bool


class CheckInRecord(BaseModel):
    id: uuid.UUID
    attendee_id: uuid.UUID
    day: date
    session_id: uuid.UUID | None
    scanned_at: datetime
    desk: str
    active: bool


class Manifest(BaseModel):
    event_id: uuid.UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    venue_name: str | None
    days: list[date]
    sessions: list[ManifestSession]
    ticket_types: list[ManifestTicketType]
    attendees: list[ManifestAttendeeOut]
    checkins: list[CheckInRecord]
    can_override: bool
    generated_at: datetime
    cursor: datetime


class ScanIn(BaseModel):
    id: uuid.UUID
    code: Annotated[str, Field(max_length=300)] | None = None
    attendee_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    scanned_at: AwareDatetime
    desk: Annotated[str, Field(min_length=1, max_length=60)]
    method: CheckInMethod = CheckInMethod.SCAN
    override: bool = False


class SyncIn(BaseModel):
    scans: Annotated[list[ScanIn], Field(max_length=500)] = []
    since: AwareDatetime | None = None


class ScanResultOut(BaseModel):
    id: uuid.UUID
    result: CheckInResult
    reason: str | None
    message: str
    override: bool
    attendee_id: uuid.UUID | None
    attendee_name: str | None
    organisation: str | None
    ticket_type: str | None
    day: date
    session_id: uuid.UUID | None
    scanned_at: datetime
    desk: str


class SyncOut(BaseModel):
    results: list[ScanResultOut]
    checkins: list[CheckInRecord]
    cursor: datetime


class UndoCheckIn(BaseModel):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class CountRowOut(BaseModel):
    key: str
    label: str
    expected: int
    checked_in: int


class DeskCount(BaseModel):
    desk: str
    checked_in: int


class DayCount(BaseModel):
    day: date
    checked_in: int


class RecentScanOut(BaseModel):
    id: uuid.UUID
    result: CheckInResult
    reason: str | None
    override: bool
    attendee_name: str | None
    ticket_type: str | None
    code: str | None
    desk: str
    method: CheckInMethod
    day: date
    session_id: uuid.UUID | None
    scanned_at: datetime
    scanned_by: str | None
    undone: bool


class CheckInStatsOut(BaseModel):
    day: date
    session_id: uuid.UUID | None
    days: list[date]
    expected: int
    checked_in: int
    pending_payment: int
    rejected: int
    duplicates: int
    by_ticket_type: list[CountRowOut]
    by_desk: list[DeskCount]
    by_day: list[DayCount]
    by_session: list[CountRowOut]
    recent: list[RecentScanOut]


class AttendanceRowOut(BaseModel):
    attendee_id: uuid.UUID
    name: str
    organisation: str | None
    email: str | None
    ticket_type: str
    ticket_code: str
    reference: str
    status: RegistrationStatus
    days: list[date]
    sessions: list[str]
    first_check_in: datetime | None
