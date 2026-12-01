"""Check-in at the venue.

Scanners work offline: a desk downloads the event's manifest (attendees,
ticket codes and check-ins so far), decides each scan on the device, and syncs
its queue of scans when it has a connection. The server is the judge: each
scan is re-decided here and the device shows the server's answer once synced.

- Every scan has an id made by the device, so a scan sent twice is stored once.
- An attendee is checked in once per day (or once per session for session
  attendance). The attendee row is locked while a scan is decided, and a
  unique index backs that up, so two desks can't both admit the same ticket.
- Duplicates and rejections are stored too: they show up in the live feed and
  help spot shared or forged tickets.
- Unpaid tickets are turned away; an events manager can admit one anyway
  (an "override"), which is recorded in the activity log.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.events.event_service import get_event
from app.modules.events.models import (
    Attendee,
    CheckIn,
    CheckInMethod,
    CheckInResult,
    Event,
    EventMode,
    EventSession,
    Registration,
    RegistrationStatus,
    RejectReason,
    TicketType,
)
from app.modules.events.tickets import display_code, normalise_code
from app.modules.identity.models import User

CLOCK_SKEW = timedelta(minutes=5)  # device clocks ahead of ours by more than this are ignored
SYNC_OVERLAP = timedelta(seconds=30)  # cursor overlap so slow commits aren't missed


def event_days(event: Event) -> list[date]:
    first, last = local_time(event.starts_at).date(), local_time(event.ends_at).date()
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def default_day(event: Event, at: datetime | None = None) -> date:
    """Today if the event is on, otherwise its first day."""
    days = event_days(event)
    today = local_time(at or utcnow()).date()
    return today if today in days else days[0]


# --- Deciding a scan -------------------------------------------------------------


@dataclass(frozen=True)
class ScanInput:
    id: uuid.UUID
    scanned_at: datetime
    desk: str
    method: CheckInMethod
    code: str | None = None
    attendee_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    override: bool = False


@dataclass(frozen=True)
class ScanOutcome:
    checkin: CheckIn
    attendee: Attendee | None
    ticket_type: str | None
    first: CheckIn | None  # the earlier check-in, for duplicates

    @property
    def message(self) -> str:
        return outcome_message(self)


_REJECT_MESSAGES: dict[str, str] = {
    RejectReason.UNKNOWN_TICKET: "Ticket not recognised. Check the code or search by name.",
    RejectReason.OTHER_EVENT: "This ticket is for a different event.",
    RejectReason.CANCELLED: "This registration was cancelled. Send to the help desk.",
    RejectReason.PAYMENT_PENDING: "Payment not received yet. Send to the help desk.",
    RejectReason.NOT_EVENT_DAY: "The event is not on today.",
    RejectReason.UNKNOWN_SESSION: "That session is not part of this event.",
}


def outcome_message(outcome: ScanOutcome) -> str:
    checkin = outcome.checkin
    if checkin.result == CheckInResult.ACCEPTED:
        name = outcome.attendee.full_name if outcome.attendee else "Attendee"
        return f"Welcome, {name}." + (" (admitted by override)" if checkin.override else "")
    if checkin.result == CheckInResult.DUPLICATE and outcome.first is not None:
        at = local_time(outcome.first.scanned_at)
        return f"Already checked in at {at:%H:%M} ({outcome.first.desk})."
    return _REJECT_MESSAGES.get(checkin.reason or "", "Not admitted.")


def _find_attendee(db: Session, scan: ScanInput) -> tuple[Attendee | None, str | None]:
    if scan.attendee_id is not None:
        stmt = select(Attendee).where(Attendee.id == scan.attendee_id)
        return db.scalar(stmt.with_for_update()), None
    code = normalise_code(scan.code or "")
    if code is None:
        return None, (scan.code or "")[:64]
    stmt = select(Attendee).where(Attendee.ticket_code == code)
    return db.scalar(stmt.with_for_update()), code


def _active_checkin(
    db: Session, attendee_id: uuid.UUID, day: date, session_id: uuid.UUID | None
) -> CheckIn | None:
    return db.scalar(
        select(CheckIn).where(
            CheckIn.attendee_id == attendee_id,
            CheckIn.day == day,
            CheckIn.session_id.is_(None)
            if session_id is None
            else CheckIn.session_id == session_id,
            CheckIn.result == CheckInResult.ACCEPTED,
            CheckIn.undone_at.is_(None),
        )
    )


def _decide(  # noqa: PLR0911 - one guard per rule reads best
    db: Session,
    event: Event,
    attendee: Attendee | None,
    scan: ScanInput,
    day: date,
    *,
    can_override: bool,
) -> tuple[CheckInResult, RejectReason | None, CheckIn | None, bool]:
    """Returns (result, reason, earlier check-in, admitted by override)."""
    if attendee is None:
        return CheckInResult.REJECTED, RejectReason.UNKNOWN_TICKET, None, False
    if attendee.event_id != event.id:
        return CheckInResult.REJECTED, RejectReason.OTHER_EVENT, None, False
    if scan.session_id is not None:
        session = db.get(EventSession, scan.session_id)
        if session is None or session.event_id != event.id:
            return CheckInResult.REJECTED, RejectReason.UNKNOWN_SESSION, None, False
    if day not in event_days(event):
        return CheckInResult.REJECTED, RejectReason.NOT_EVENT_DAY, None, False
    if attendee.status == RegistrationStatus.CANCELLED:
        return CheckInResult.REJECTED, RejectReason.CANCELLED, None, False
    override = False
    if attendee.status == RegistrationStatus.PENDING_PAYMENT:
        if not (scan.override and can_override):
            return CheckInResult.REJECTED, RejectReason.PAYMENT_PENDING, None, False
        override = True
    first = _active_checkin(db, attendee.id, day, scan.session_id)
    if first is not None:
        return CheckInResult.DUPLICATE, None, first, False
    return CheckInResult.ACCEPTED, None, None, override


def _outcome(db: Session, checkin: CheckIn) -> ScanOutcome:
    attendee = db.get(Attendee, checkin.attendee_id) if checkin.attendee_id else None
    ticket = db.get(TicketType, attendee.ticket_type_id) if attendee else None
    first = None
    if checkin.result == CheckInResult.DUPLICATE and attendee is not None:
        first = _active_checkin(db, attendee.id, checkin.day, checkin.session_id)
    return ScanOutcome(checkin, attendee, ticket.name if ticket else None, first)


def record_scan(
    db: Session,
    *,
    actor: User,
    event: Event,
    scan: ScanInput,
    can_override: bool,
    meta: RequestMeta,
) -> ScanOutcome:
    existing = db.get(CheckIn, scan.id)
    if existing is not None:  # the device sent this scan before
        if existing.event_id != event.id:
            raise ConflictError("This scan id was already used for another event.")
        return _outcome(db, existing)

    now = utcnow()
    scanned_at = min(scan.scanned_at, now + CLOCK_SKEW)
    day = local_time(scanned_at).date()
    attendee, code = _find_attendee(db, scan)
    result, reason, first, override = _decide(
        db, event, attendee, scan, day, can_override=can_override
    )
    checkin = CheckIn(
        id=scan.id,
        event_id=event.id,
        attendee_id=attendee.id if attendee else None,
        session_id=scan.session_id if reason != RejectReason.UNKNOWN_SESSION else None,
        code=code or (attendee.ticket_code if attendee else None),
        day=day,
        scanned_at=scanned_at,
        received_at=now,
        desk=scan.desk.strip()[:60] or "Desk",
        method=scan.method,
        result=result,
        reason=reason,
        override=override,
        scanned_by_id=actor.id,
    )
    db.add(checkin)
    db.flush()
    if override and attendee is not None:
        audit.record(
            db,
            action="events.checkin_override",
            summary=f"Admitted {attendee.full_name} to {event.title} without payment",
            actor=actor,
            meta=meta,
            entity_type="event",
            entity_id=event.id,
            changes={"ticket": attendee.ticket_code, "desk": checkin.desk},
        )
    ticket = db.get(TicketType, attendee.ticket_type_id) if attendee else None
    return ScanOutcome(checkin, attendee, ticket.name if ticket else None, first)


def record_scans(
    db: Session,
    *,
    actor: User,
    event_id: uuid.UUID,
    scans: list[ScanInput],
    can_override: bool,
    meta: RequestMeta,
) -> list[ScanOutcome]:
    event = get_event(db, event_id)
    if event.mode == EventMode.ONLINE:
        raise BusinessRuleError("This is an online event; there is no check-in.")
    ordered = sorted(scans, key=lambda s: s.scanned_at)  # earliest scan wins a duplicate
    outcomes = {
        s.id: record_scan(
            db, actor=actor, event=event, scan=s, can_override=can_override, meta=meta
        )
        for s in ordered
    }
    return [outcomes[s.id] for s in scans]


def undo_checkin(
    db: Session,
    *,
    actor: User,
    event_id: uuid.UUID,
    checkin_id: uuid.UUID,
    reason: str,
    meta: RequestMeta,
) -> CheckIn:
    checkin = db.scalar(select(CheckIn).where(CheckIn.id == checkin_id).with_for_update())
    if checkin is None or checkin.event_id != event_id:
        raise NotFoundError("Check-in not found.")
    if checkin.result != CheckInResult.ACCEPTED or checkin.undone_at is not None:
        raise ConflictError("Only an active check-in can be undone.")
    checkin.undone_at = utcnow()
    checkin.undone_by_id = actor.id
    checkin.undo_reason = reason
    attendee = db.get(Attendee, checkin.attendee_id) if checkin.attendee_id else None
    audit.record(
        db,
        action="events.checkin_undone",
        summary=f"Undid check-in of {attendee.full_name if attendee else 'attendee'} ({checkin.day})",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event_id,
        changes={"reason": reason, "desk": checkin.desk},
    )
    return checkin


# --- Manifest and sync -----------------------------------------------------------


def _active_accepted(event_id: uuid.UUID) -> Select[CheckIn]:
    return select(CheckIn).where(
        CheckIn.event_id == event_id,
        CheckIn.result == CheckInResult.ACCEPTED,
        CheckIn.undone_at.is_(None),
    )


@dataclass(frozen=True)
class ManifestAttendee:
    attendee: Attendee
    reference: str


def manifest_attendees(db: Session, event_id: uuid.UUID) -> list[ManifestAttendee]:
    rows = db.execute(
        select(Attendee, Registration.reference)
        .join(Registration, Registration.id == Attendee.registration_id)
        .where(Attendee.event_id == event_id)
        .order_by(Attendee.full_name)
    ).all()
    return [ManifestAttendee(a, ref) for a, ref in rows]


def active_checkins(db: Session, event_id: uuid.UUID) -> list[CheckIn]:
    return list(db.scalars(_active_accepted(event_id).order_by(CheckIn.scanned_at)))


def checkins_changed_since(db: Session, event_id: uuid.UUID, since: datetime) -> list[CheckIn]:
    """Accepted check-ins received, or undone, since the cursor (other desks' work)."""
    return list(
        db.scalars(
            select(CheckIn)
            .where(
                CheckIn.event_id == event_id,
                CheckIn.result == CheckInResult.ACCEPTED,
                or_(CheckIn.received_at > since, CheckIn.undone_at > since),
            )
            .order_by(CheckIn.received_at)
        )
    )


def next_cursor(at: datetime | None = None) -> datetime:
    return (at or utcnow()) - SYNC_OVERLAP


# --- Live numbers ------------------------------------------------------------------


@dataclass(frozen=True)
class CountRow:
    key: str
    label: str
    expected: int
    checked_in: int


@dataclass(frozen=True)
class RecentScan:
    checkin: CheckIn
    attendee_name: str | None
    ticket_type: str | None
    scanned_by: str | None


@dataclass(frozen=True)
class CheckInStats:
    day: date
    session_id: uuid.UUID | None
    days: list[date]
    expected: int
    checked_in: int
    pending_payment: int
    rejected: int
    duplicates: int
    by_ticket_type: list[CountRow]
    by_desk: list[tuple[str, int]]
    by_day: list[tuple[date, int]]
    by_session: list[CountRow]
    recent: list[RecentScan]


def _scope[T](stmt: Select[T], day: date, session_id: uuid.UUID | None) -> Select[T]:
    stmt = stmt.where(CheckIn.day == day)
    if session_id is None:
        return stmt.where(CheckIn.session_id.is_(None))
    return stmt.where(CheckIn.session_id == session_id)


def stats(
    db: Session,
    event_id: uuid.UUID,
    *,
    day: date | None = None,
    session_id: uuid.UUID | None = None,
) -> CheckInStats:
    event = get_event(db, event_id)
    day = day or default_day(event)
    expected_rows = db.execute(
        select(Attendee.ticket_type_id, Attendee.status, func.count())
        .where(
            Attendee.event_id == event_id,
            Attendee.status != RegistrationStatus.CANCELLED,
            Attendee.attendance_mode != EventMode.ONLINE,
        )
        .group_by(Attendee.ticket_type_id, Attendee.status)
    ).all()
    expected_by_type: Counter[uuid.UUID] = Counter()
    pending = 0
    for type_id, status, count in expected_rows:
        if status == RegistrationStatus.CONFIRMED:
            expected_by_type[type_id] += count
        else:
            pending += count

    scoped = list(db.scalars(_scope(_active_accepted(event_id), day, session_id)))
    admitted = {
        a_id: (type_id, status)
        for a_id, type_id, status in db.execute(
            select(Attendee.id, Attendee.ticket_type_id, Attendee.status).where(
                Attendee.id.in_({c.attendee_id for c in scoped if c.attendee_id})
            )
        )
    }
    in_by_type = Counter(type_id for type_id, _ in admitted.values())
    # Unpaid people admitted by override are expected too, so "still to arrive" stays right.
    for type_id, status in admitted.values():
        if status != RegistrationStatus.CONFIRMED:
            expected_by_type[type_id] += 1
    types = list(
        db.scalars(
            select(TicketType).where(TicketType.event_id == event_id).order_by(TicketType.position)
        )
    )
    by_type = [
        CountRow(str(t.id), t.name, expected_by_type[t.id], in_by_type[t.id])
        for t in types
        if expected_by_type[t.id] or in_by_type[t.id]
    ]

    others = Counter(
        db.execute(
            _scope(
                select(CheckIn.result).where(
                    CheckIn.event_id == event_id, CheckIn.result != CheckInResult.ACCEPTED
                ),
                day,
                session_id,
            )
        ).scalars()
    )
    by_day_counts = dict(
        db.execute(
            select(CheckIn.day, func.count())
            .where(
                CheckIn.event_id == event_id,
                CheckIn.session_id.is_(None),
                CheckIn.result == CheckInResult.ACCEPTED,
                CheckIn.undone_at.is_(None),
            )
            .group_by(CheckIn.day)
        ).all()
    )
    session_counts = dict(
        db.execute(
            select(CheckIn.session_id, func.count())
            .where(
                CheckIn.event_id == event_id,
                CheckIn.session_id.is_not(None),
                CheckIn.result == CheckInResult.ACCEPTED,
                CheckIn.undone_at.is_(None),
            )
            .group_by(CheckIn.session_id)
        ).all()
    )
    sessions = list(
        db.scalars(
            select(EventSession)
            .where(EventSession.event_id == event_id)
            .order_by(EventSession.starts_at)
        )
    )
    expected_total = sum(expected_by_type.values())
    return CheckInStats(
        day=day,
        session_id=session_id,
        days=event_days(event),
        expected=expected_total,
        checked_in=len(scoped),
        pending_payment=pending,
        rejected=others[CheckInResult.REJECTED],
        duplicates=others[CheckInResult.DUPLICATE],
        by_ticket_type=by_type,
        by_desk=Counter(c.desk for c in scoped).most_common(),
        by_day=[(d, by_day_counts.get(d, 0)) for d in event_days(event)],
        by_session=[
            CountRow(str(s.id), s.title, expected_total, session_counts.get(s.id, 0))
            for s in sessions
        ],
        recent=recent_scans(db, event_id),
    )


def recent_scans(db: Session, event_id: uuid.UUID, limit: int = 25) -> list[RecentScan]:
    rows = db.execute(
        select(CheckIn, Attendee.full_name, TicketType.name, User.full_name)
        .outerjoin(Attendee, Attendee.id == CheckIn.attendee_id)
        .outerjoin(TicketType, TicketType.id == Attendee.ticket_type_id)
        .outerjoin(User, User.id == CheckIn.scanned_by_id)
        .where(CheckIn.event_id == event_id)
        .order_by(CheckIn.received_at.desc(), CheckIn.scanned_at.desc())
        .limit(limit)
    ).all()
    return [RecentScan(c, name, ticket, by) for c, name, ticket, by in rows]


# --- Attendance --------------------------------------------------------------------


@dataclass(frozen=True)
class AttendanceRow:
    attendee: Attendee
    ticket_type: str
    reference: str
    days: list[date]
    sessions: list[str]
    first_check_in: datetime | None


def attendance(db: Session, event_id: uuid.UUID) -> list[AttendanceRow]:
    get_event(db, event_id)
    session_titles = dict(
        db.execute(
            select(EventSession.id, EventSession.title).where(EventSession.event_id == event_id)
        ).all()
    )
    days: defaultdict[uuid.UUID, set[date]] = defaultdict(set)
    sessions: defaultdict[uuid.UUID, list[str]] = defaultdict(list)
    first: dict[uuid.UUID, datetime] = {}
    for c in active_checkins(db, event_id):
        if c.attendee_id is None:
            continue
        first.setdefault(c.attendee_id, c.scanned_at)
        days[c.attendee_id].add(c.day)
        if c.session_id is not None:
            sessions[c.attendee_id].append(session_titles.get(c.session_id, "Session"))
    rows = db.execute(
        select(Attendee, TicketType.name, Registration.reference)
        .join(TicketType, TicketType.id == Attendee.ticket_type_id)
        .join(Registration, Registration.id == Attendee.registration_id)
        .where(and_(Attendee.event_id == event_id, Attendee.status != RegistrationStatus.CANCELLED))
        .order_by(Attendee.full_name)
    ).all()
    return [
        AttendanceRow(
            attendee=a,
            ticket_type=ticket,
            reference=ref,
            days=sorted(days[a.id]),
            sessions=sessions[a.id],
            first_check_in=first.get(a.id),
        )
        for a, ticket, ref in rows
    ]


def attendance_csv_rows(rows: list[AttendanceRow], event: Event) -> list[list[str]]:
    all_days = event_days(event)
    header = [
        "Name",
        "Name on certificate",
        "Email",
        "Organisation",
        "Ticket",
        "Ticket code",
        "Booking",
        "Status",
        *[f"{d:%a %d %b}" for d in all_days],
        "Days attended",
        "Sessions attended",
    ]
    out = [header]
    for r in rows:
        a = r.attendee
        out.append(
            [
                a.full_name,
                a.certificate_name or a.full_name,
                a.email or "",
                a.organisation or "",
                r.ticket_type,
                display_code(a.ticket_code),
                r.reference,
                a.status,
                *["yes" if d in r.days else "" for d in all_days],
                str(len(r.days)),
                "; ".join(r.sessions),
            ]
        )
    return out
