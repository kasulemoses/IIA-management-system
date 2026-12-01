"""/events (staff) and /public/events (website) endpoints."""

import csv
import io
import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.core.email import EmailSender, get_email_sender
from app.core.errors import NotFoundError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.billing.models import Invoice
from app.modules.events import event_service, registration_service
from app.modules.events.models import (
    Attendee,
    Event,
    EventSession,
    EventStatus,
    Registration,
    RegistrationSource,
    RegistrationStatus,
    Speaker,
    Sponsor,
    TicketType,
    Visibility,
)
from app.modules.events.schemas import (
    AttendeeOut,
    BookingConfirmation,
    BookingIn,
    CancelEvent,
    CancelRegistration,
    EventCreate,
    EventOut,
    EventStats,
    EventSummary,
    EventUpdate,
    MemberCheckIn,
    MemberCheckOut,
    PublicEvent,
    PublicEventSummary,
    PublicTicket,
    RegistrationOut,
    SessionIn,
    SessionOut,
    SessionUpdate,
    SpeakerIn,
    SpeakerOut,
    SpeakerUpdate,
    SponsorIn,
    SponsorOut,
    SponsorUpdate,
    StaffBookingIn,
    TicketTypeIn,
    TicketTypeOut,
    TicketTypeUpdate,
)
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org

router = APIRouter(tags=["events"])
public_router = APIRouter(prefix="/public", tags=["public"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Pages = Annotated[PageParams, Depends(get_page_params)]
Reader = Annotated[Principal, Depends(require(Permission.EVENTS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.EVENTS_MANAGE))]


# --- Presenters ------------------------------------------------------------------


def _stats(db: DbSession, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, EventStats]:
    stats = {
        eid: EventStats(
            places_taken=0,
            confirmed=0,
            pending_payment=0,
            registrations=0,
            expected_income=Decimal(0),
        )
        for eid in event_ids
    }
    if not event_ids:
        return stats
    for eid, st, people in db.execute(
        select(Attendee.event_id, Attendee.status, func.count())
        .where(Attendee.event_id.in_(event_ids))
        .group_by(Attendee.event_id, Attendee.status)
    ):
        if st == RegistrationStatus.CONFIRMED:
            stats[eid].confirmed += people
        elif st == RegistrationStatus.PENDING_PAYMENT:
            stats[eid].pending_payment += people
        if st != RegistrationStatus.CANCELLED:
            stats[eid].places_taken += people
    for eid, count, total in db.execute(
        select(Registration.event_id, func.count(), func.coalesce(func.sum(Registration.total), 0))
        .where(
            Registration.event_id.in_(event_ids),
            Registration.status != RegistrationStatus.CANCELLED,
        )
        .group_by(Registration.event_id)
    ):
        stats[eid].registrations = count
        stats[eid].expected_income = total
    return stats


def _tickets_out(db: DbSession, event: Event) -> list[TicketTypeOut]:
    sold = event_service.taken_by_ticket_type(db, event.id)
    out = []
    for t in event_service.list_children(db, TicketType, event.id):
        item = TicketTypeOut.model_validate(t)
        item.sold = sold.get(t.id, 0)
        item.on_sale = event_service.ticket_on_sale(t)
        out.append(item)
    return out


def _event_out(db: DbSession, event: Event) -> EventOut:
    is_open, reason = event_service.registration_open(event)
    return EventOut.model_validate(
        {
            **{k: getattr(event, k) for k in EventOut.model_fields if hasattr(event, k)},
            "stats": _stats(db, [event.id])[event.id],
            "registration_open": is_open,
            "registration_closed_reason": reason,
            "sessions": [
                SessionOut.model_validate(s)
                for s in event_service.list_children(db, EventSession, event.id)
            ],
            "speakers": [
                SpeakerOut.model_validate(s)
                for s in event_service.list_children(db, Speaker, event.id)
            ],
            "sponsors": [
                SponsorOut.model_validate(s)
                for s in event_service.list_children(db, Sponsor, event.id)
            ],
            "ticket_types": _tickets_out(db, event),
        }
    )


def _attendees_out(db: DbSession, attendees: Sequence[Attendee]) -> list[AttendeeOut]:
    names = (
        dict(
            db.execute(
                select(TicketType.id, TicketType.name).where(
                    TicketType.id.in_({a.ticket_type_id for a in attendees})
                )
            ).all()
        )
        if attendees
        else {}
    )
    return [
        AttendeeOut(
            id=a.id,
            full_name=a.full_name,
            certificate_name=a.certificate_name,
            email=a.email,
            phone=a.phone,
            organisation=a.organisation,
            job_title=a.job_title,
            ticket_type=names.get(a.ticket_type_id, ""),
            ticket_code=a.ticket_code,
            unit_price=a.unit_price,
            is_member=a.member_id is not None,
            attendance_mode=a.attendance_mode,
            dietary_needs=a.dietary_needs,
            accessibility_needs=a.accessibility_needs,
            status=RegistrationStatus(a.status),
        )
        for a in attendees
    ]


def _registrations_out(
    db: DbSession, registrations: Sequence[Registration]
) -> list[RegistrationOut]:
    attendees = registration_service.attendees_for(db, [r.id for r in registrations])
    invoice_ids = {r.invoice_id for r in registrations if r.invoice_id}
    invoices = (
        {i.id: i for i in db.scalars(select(Invoice).where(Invoice.id.in_(invoice_ids)))}
        if invoice_ids
        else {}
    )
    out = []
    for r in registrations:
        inv = invoices.get(r.invoice_id) if r.invoice_id else None
        out.append(
            RegistrationOut(
                id=r.id,
                reference=r.reference,
                status=RegistrationStatus(r.status),
                source=RegistrationSource(r.source),
                booker_name=r.booker_name,
                booker_email=r.booker_email,
                booker_phone=r.booker_phone,
                bill_to_name=r.bill_to_name,
                purchase_order=r.purchase_order,
                total=r.total,
                currency=r.currency,
                invoice_id=r.invoice_id,
                invoice_number=inv.number if inv else None,
                invoice_status=inv.status if inv else None,
                notes=r.notes,
                created_at=r.created_at,
                confirmed_at=r.confirmed_at,
                cancelled_at=r.cancelled_at,
                cancel_reason=r.cancel_reason,
                tickets_sent_at=r.tickets_sent_at,
                attendees=_attendees_out(db, attendees[r.id]),
            )
        )
    return out


def _booking_input(body: BookingIn) -> registration_service.BookingInput:
    return registration_service.BookingInput(
        booker_name=body.booker_name,
        booker_email=str(body.booker_email),
        booker_phone=body.booker_phone,
        bill_to_name=body.bill_to_name,
        bill_to_email=str(body.bill_to_email) if body.bill_to_email else None,
        bill_to_tin=body.bill_to_tin,
        bill_to_address=body.bill_to_address,
        purchase_order=body.purchase_order,
        notes=getattr(body, "notes", None),
        attendees=[
            registration_service.AttendeeInput(
                ticket_type_id=a.ticket_type_id,
                full_name=a.full_name,
                email=str(a.email) if a.email else None,
                phone=a.phone,
                certificate_name=a.certificate_name,
                organisation=a.organisation,
                job_title=a.job_title,
                membership_ref=a.membership_ref,
                attendance_mode=a.attendance_mode,
                dietary_needs=a.dietary_needs,
                accessibility_needs=a.accessibility_needs,
            )
            for a in body.attendees
        ],
    )


def _confirmation(
    db: DbSession, event: Event, result: registration_service.BookingResult
) -> BookingConfirmation:
    org = get_org(db)
    inv = result.invoice
    return BookingConfirmation(
        reference=result.registration.reference,
        status=RegistrationStatus(result.registration.status),
        event_title=event.title,
        event_slug=event.slug,
        total=result.registration.total,
        currency=result.registration.currency,
        invoice_number=inv.number if inv else None,
        invoice_balance=inv.balance if inv else None,
        payment_instructions=org.payment_instructions if inv else None,
        attendees=_attendees_out(db, result.attendees),
    )


# --- Staff: events ---------------------------------------------------------------


@router.get("/events", response_model=Page[EventSummary])
def list_events(
    db: DbSession,
    _: Reader,
    params: Pages,
    status: EventStatus | None = None,
    upcoming: bool | None = None,
    q: str | None = None,
) -> Page[EventSummary]:
    rows, total = paginate(
        db, event_service.query_events(event_service.EventFilters(status, upcoming, q)), params
    )
    stats = _stats(db, [e.id for e in rows])
    items = []
    for e in rows:
        item = EventSummary.model_validate(e)
        item.stats = stats[e.id]
        items.append(item)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(body: EventCreate, db: DbSession, principal: Manager, meta: Meta) -> EventOut:
    event = event_service.create_event(
        db, actor=principal.user, data=body.model_dump(exclude_none=True), meta=meta
    )
    return _event_out(db, event)


@router.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: uuid.UUID, db: DbSession, _: Reader) -> EventOut:
    return _event_out(db, event_service.get_event(db, event_id))


@router.patch("/events/{event_id}", response_model=EventOut)
def update_event(
    event_id: uuid.UUID, body: EventUpdate, db: DbSession, principal: Manager, meta: Meta
) -> EventOut:
    event = event_service.update_event(
        db,
        actor=principal.user,
        event_id=event_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return _event_out(db, event)


@router.post("/events/{event_id}/publish", response_model=EventOut)
def publish_event(event_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta) -> EventOut:
    return _event_out(
        db, event_service.publish(db, actor=principal.user, event_id=event_id, meta=meta)
    )


@router.post("/events/{event_id}/close", response_model=EventOut)
def close_event(event_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta) -> EventOut:
    return _event_out(
        db, event_service.close_registration(db, actor=principal.user, event_id=event_id, meta=meta)
    )


@router.post("/events/{event_id}/cancel", response_model=EventOut)
def cancel_event(
    event_id: uuid.UUID, body: CancelEvent, db: DbSession, principal: Manager, meta: Meta
) -> EventOut:
    event = event_service.cancel_event(
        db, actor=principal.user, event_id=event_id, reason=body.reason, meta=meta
    )
    return _event_out(db, event)


# --- Staff: programme & tickets ------------------------------------------------


@router.post(
    "/events/{event_id}/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED
)
def add_session(
    event_id: uuid.UUID, body: SessionIn, db: DbSession, principal: Manager, meta: Meta
) -> SessionOut:
    item = event_service.add_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=EventSession,
        data=body.model_dump(),
        meta=meta,
    )
    return SessionOut.model_validate(item)


@router.patch("/events/{event_id}/sessions/{item_id}", response_model=SessionOut)
def update_session(
    event_id: uuid.UUID,
    item_id: uuid.UUID,
    body: SessionUpdate,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> SessionOut:
    item = event_service.update_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=EventSession,
        item_id=item_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return SessionOut.model_validate(item)


@router.delete("/events/{event_id}/sessions/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    event_id: uuid.UUID, item_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta
) -> None:
    event_service.delete_child(
        db, actor=principal.user, event_id=event_id, model=EventSession, item_id=item_id, meta=meta
    )


@router.post(
    "/events/{event_id}/speakers", response_model=SpeakerOut, status_code=status.HTTP_201_CREATED
)
def add_speaker(
    event_id: uuid.UUID, body: SpeakerIn, db: DbSession, principal: Manager, meta: Meta
) -> SpeakerOut:
    item = event_service.add_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=Speaker,
        data=body.model_dump(),
        meta=meta,
    )
    return SpeakerOut.model_validate(item)


@router.patch("/events/{event_id}/speakers/{item_id}", response_model=SpeakerOut)
def update_speaker(
    event_id: uuid.UUID,
    item_id: uuid.UUID,
    body: SpeakerUpdate,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> SpeakerOut:
    item = event_service.update_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=Speaker,
        item_id=item_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return SpeakerOut.model_validate(item)


@router.delete("/events/{event_id}/speakers/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_speaker(
    event_id: uuid.UUID, item_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta
) -> None:
    event_service.delete_child(
        db, actor=principal.user, event_id=event_id, model=Speaker, item_id=item_id, meta=meta
    )


@router.post(
    "/events/{event_id}/sponsors", response_model=SponsorOut, status_code=status.HTTP_201_CREATED
)
def add_sponsor(
    event_id: uuid.UUID, body: SponsorIn, db: DbSession, principal: Manager, meta: Meta
) -> SponsorOut:
    item = event_service.add_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=Sponsor,
        data=body.model_dump(),
        meta=meta,
    )
    return SponsorOut.model_validate(item)


@router.patch("/events/{event_id}/sponsors/{item_id}", response_model=SponsorOut)
def update_sponsor(
    event_id: uuid.UUID,
    item_id: uuid.UUID,
    body: SponsorUpdate,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> SponsorOut:
    item = event_service.update_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=Sponsor,
        item_id=item_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return SponsorOut.model_validate(item)


@router.delete("/events/{event_id}/sponsors/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sponsor(
    event_id: uuid.UUID, item_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta
) -> None:
    event_service.delete_child(
        db, actor=principal.user, event_id=event_id, model=Sponsor, item_id=item_id, meta=meta
    )


@router.post(
    "/events/{event_id}/ticket-types",
    response_model=TicketTypeOut,
    status_code=status.HTTP_201_CREATED,
)
def add_ticket_type(
    event_id: uuid.UUID, body: TicketTypeIn, db: DbSession, principal: Manager, meta: Meta
) -> TicketTypeOut:
    item = event_service.add_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=TicketType,
        data=body.model_dump(),
        meta=meta,
    )
    return TicketTypeOut.model_validate(item)


@router.patch("/events/{event_id}/ticket-types/{item_id}", response_model=TicketTypeOut)
def update_ticket_type(
    event_id: uuid.UUID,
    item_id: uuid.UUID,
    body: TicketTypeUpdate,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> TicketTypeOut:
    item = event_service.update_child(
        db,
        actor=principal.user,
        event_id=event_id,
        model=TicketType,
        item_id=item_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return TicketTypeOut.model_validate(item)


@router.delete("/events/{event_id}/ticket-types/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ticket_type(
    event_id: uuid.UUID, item_id: uuid.UUID, db: DbSession, principal: Manager, meta: Meta
) -> None:
    event_service.delete_child(
        db, actor=principal.user, event_id=event_id, model=TicketType, item_id=item_id, meta=meta
    )


# --- Staff: registrations --------------------------------------------------------


@router.get("/events/{event_id}/registrations", response_model=Page[RegistrationOut])
def list_registrations(
    event_id: uuid.UUID,
    db: DbSession,
    _: Reader,
    params: Pages,
    status: RegistrationStatus | None = None,
    q: str | None = None,
) -> Page[RegistrationOut]:
    event_service.get_event(db, event_id)
    stmt = registration_service.query_registrations(
        event_id, registration_service.RegistrationFilters(status, q)
    )
    rows, total = paginate(db, stmt, params)
    return Page(
        items=_registrations_out(db, rows),
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post(
    "/events/{event_id}/registrations",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
def staff_register(
    event_id: uuid.UUID,
    body: StaffBookingIn,
    db: DbSession,
    principal: Manager,
    sender: Sender,
    meta: Meta,
) -> RegistrationOut:
    result = registration_service.create_booking(
        db,
        event_id=event_id,
        data=_booking_input(body),
        sender=sender,
        meta=meta,
        actor=principal.user,
        source=body.source,
    )
    return _registrations_out(db, [result.registration])[0]


@router.get("/events/{event_id}/attendees.csv", response_class=StreamingResponse)
def export_attendees(event_id: uuid.UUID, db: DbSession, _: Reader) -> StreamingResponse:
    event = event_service.get_event(db, event_id)
    attendees = list(db.scalars(registration_service.query_attendees(event.id)))
    regs = {
        r.id: r for r in db.scalars(select(Registration).where(Registration.event_id == event.id))
    }
    tickets = {t.id: t.name for t in event_service.list_children(db, TicketType, event.id)}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Name",
            "Name on certificate",
            "Email",
            "Phone",
            "Organisation",
            "Job title",
            "Ticket",
            "Member",
            "Attendance",
            "Dietary needs",
            "Accessibility needs",
            "Status",
            "Ticket code",
            "Registration",
            "Booked by",
            "Price",
        ]
    )
    for a in attendees:
        r = regs[a.registration_id]
        writer.writerow(
            [
                a.full_name,
                a.certificate_name or "",
                a.email or "",
                a.phone or "",
                a.organisation or "",
                a.job_title or "",
                tickets.get(a.ticket_type_id, ""),
                "Yes" if a.member_id else "No",
                a.attendance_mode,
                a.dietary_needs or "",
                a.accessibility_needs or "",
                "Paid" if a.status == RegistrationStatus.CONFIRMED else "Awaiting payment",
                a.ticket_code,
                r.reference,
                r.booker_name,
                f"{a.unit_price:.0f}",
            ]
        )
    filename = f"{event.slug}-attendees.csv"
    return StreamingResponse(
        iter(["﻿" + buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/registrations/{registration_id}", response_model=RegistrationOut)
def get_registration(registration_id: uuid.UUID, db: DbSession, _: Reader) -> RegistrationOut:
    return _registrations_out(db, [registration_service.get_registration(db, registration_id)])[0]


@router.post("/registrations/{registration_id}/cancel", response_model=RegistrationOut)
def cancel_registration(
    registration_id: uuid.UUID,
    body: CancelRegistration,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> RegistrationOut:
    registration = registration_service.cancel_registration(
        db, actor=principal.user, registration_id=registration_id, reason=body.reason, meta=meta
    )
    return _registrations_out(db, [registration])[0]


# --- Public (website) ------------------------------------------------------------


def _public_summary_fields(db: DbSession, event: Event) -> dict[str, Any]:
    is_open, reason = event_service.registration_open(event)
    prices = [
        t.price
        for t in event_service.list_children(db, TicketType, event.id)
        if event_service.ticket_on_sale(t)
    ]
    places_left = None
    if event.capacity is not None:
        places_left = max(0, event.capacity - event_service.places_taken(db, event.id))
        if places_left == 0 and is_open:
            is_open, reason = False, "This event is full."
    return {
        "slug": event.slug,
        "title": event.title,
        "theme": event.theme,
        "summary": event.summary,
        "banner_url": event.banner_url,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "mode": event.mode,
        "venue_name": event.venue_name,
        "cpd_hours": event.cpd_hours,
        "from_price": min(prices) if prices else None,
        "currency": get_org(db).currency,
        "registration_open": is_open,
        "registration_closed_reason": reason,
        "places_left": places_left,
    }


def _public_event(db: DbSession, slug: str) -> Event:
    event = event_service.get_event_by_slug(db, slug)
    if event.status == EventStatus.DRAFT:
        raise NotFoundError("Event not found.")
    return event


@public_router.get("/events", response_model=list[PublicEventSummary])
def public_events(db: DbSession) -> list[PublicEventSummary]:
    events = list(db.scalars(event_service.query_public_events().limit(100)))
    return [PublicEventSummary.model_validate(_public_summary_fields(db, e)) for e in events]


@public_router.get("/events/{slug}", response_model=PublicEvent)
def public_event(slug: str, db: DbSession) -> PublicEvent:
    event = _public_event(db, slug)
    sold = event_service.taken_by_ticket_type(db, event.id)
    tickets = []
    for t in event_service.list_children(db, TicketType, event.id):
        if not event_service.ticket_on_sale(t):
            continue
        remaining = None if t.capacity is None else max(0, t.capacity - sold.get(t.id, 0))
        tickets.append(
            PublicTicket(
                id=t.id,
                name=t.name,
                description=t.description,
                audience=t.audience,
                price=t.price,
                currency=t.currency,
                sales_end_at=t.sales_end_at,
                remaining=remaining,
                sold_out=remaining == 0,
            )
        )
    return PublicEvent.model_validate(
        {
            **_public_summary_fields(db, event),
            "description": event.description,
            "venue_address": event.venue_address,
            "map_url": event.map_url,
            "registration_closes_at": event.registration_closes_at,
            "contact_name": event.contact_name,
            "contact_email": event.contact_email,
            "contact_phone": event.contact_phone,
            "accommodation_info": event.accommodation_info,
            "accessibility_info": event.accessibility_info,
            "terms": event.terms,
            "sessions": [
                SessionOut.model_validate(s)
                for s in event_service.list_children(db, EventSession, event.id)
            ],
            "speakers": [
                SpeakerOut.model_validate(s)
                for s in event_service.list_children(db, Speaker, event.id)
            ],
            "sponsors": [
                SponsorOut.model_validate(s)
                for s in event_service.list_children(db, Sponsor, event.id)
            ],
            "tickets": tickets,
        }
    )


@public_router.post("/events/{slug}/member-check", response_model=MemberCheckOut)
def member_check(slug: str, body: MemberCheckIn, db: DbSession) -> MemberCheckOut:
    """Can this person buy a member ticket? Reveals only yes/no."""
    _public_event(db, slug)
    eligible, member = registration_service.member_price_eligible(
        db, email=str(body.email) if body.email else None, ref=body.membership_ref
    )
    if eligible:
        return MemberCheckOut(eligible=True, message="Member price applies.")
    if member is not None:
        return MemberCheckOut(
            eligible=False,
            message="This membership is not in good standing. Renew first, or choose a non-member ticket.",
        )
    return MemberCheckOut(eligible=False, message="No IIA Uganda member found with those details.")


@public_router.post(
    "/events/{slug}/registrations", response_model=BookingConfirmation, status_code=201
)
def public_register(
    slug: str, body: BookingIn, db: DbSession, sender: Sender, meta: Meta
) -> BookingConfirmation:
    event = _public_event(db, slug)
    if event.visibility not in (Visibility.PUBLIC, Visibility.UNLISTED):
        raise NotFoundError("Event not found.")
    result = registration_service.create_booking(
        db, event_id=event.id, data=_booking_input(body), sender=sender, meta=meta
    )
    return _confirmation(db, event, result)


@public_router.get("/registrations/{reference}", response_model=BookingConfirmation)
def public_registration_status(reference: str, email: str, db: DbSession) -> BookingConfirmation:
    registration = registration_service.find_by_reference(db, reference, email)
    event = event_service.get_event(db, registration.event_id)
    invoice = db.get(Invoice, registration.invoice_id) if registration.invoice_id else None
    attendees = registration_service.attendees_for(db, [registration.id])[registration.id]
    return _confirmation(
        db,
        event,
        registration_service.BookingResult(
            registration=registration, attendees=attendees, invoice=invoice
        ),
    )
