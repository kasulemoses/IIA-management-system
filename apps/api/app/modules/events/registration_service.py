"""Registering people for events.

- One booking (Registration) covers one or more attendees, each with a ticket.
- Member tickets are only for members in good standing, matched by email or
  IIA Global ID. Everyone else must choose a non-member ticket.
- Paid bookings get an invoice; the place is held until it's paid (IIA
  policy: pay later is fine). When Finance confirms payment the booking is
  confirmed automatically; voiding the invoice cancels it.
- Free bookings (free events, complimentary tickets) are confirmed at once.
- Capacity is checked with the event row locked, so two people can't take the
  last place at the same time.
"""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.email import EmailMessage, EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.billing import hooks, invoice_service
from app.modules.billing.models import Invoice, InvoiceStatus
from app.modules.billing.money import ZERO, format_amount
from app.modules.events import tickets as tickets_module
from app.modules.events.event_service import (
    get_event,
    places_taken,
    registration_open,
    taken_by_ticket_type,
    ticket_on_sale,
)
from app.modules.events.models import (
    Attendee,
    Audience,
    Event,
    EventMode,
    Registration,
    RegistrationSource,
    RegistrationStatus,
    TicketType,
)
from app.modules.identity.models import User
from app.modules.membership.member_service import member_status
from app.modules.membership.models import Member
from app.modules.membership.status import GOOD_STANDING
from app.modules.settings.service import get_org, next_number

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I


def new_ticket_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(10))


@dataclass(frozen=True)
class AttendeeInput:
    ticket_type_id: uuid.UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    certificate_name: str | None = None
    organisation: str | None = None
    job_title: str | None = None
    membership_ref: str | None = None
    attendance_mode: str = EventMode.IN_PERSON
    dietary_needs: str | None = None
    accessibility_needs: str | None = None


@dataclass(frozen=True)
class BookingInput:
    booker_name: str
    booker_email: str
    attendees: list[AttendeeInput]
    booker_phone: str | None = None
    bill_to_name: str | None = None
    bill_to_email: str | None = None
    bill_to_tin: str | None = None
    bill_to_address: str | None = None
    purchase_order: str | None = None
    notes: str | None = None


@dataclass
class BookingResult:
    registration: Registration
    attendees: list[Attendee]
    invoice: Invoice | None
    warnings: list[str] = field(default_factory=list)


def find_member(db: Session, *, email: str | None, ref: str | None) -> Member | None:
    """Match an attendee to a member record by IIA Global ID or email."""
    conditions = []
    if ref and ref.strip():
        conditions.append(Member.iia_global_id == ref.strip())
    if email and email.strip():
        conditions.append(Member.email == email.strip())
    if not conditions:
        return None
    return db.scalar(select(Member).where(or_(*conditions)).limit(1))


def member_price_eligible(
    db: Session, *, email: str | None, ref: str | None
) -> tuple[bool, Member | None]:
    member = find_member(db, email=email, ref=ref)
    if member is None:
        return False, None
    return member_status(db, member) in GOOD_STANDING, member


def _check_attendee_ticket(
    db: Session,
    event: Event,
    ticket: TicketType,
    data: AttendeeInput,
    *,
    staff: bool,
    at: datetime,
) -> Member | None:
    if ticket.event_id != event.id:
        raise BusinessRuleError("That ticket belongs to a different event.")
    if not staff:
        if ticket.audience == Audience.COMPLIMENTARY:
            raise BusinessRuleError("Complimentary tickets are issued by IIA Uganda staff.")
        if not ticket_on_sale(ticket, at):
            raise BusinessRuleError(f"{ticket.name} tickets are not on sale.")
    elif not ticket.is_active:
        raise BusinessRuleError(f"{ticket.name} is no longer available.")

    eligible, member = member_price_eligible(db, email=data.email, ref=data.membership_ref)
    if ticket.audience == Audience.MEMBER and not eligible:
        who = data.full_name
        if member is None:
            raise BusinessRuleError(
                f"{who}: we couldn't find an IIA Uganda member with that email or membership number. "
                "Check the details, or choose a non-member ticket."
            )
        raise BusinessRuleError(
            f"{who}: member prices are for members in good standing. Please renew your membership "
            "first, or choose a non-member ticket."
        )
    return member


Planned = list[tuple[AttendeeInput, TicketType, Member | None]]


def _plan_attendees(
    db: Session,
    event: Event,
    tickets: dict[uuid.UUID, TicketType],
    rows: list[AttendeeInput],
    *,
    staff: bool,
    at: datetime,
) -> Planned:
    seen_emails: set[str] = set()
    planned: Planned = []
    for data_row in rows:
        ticket = tickets.get(data_row.ticket_type_id)
        if ticket is None:
            raise BusinessRuleError("Unknown ticket type.")
        if data_row.email:
            key = data_row.email.strip().lower()
            if key in seen_emails:
                raise BusinessRuleError(f"{data_row.email} is listed twice.")
            seen_emails.add(key)
            already = db.scalar(
                select(Attendee.id).where(
                    Attendee.event_id == event.id,
                    Attendee.email == data_row.email.strip(),
                    Attendee.status != RegistrationStatus.CANCELLED,
                )
            )
            if already:
                raise ConflictError(f"{data_row.email} is already registered for this event.")
        member = _check_attendee_ticket(db, event, ticket, data_row, staff=staff, at=at)
        planned.append((data_row, ticket, member))
    return planned


def _check_capacity(
    db: Session, event: Event, tickets: dict[uuid.UUID, TicketType], planned: Planned
) -> None:
    """Event-wide and per-ticket-type limits (the event row is locked by the caller)."""
    if event.capacity is not None:
        taken = places_taken(db, event.id)
        if taken + len(planned) > event.capacity:
            left = max(0, event.capacity - taken)
            raise BusinessRuleError(
                f"Only {left} place{'s' if left != 1 else ''} left for this event."
                if left
                else "This event is full."
            )
    taken_by_type = taken_by_ticket_type(db, event.id)
    wanted: dict[uuid.UUID, int] = {}
    for _, ticket, _ in planned:
        wanted[ticket.id] = wanted.get(ticket.id, 0) + 1
    for tid, n in wanted.items():
        ticket = tickets[tid]
        if ticket.capacity is not None and taken_by_type.get(tid, 0) + n > ticket.capacity:
            left = max(0, ticket.capacity - taken_by_type.get(tid, 0))
            raise BusinessRuleError(
                f"{ticket.name}: only {left} left." if left else f"{ticket.name} is sold out."
            )


def create_booking(
    db: Session,
    *,
    event_id: uuid.UUID,
    data: BookingInput,
    sender: EmailSender,
    meta: RequestMeta,
    actor: User | None = None,
    source: RegistrationSource = RegistrationSource.ONLINE,
) -> BookingResult:
    if not data.attendees:
        raise BusinessRuleError("Add at least one attendee.")
    if len(data.attendees) > 50:
        raise BusinessRuleError(
            "Register at most 50 people at a time; contact IIA Uganda for larger groups."
        )
    staff = actor is not None
    event = get_event(db, event_id, lock=True)  # serialises bookings for this event
    now = utcnow()
    if not staff:
        is_open, reason = registration_open(event, now)
        if not is_open:
            raise BusinessRuleError(reason or "Registration is closed.")
    elif event.status == "cancelled":
        raise BusinessRuleError("This event has been cancelled.")

    tickets = {
        t.id: t for t in db.scalars(select(TicketType).where(TicketType.event_id == event.id))
    }
    planned = _plan_attendees(db, event, tickets, data.attendees, staff=staff, at=now)
    _check_capacity(db, event, tickets, planned)

    org = get_org(db)
    total = sum((ticket.price for _, ticket, _ in planned), ZERO)
    registration = Registration(
        event_id=event.id,
        reference=next_number(db, key="registration", prefix="REG"),
        status=RegistrationStatus.CONFIRMED if total == 0 else RegistrationStatus.PENDING_PAYMENT,
        source=source,
        booker_name=data.booker_name.strip(),
        booker_email=data.booker_email.strip(),
        booker_phone=data.booker_phone,
        bill_to_name=data.bill_to_name,
        bill_to_email=data.bill_to_email,
        bill_to_tin=data.bill_to_tin,
        bill_to_address=data.bill_to_address,
        purchase_order=data.purchase_order,
        total=total,
        currency=org.currency,
        notes=data.notes,
        created_by_id=actor.id if actor else None,
        confirmed_at=now if total == 0 else None,
    )
    db.add(registration)
    db.flush()
    attendees = []
    for data_row, ticket, member in planned:
        attendee = Attendee(
            registration_id=registration.id,
            event_id=event.id,
            ticket_type_id=ticket.id,
            ticket_code=new_ticket_code(),
            full_name=data_row.full_name.strip(),
            certificate_name=data_row.certificate_name or data_row.full_name.strip(),
            email=data_row.email.strip() if data_row.email else None,
            phone=data_row.phone,
            organisation=data_row.organisation,
            job_title=data_row.job_title,
            member_id=member.id if member else None,
            membership_ref=data_row.membership_ref,
            attendance_mode=data_row.attendance_mode,
            dietary_needs=data_row.dietary_needs,
            accessibility_needs=data_row.accessibility_needs,
            unit_price=ticket.price,
            status=registration.status,
        )
        db.add(attendee)
        attendees.append(attendee)
    db.flush()

    invoice = None
    if total > 0:
        invoice = _create_invoice(db, event, registration, planned, actor=actor, meta=meta)
        invoice_service.issue(db, actor=actor, invoice_id=invoice.id, sender=sender, meta=meta)
    audit.record(
        db,
        action="events.registered",
        summary=(
            f"{registration.reference}: {len(attendees)} for {event.title} "
            f"({format_amount(total, registration.currency) if total else 'free'})"
        ),
        actor=actor,
        actor_label=None if actor else f"online:{registration.booker_email}",
        meta=meta,
        entity_type="event",
        entity_id=event.id,
        changes={"registration": registration.reference, "source": source},
    )
    if registration.status == RegistrationStatus.CONFIRMED:
        tickets_module.send_tickets(db, registration, sender=sender, at=now)
    else:
        sender.send(_confirmation_email(event, registration, attendees, invoice, tickets))
    return BookingResult(registration=registration, attendees=attendees, invoice=invoice)


def _create_invoice(
    db: Session,
    event: Event,
    registration: Registration,
    planned: Planned,
    *,
    actor: User | None,
    meta: RequestMeta,
) -> Invoice:
    # One line per ticket type, with the attendee count as quantity.
    grouped: dict[uuid.UUID, tuple[TicketType, list[str]]] = {}
    for data_row, ticket, _ in planned:
        grouped.setdefault(ticket.id, (ticket, []))[1].append(data_row.full_name.strip())
    lines = [
        invoice_service.LineInput(
            catalog_item_id=None,
            description=f"{event.title}: {ticket.name}"
            + (f" ({', '.join(names)})" if len(names) <= 5 else f" ({len(names)} attendees)"),
            quantity=Decimal(len(names)),
            unit_price=ticket.price,
        )
        for ticket, names in grouped.values()
        if ticket.price > 0
    ]
    when = local_time(event.starts_at)
    data = invoice_service.InvoiceInput(
        customer_name=registration.bill_to_name or registration.booker_name,
        customer_email=registration.bill_to_email or registration.booker_email,
        customer_phone=registration.booker_phone,
        customer_address=registration.bill_to_address,
        customer_tin=registration.bill_to_tin,
        customer_reference=registration.purchase_order or registration.reference,
        notes=f"Registration {registration.reference} for {event.title}, {when:%d %b %Y}.",
        lines=lines,
    )
    invoice = invoice_service.create_draft(
        db,
        actor=actor,
        data=data,
        meta=meta,
        source="event_registration",
        source_ref=registration.reference,
    )
    registration.invoice_id = invoice.id
    return invoice


def _confirmation_email(
    event: Event,
    registration: Registration,
    attendees: list[Attendee],
    invoice: Invoice | None,
    tickets: dict[uuid.UUID, TicketType],
) -> EmailMessage:
    when = local_time(event.starts_at)
    where = event.venue_name or (
        "Online" if event.mode == EventMode.ONLINE else "Venue to be confirmed"
    )
    people = "\n".join(
        f"  - {a.full_name}: {tickets[a.ticket_type_id].name} (ticket {a.ticket_code})"
        for a in attendees
    )
    if invoice is not None:
        status = (
            f"Your place is reserved. Invoice {invoice.number} for "
            f"{format_amount(invoice.total, invoice.currency)} has been emailed to "
            f"{invoice.customer_email}. Your registration is confirmed once payment is received."
        )
    else:
        status = "Your registration is confirmed."
    return EmailMessage(
        category="event.registration",
        to=registration.booker_email,
        subject=f"Registration {registration.reference}: {event.title}",
        text=(
            f"Dear {registration.booker_name},\n\n"
            f"Thank you for registering for {event.title}.\n\n"
            f"When: {when:%A %d %B %Y, %H:%M}\nWhere: {where}\n\n"
            f"Attendees:\n{people}\n\n{status}\n\n"
            "Your tickets with QR codes are emailed as soon as payment is received.\n\nIIA Uganda"
        ),
    )


# --- Keeping bookings in step with their invoice ----------------------------------


def _set_status(db: Session, registration: Registration, status: RegistrationStatus) -> None:
    registration.status = status
    for attendee in db.scalars(select(Attendee).where(Attendee.registration_id == registration.id)):
        attendee.status = status


@hooks.on_invoice_status_change
def _sync_registration_with_invoice(
    db: Session, invoice: Invoice, sender: EmailSender | None
) -> None:
    registration = db.scalar(select(Registration).where(Registration.invoice_id == invoice.id))
    if registration is None or (
        registration.status == RegistrationStatus.CANCELLED and invoice.status != InvoiceStatus.VOID
    ):
        return
    if invoice.status == InvoiceStatus.PAID:
        _set_status(db, registration, RegistrationStatus.CONFIRMED)
        registration.confirmed_at = registration.confirmed_at or utcnow()
        if sender is not None and registration.tickets_sent_at is None:
            db.flush()
            tickets_module.send_tickets(db, registration, sender=sender)
    elif invoice.status == InvoiceStatus.VOID:
        if registration.status != RegistrationStatus.CANCELLED:
            _set_status(db, registration, RegistrationStatus.CANCELLED)
            registration.cancelled_at = utcnow()
            registration.cancel_reason = f"Invoice {invoice.number} voided"
    elif registration.status == RegistrationStatus.CONFIRMED:
        # Payment reversed: back to awaiting payment (place still held).
        _set_status(db, registration, RegistrationStatus.PENDING_PAYMENT)


def cancel_registration(
    db: Session, *, actor: User, registration_id: uuid.UUID, reason: str, meta: RequestMeta
) -> Registration:
    """Staff cancellation (IIA has no self-service cancellation or refunds)."""
    registration = get_registration(db, registration_id, lock=True)
    if registration.status == RegistrationStatus.CANCELLED:
        raise ConflictError("This registration is already cancelled.")
    if registration.invoice_id:
        invoice = db.get(Invoice, registration.invoice_id)
        if invoice and invoice.status != InvoiceStatus.VOID:
            raise BusinessRuleError(
                f"This registration has invoice {invoice.number}. Request a void of the invoice "
                "(Billing); the registration is cancelled automatically when the void is approved."
            )
    _set_status(db, registration, RegistrationStatus.CANCELLED)
    registration.cancelled_at = utcnow()
    registration.cancelled_by_id = actor.id
    registration.cancel_reason = reason
    audit.record(
        db,
        action="events.registration_cancelled",
        summary=f"Cancelled registration {registration.reference}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=registration.event_id,
        changes={"reason": reason},
    )
    return registration


# --- Queries ---------------------------------------------------------------------


def get_registration(
    db: Session, registration_id: uuid.UUID, *, lock: bool = False
) -> Registration:
    stmt = select(Registration).where(Registration.id == registration_id)
    if lock:
        stmt = stmt.with_for_update()
    registration = db.scalar(stmt)
    if registration is None:
        raise NotFoundError("Registration not found.")
    return registration


def find_by_reference(db: Session, reference: str, email: str) -> Registration:
    """Public lookup: needs the booker's email too, so references can't be guessed."""
    registration = db.scalar(
        select(Registration).where(
            Registration.reference == reference.strip().upper(),
            Registration.booker_email == email.strip(),
        )
    )
    if registration is None:
        raise NotFoundError("No registration matches that reference and email.")
    return registration


def attendees_for(
    db: Session, registration_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[Attendee]]:
    result: dict[uuid.UUID, list[Attendee]] = {rid: [] for rid in registration_ids}
    if registration_ids:
        for a in db.scalars(
            select(Attendee)
            .where(Attendee.registration_id.in_(registration_ids))
            .order_by(Attendee.created_at)
        ):
            result[a.registration_id].append(a)
    return result


@dataclass(frozen=True)
class RegistrationFilters:
    status: RegistrationStatus | None = None
    q: str | None = None


def query_registrations(event_id: uuid.UUID, filters: RegistrationFilters) -> Select[Registration]:
    stmt = (
        select(Registration)
        .where(Registration.event_id == event_id)
        .order_by(Registration.created_at.desc())
    )
    if filters.status:
        stmt = stmt.where(Registration.status == filters.status)
    if filters.q:
        like = f"%{filters.q.strip()}%"
        attendee_match = select(Attendee.registration_id).where(
            or_(
                Attendee.full_name.ilike(like),
                Attendee.email.ilike(like),
                Attendee.ticket_code.ilike(like),
            )
        )
        stmt = stmt.where(
            or_(
                Registration.reference.ilike(like),
                Registration.booker_name.ilike(like),
                Registration.booker_email.ilike(like),
                Registration.bill_to_name.ilike(like),
                Registration.id.in_(attendee_match),
            )
        )
    return stmt


def query_attendees(event_id: uuid.UUID, *, include_cancelled: bool = False) -> Select[Attendee]:
    stmt = select(Attendee).where(Attendee.event_id == event_id).order_by(Attendee.full_name)
    if not include_cancelled:
        stmt = stmt.where(Attendee.status != RegistrationStatus.CANCELLED)
    return stmt
