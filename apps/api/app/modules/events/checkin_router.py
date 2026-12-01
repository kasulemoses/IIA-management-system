"""Tickets, check-in, attendance and badges.

Staff: /checkin/events, /events/{id}/checkin/*, /events/{id}/attendance*,
/events/{id}/badges.pdf, /registrations/{id}/tickets.pdf and ticket emails.
Public: /public/tickets/{code} (the page a ticket's QR code opens).
"""

import csv
import io
import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select

from app.core.clock import local_time, utcnow
from app.core.email import EmailSender, get_email_sender
from app.core.errors import NotFoundError
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.audit import service as audit
from app.modules.events import checkin_service, event_service, registration_service, tickets
from app.modules.events.checkin_service import ScanInput, ScanOutcome
from app.modules.events.models import (
    Attendee,
    CheckIn,
    Event,
    EventMode,
    EventSession,
    EventStatus,
    Registration,
    RegistrationStatus,
    TicketType,
)
from app.modules.events.schemas import (
    AttendanceRowOut,
    CheckInEventOut,
    CheckInRecord,
    CheckInStatsOut,
    CountRowOut,
    DayCount,
    DeskCount,
    Manifest,
    ManifestAttendeeOut,
    ManifestSession,
    ManifestTicketType,
    PublicTicketView,
    RecentScanOut,
    ScanResultOut,
    SendTicketsOut,
    SyncIn,
    SyncOut,
    UndoCheckIn,
)
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.settings.service import get_org

router = APIRouter(tags=["check-in"])
public_router = APIRouter(prefix="/public", tags=["public"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Reader = Annotated[Principal, Depends(require(Permission.EVENTS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.EVENTS_MANAGE))]
Scanner = Annotated[Principal, Depends(require(Permission.CHECKIN_SCAN))]


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def _record(c: CheckIn) -> CheckInRecord:
    assert c.attendee_id is not None  # noqa: S101 - accepted check-ins always have one
    return CheckInRecord(
        id=c.id,
        attendee_id=c.attendee_id,
        day=c.day,
        session_id=c.session_id,
        scanned_at=c.scanned_at,
        desk=c.desk,
        active=c.undone_at is None,
    )


def _result(o: ScanOutcome) -> ScanResultOut:
    c = o.checkin
    return ScanResultOut(
        id=c.id,
        result=c.result,
        reason=c.reason,
        message=o.message,
        override=c.override,
        attendee_id=c.attendee_id,
        attendee_name=o.attendee.full_name if o.attendee else None,
        organisation=o.attendee.organisation if o.attendee else None,
        ticket_type=o.ticket_type,
        day=c.day,
        session_id=c.session_id,
        scanned_at=c.scanned_at,
        desk=c.desk,
    )


# --- Check-in --------------------------------------------------------------------


@router.get("/checkin/events", response_model=list[CheckInEventOut])
def checkin_events(db: DbSession, _: Scanner) -> list[CheckInEventOut]:
    """Events a desk can check people in to: on now, recently ended or coming up."""
    now = utcnow()
    events = db.scalars(
        select(Event)
        .where(
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.mode != EventMode.ONLINE,
            Event.ends_at >= now - timedelta(days=2),
            Event.starts_at <= now + timedelta(days=60),
        )
        .order_by(Event.starts_at)
    )
    today = local_time(now).date()
    return [
        CheckInEventOut(
            id=e.id,
            title=e.title,
            starts_at=e.starts_at,
            ends_at=e.ends_at,
            venue_name=e.venue_name,
            status=EventStatus(e.status),
            is_today=today in checkin_service.event_days(e),
        )
        for e in events
    ]


@router.get("/events/{event_id}/checkin/manifest", response_model=Manifest)
def manifest(event_id: uuid.UUID, db: DbSession, principal: Scanner) -> Manifest:
    """Everything a desk needs to check people in without a connection."""
    event = event_service.get_event(db, event_id)
    now = utcnow()
    sessions = event_service.list_children(db, EventSession, event.id)
    types = event_service.list_children(db, TicketType, event.id)
    return Manifest(
        event_id=event.id,
        title=event.title,
        starts_at=event.starts_at,
        ends_at=event.ends_at,
        venue_name=event.venue_name,
        days=checkin_service.event_days(event),
        sessions=[
            ManifestSession(
                id=s.id, title=s.title, starts_at=s.starts_at, ends_at=s.ends_at, room=s.room
            )
            for s in sessions
        ],
        ticket_types=[ManifestTicketType(id=t.id, name=t.name) for t in types],
        attendees=[
            ManifestAttendeeOut(
                id=m.attendee.id,
                code=m.attendee.ticket_code,
                name=m.attendee.full_name,
                organisation=m.attendee.organisation,
                email=m.attendee.email,
                ticket_type_id=m.attendee.ticket_type_id,
                status=RegistrationStatus(m.attendee.status),
                reference=m.reference,
                online_only=m.attendee.attendance_mode == EventMode.ONLINE,
            )
            for m in checkin_service.manifest_attendees(db, event.id)
        ],
        checkins=[_record(c) for c in checkin_service.active_checkins(db, event.id)],
        can_override=principal.has(Permission.EVENTS_MANAGE),
        generated_at=now,
        cursor=checkin_service.next_cursor(now),
    )


@router.post("/events/{event_id}/checkin/sync", response_model=SyncOut)
def sync(
    event_id: uuid.UUID, body: SyncIn, db: DbSession, principal: Scanner, meta: Meta
) -> SyncOut:
    """Upload a desk's queued scans; get back the verdicts and other desks' check-ins."""
    now = utcnow()
    outcomes = checkin_service.record_scans(
        db,
        actor=principal.user,
        event_id=event_id,
        scans=[
            ScanInput(
                id=s.id,
                scanned_at=s.scanned_at,
                desk=s.desk,
                method=s.method,
                code=s.code,
                attendee_id=s.attendee_id,
                session_id=s.session_id,
                override=s.override,
            )
            for s in body.scans
        ],
        can_override=principal.has(Permission.EVENTS_MANAGE),
        meta=meta,
    )
    changed = checkin_service.checkins_changed_since(db, event_id, body.since) if body.since else []
    return SyncOut(
        results=[_result(o) for o in outcomes],
        checkins=[_record(c) for c in changed],
        cursor=checkin_service.next_cursor(now),
    )


@router.get("/events/{event_id}/checkin/stats", response_model=CheckInStatsOut)
def checkin_stats(
    event_id: uuid.UUID,
    db: DbSession,
    _: Scanner,
    day: date | None = None,
    session_id: uuid.UUID | None = None,
) -> CheckInStatsOut:
    s = checkin_service.stats(db, event_id, day=day, session_id=session_id)
    return CheckInStatsOut(
        day=s.day,
        session_id=s.session_id,
        days=s.days,
        expected=s.expected,
        checked_in=s.checked_in,
        pending_payment=s.pending_payment,
        rejected=s.rejected,
        duplicates=s.duplicates,
        by_ticket_type=[CountRowOut(**vars(r)) for r in s.by_ticket_type],
        by_desk=[DeskCount(desk=d, checked_in=n) for d, n in s.by_desk],
        by_day=[DayCount(day=d, checked_in=n) for d, n in s.by_day],
        by_session=[CountRowOut(**vars(r)) for r in s.by_session],
        recent=[
            RecentScanOut(
                id=r.checkin.id,
                result=r.checkin.result,
                reason=r.checkin.reason,
                override=r.checkin.override,
                attendee_name=r.attendee_name,
                ticket_type=r.ticket_type,
                code=r.checkin.code,
                desk=r.checkin.desk,
                method=r.checkin.method,
                day=r.checkin.day,
                session_id=r.checkin.session_id,
                scanned_at=r.checkin.scanned_at,
                scanned_by=r.scanned_by,
                undone=r.checkin.undone_at is not None,
            )
            for r in s.recent
        ],
    )


@router.post("/events/{event_id}/checkins/{checkin_id}/undo", response_model=CheckInRecord)
def undo_checkin(
    event_id: uuid.UUID,
    checkin_id: uuid.UUID,
    body: UndoCheckIn,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> CheckInRecord:
    checkin = checkin_service.undo_checkin(
        db,
        actor=principal.user,
        event_id=event_id,
        checkin_id=checkin_id,
        reason=body.reason,
        meta=meta,
    )
    return _record(checkin)


# --- Attendance ------------------------------------------------------------------


@router.get("/events/{event_id}/attendance", response_model=list[AttendanceRowOut])
def attendance(event_id: uuid.UUID, db: DbSession, _: Reader) -> list[AttendanceRowOut]:
    return [
        AttendanceRowOut(
            attendee_id=r.attendee.id,
            name=r.attendee.full_name,
            organisation=r.attendee.organisation,
            email=r.attendee.email,
            ticket_type=r.ticket_type,
            ticket_code=r.attendee.ticket_code,
            reference=r.reference,
            status=RegistrationStatus(r.attendee.status),
            days=r.days,
            sessions=r.sessions,
            first_check_in=r.first_check_in,
        )
        for r in checkin_service.attendance(db, event_id)
    ]


@router.get("/events/{event_id}/attendance.csv", response_class=StreamingResponse)
def attendance_csv(event_id: uuid.UUID, db: DbSession, _: Reader) -> StreamingResponse:
    event = event_service.get_event(db, event_id)
    buffer = io.StringIO()
    csv.writer(buffer).writerows(
        checkin_service.attendance_csv_rows(checkin_service.attendance(db, event.id), event)
    )
    return StreamingResponse(
        iter(["﻿" + buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{event.slug}-attendance.csv"'},
    )


# --- Tickets and badges ------------------------------------------------------------


@router.get("/events/{event_id}/badges.pdf", response_class=Response)
def badges(
    event_id: uuid.UUID,
    db: DbSession,
    _: Scanner,
    attendee_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    ticket_type_id: uuid.UUID | None = None,
    include_unpaid: bool = False,
) -> Response:
    """Badges for confirmed in-person attendees (or the ones asked for, e.g. a walk-in)."""
    event = event_service.get_event(db, event_id)
    stmt = (
        select(Attendee)
        .where(Attendee.event_id == event.id, Attendee.status != RegistrationStatus.CANCELLED)
        .order_by(Attendee.full_name)
    )
    if attendee_id:
        stmt = stmt.where(Attendee.id.in_(attendee_id))
    else:
        stmt = stmt.where(Attendee.attendance_mode != EventMode.ONLINE)
        if not include_unpaid:
            stmt = stmt.where(Attendee.status == RegistrationStatus.CONFIRMED)
    if ticket_type_id:
        stmt = stmt.where(Attendee.ticket_type_id == ticket_type_id)
    rows = tickets.ticket_rows(db, list(db.scalars(stmt)))
    return _pdf(tickets.badges_pdf(event, rows), f"{event.slug}-badges.pdf")


@router.get("/registrations/{registration_id}/tickets.pdf", response_class=Response)
def registration_tickets(registration_id: uuid.UUID, db: DbSession, _: Reader) -> Response:
    registration = registration_service.get_registration(db, registration_id)
    event = event_service.get_event(db, registration.event_id)
    attendees = registration_service.attendees_for(db, [registration.id])[registration.id]
    rows = tickets.ticket_rows(db, attendees)
    return _pdf(
        tickets.tickets_pdf(event, rows, get_org(db).short_name),
        f"tickets-{registration.reference}.pdf",
    )


@router.post("/registrations/{registration_id}/send-tickets", response_model=SendTicketsOut)
def send_registration_tickets(
    registration_id: uuid.UUID, db: DbSession, _: Manager, sender: Sender
) -> SendTicketsOut:
    registration = registration_service.get_registration(db, registration_id, lock=True)
    emails = tickets.send_tickets(db, registration, sender=sender)
    return SendTicketsOut(registrations=1, emails=emails)


@router.post("/events/{event_id}/send-tickets", response_model=SendTicketsOut)
def send_event_tickets(
    event_id: uuid.UUID, db: DbSession, principal: Manager, sender: Sender, meta: Meta
) -> SendTicketsOut:
    """Email tickets to every confirmed booking that hasn't had them yet."""
    event = event_service.get_event(db, event_id)
    pending = tickets.confirmed_without_tickets(db, event.id)
    emails = sum(tickets.send_tickets(db, r, sender=sender) for r in pending)
    if pending:
        audit.record(
            db,
            action="events.tickets_sent",
            summary=f"{event.title}: sent tickets for {len(pending)} bookings",
            actor=principal.user,
            meta=meta,
            entity_type="event",
            entity_id=event.id,
            changes={"bookings": len(pending), "emails": emails},
        )
    return SendTicketsOut(registrations=len(pending), emails=emails)


# --- Public ticket page ------------------------------------------------------------


def _ticket(db: DbSession, code: str) -> tuple[Attendee, Registration, Event]:
    normalised = tickets.normalise_code(code)
    attendee = (
        db.scalar(select(Attendee).where(Attendee.ticket_code == normalised))
        if normalised
        else None
    )
    if attendee is None:
        raise NotFoundError("Ticket not found. Check the link in your email.")
    registration = db.get_one(Registration, attendee.registration_id)
    event = db.get_one(Event, attendee.event_id)
    return attendee, registration, event


def _confirmed_ticket(db: DbSession, code: str) -> tuple[Attendee, Registration, Event]:
    attendee, registration, event = _ticket(db, code)
    if attendee.status != RegistrationStatus.CONFIRMED:
        raise NotFoundError("This ticket is not valid yet.")
    return attendee, registration, event


@public_router.get("/tickets/{code}", response_model=PublicTicketView)
def public_ticket(code: str, db: DbSession) -> PublicTicketView:
    attendee, registration, event = _ticket(db, code)
    confirmed = attendee.status == RegistrationStatus.CONFIRMED
    return PublicTicketView(
        code=attendee.ticket_code,
        display_code=tickets.display_code(attendee.ticket_code),
        attendee_name=attendee.full_name,
        organisation=attendee.organisation,
        ticket_type=db.get_one(TicketType, attendee.ticket_type_id).name,
        status=RegistrationStatus(attendee.status),
        reference=registration.reference,
        event_title=event.title,
        event_slug=event.slug,
        starts_at=event.starts_at,
        ends_at=event.ends_at,
        mode=EventMode(event.mode),
        venue_name=event.venue_name,
        venue_address=event.venue_address,
        map_url=event.map_url,
        online_url=event.online_url if confirmed else None,
    )


@public_router.get("/tickets/{code}/qr.svg", response_class=Response)
def public_ticket_qr(code: str, db: DbSession) -> Response:
    attendee, _, _ = _confirmed_ticket(db, code)
    return Response(
        tickets.qr_svg(attendee.ticket_code),
        media_type="image/svg+xml",
        headers={"Cache-Control": "private, max-age=300"},
    )


@public_router.get("/tickets/{code}/ticket.pdf", response_class=Response)
def public_ticket_pdf(code: str, db: DbSession) -> Response:
    attendee, registration, event = _confirmed_ticket(db, code)
    rows = [
        tickets.TicketRow(
            attendee, db.get_one(TicketType, attendee.ticket_type_id), registration.reference
        )
    ]
    return _pdf(
        tickets.tickets_pdf(event, rows, get_org(db).short_name),
        f"ticket-{attendee.ticket_code}.pdf",
    )
