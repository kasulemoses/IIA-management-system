"""Creating and managing events, their programme and ticket types."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.db import Base
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.events.models import (
    Attendee,
    Audience,
    CheckIn,
    Event,
    EventSession,
    EventStatus,
    RegistrationStatus,
    Speaker,
    Sponsor,
    TicketType,
    Visibility,
)
from app.modules.identity.models import User
from app.modules.settings.service import get_org

EVENT_FIELDS = (
    "title",
    "theme",
    "summary",
    "description",
    "banner_url",
    "starts_at",
    "ends_at",
    "registration_opens_at",
    "registration_closes_at",
    "mode",
    "venue_name",
    "venue_address",
    "map_url",
    "online_url",
    "cpd_hours",
    "capacity",
    "visibility",
    "contact_name",
    "contact_email",
    "contact_phone",
    "accommodation_info",
    "accessibility_info",
    "terms",
)

M = TypeVar("M", bound=Base)


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:80] or "event"


def _unique_slug(db: Session, title: str, starts_at: datetime) -> str:
    base = slugify(f"{title} {local_time(starts_at).year}")
    if str(local_time(starts_at).year) in title:
        base = slugify(title)
    slug, n = base, 2
    while db.scalar(select(Event.id).where(Event.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    return slug


def _check_dates(event: Event) -> None:
    if event.ends_at <= event.starts_at:
        raise BusinessRuleError("The event must end after it starts.")
    if event.registration_closes_at and event.registration_closes_at > event.ends_at:
        raise BusinessRuleError("Registration must close before the event ends.")
    if (
        event.registration_opens_at
        and event.registration_closes_at
        and event.registration_closes_at <= event.registration_opens_at
    ):
        raise BusinessRuleError("Registration must close after it opens.")


def get_event(db: Session, event_id: uuid.UUID, *, lock: bool = False) -> Event:
    stmt = select(Event).where(Event.id == event_id)
    if lock:
        stmt = stmt.with_for_update()
    event = db.scalar(stmt)
    if event is None:
        raise NotFoundError("Event not found.")
    return event


def get_event_by_slug(db: Session, slug: str) -> Event:
    event = db.scalar(select(Event).where(Event.slug == slug))
    if event is None:
        raise NotFoundError("Event not found.")
    return event


def create_event(db: Session, *, actor: User, data: dict[str, Any], meta: RequestMeta) -> Event:
    values = {k: v for k, v in data.items() if k in EVENT_FIELDS}
    event = Event(**values, status=EventStatus.DRAFT, created_by_id=actor.id)
    _check_dates(event)
    event.slug = _unique_slug(db, event.title, event.starts_at)
    db.add(event)
    db.flush()
    audit.record(
        db,
        action="events.created",
        summary=f"Created event {event.title}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
    return event


def update_event(
    db: Session, *, actor: User, event_id: uuid.UUID, changes: dict[str, Any], meta: RequestMeta
) -> Event:
    event = get_event(db, event_id, lock=True)
    if event.status == EventStatus.CANCELLED:
        raise BusinessRuleError("A cancelled event can't be edited.")
    changes = {k: v for k, v in changes.items() if k in EVENT_FIELDS}
    if "capacity" in changes and changes["capacity"] is not None:
        taken = places_taken(db, event.id)
        if changes["capacity"] < taken:
            raise BusinessRuleError(f"{taken} places are already taken; capacity can't be lower.")
    before = {k: getattr(event, k) for k in changes}
    for key, value in changes.items():
        setattr(event, key, value)
    _check_dates(event)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="events.updated",
            summary=f"Updated event {event.title}: " + ", ".join(sorted(diff)),
            actor=actor,
            meta=meta,
            entity_type="event",
            entity_id=event.id,
        )
    return event


def publish(db: Session, *, actor: User, event_id: uuid.UUID, meta: RequestMeta) -> Event:
    event = get_event(db, event_id, lock=True)
    if event.status not in (EventStatus.DRAFT, EventStatus.CLOSED):
        raise ConflictError(f"The event is {event.status}.")
    sellable = db.scalar(
        select(func.count())
        .select_from(TicketType)
        .where(
            TicketType.event_id == event.id,
            TicketType.is_active.is_(True),
            TicketType.audience != Audience.COMPLIMENTARY,
        )
    )
    if not sellable:
        raise BusinessRuleError("Add at least one ticket type before publishing.")
    if event.ends_at <= utcnow():
        raise BusinessRuleError("This event has already ended.")
    event.status = EventStatus.PUBLISHED
    event.published_at = event.published_at or utcnow()
    audit.record(
        db,
        action="events.published",
        summary=f"Published event {event.title}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
    return event


def close_registration(
    db: Session, *, actor: User, event_id: uuid.UUID, meta: RequestMeta
) -> Event:
    event = get_event(db, event_id, lock=True)
    if event.status != EventStatus.PUBLISHED:
        raise ConflictError("Only a published event can be closed.")
    event.status = EventStatus.CLOSED
    audit.record(
        db,
        action="events.closed",
        summary=f"Closed registration for {event.title}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
    return event


def cancel_event(
    db: Session, *, actor: User, event_id: uuid.UUID, reason: str, meta: RequestMeta
) -> Event:
    event = get_event(db, event_id, lock=True)
    if event.status == EventStatus.CANCELLED:
        raise ConflictError("The event is already cancelled.")
    event.status = EventStatus.CANCELLED
    event.cancelled_reason = reason
    audit.record(
        db,
        action="events.cancelled",
        summary=f"Cancelled event {event.title}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
        changes={"reason": reason},
    )
    return event


@dataclass(frozen=True)
class EventFilters:
    status: EventStatus | None = None
    upcoming: bool | None = None
    q: str | None = None


def query_events(filters: EventFilters) -> Select[Event]:
    stmt = select(Event)
    if filters.status:
        stmt = stmt.where(Event.status == filters.status)
    if filters.upcoming is True:
        stmt = stmt.where(Event.ends_at >= utcnow()).order_by(Event.starts_at)
    elif filters.upcoming is False:
        stmt = stmt.where(Event.ends_at < utcnow()).order_by(Event.starts_at.desc())
    else:
        stmt = stmt.order_by(Event.starts_at.desc())
    if filters.q:
        stmt = stmt.where(Event.title.ilike(f"%{filters.q.strip()}%"))
    return stmt


def query_public_events() -> Select[Event]:
    return (
        select(Event)
        .where(
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.visibility == Visibility.PUBLIC,
            Event.ends_at >= utcnow(),
        )
        .order_by(Event.starts_at)
    )


# --- Availability ------------------------------------------------------------------


def places_taken(db: Session, event_id: uuid.UUID, ticket_type_id: uuid.UUID | None = None) -> int:
    stmt = (
        select(func.count())
        .select_from(Attendee)
        .where(Attendee.event_id == event_id, Attendee.status != RegistrationStatus.CANCELLED)
    )
    if ticket_type_id:
        stmt = stmt.where(Attendee.ticket_type_id == ticket_type_id)
    return db.scalar(stmt) or 0


def taken_by_ticket_type(db: Session, event_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(Attendee.ticket_type_id, func.count())
        .where(Attendee.event_id == event_id, Attendee.status != RegistrationStatus.CANCELLED)
        .group_by(Attendee.ticket_type_id)
    )
    # .all(): a Result has .keys(), so dict(result) would treat it as a mapping.
    return dict(rows.all())


def registration_open(event: Event, at: datetime | None = None) -> tuple[bool, str | None]:  # noqa: PLR0911 - guard clauses
    """(open?, reason if not) for public registration."""
    now = at or utcnow()
    if event.status == EventStatus.CANCELLED:
        return False, "This event has been cancelled."
    if event.status == EventStatus.CLOSED:
        return False, "Registration for this event is closed."
    if event.status != EventStatus.PUBLISHED:
        return False, "This event is not open for registration."
    if event.registration_opens_at and now < event.registration_opens_at:
        return (
            False,
            f"Registration opens on {local_time(event.registration_opens_at):%d %b %Y %H:%M}.",
        )
    if event.registration_closes_at and now >= event.registration_closes_at:
        return False, "The registration deadline has passed."
    if now >= event.ends_at:
        return False, "This event has ended."
    return True, None


def ticket_on_sale(ticket: TicketType, at: datetime | None = None) -> bool:
    now = at or utcnow()
    if not ticket.is_active or ticket.audience == Audience.COMPLIMENTARY:
        return False
    if ticket.sales_start_at and now < ticket.sales_start_at:
        return False
    return not (ticket.sales_end_at and now >= ticket.sales_end_at)


# --- Programme and tickets (simple child records) --------------------------------------

CHILD_MODELS: dict[str, type[Base]] = {
    "sessions": EventSession,
    "speakers": Speaker,
    "sponsors": Sponsor,
    "ticket-types": TicketType,
}


def list_children[M: Base](db: Session, model: type[M], event_id: uuid.UUID) -> list[M]:
    order = {
        EventSession: (EventSession.starts_at,),
        Speaker: (Speaker.position, Speaker.name),
        Sponsor: (Sponsor.position, Sponsor.name),
        TicketType: (TicketType.position, TicketType.price),
    }[model]
    return list(db.scalars(select(model).where(model.event_id == event_id).order_by(*order)))  # type: ignore[attr-defined]


def _check_child(db: Session, event: Event, item: Base) -> None:
    if isinstance(item, EventSession) and item.ends_at <= item.starts_at:
        raise BusinessRuleError("A session must end after it starts.")
    if isinstance(item, TicketType):
        if item.audience == Audience.COMPLIMENTARY and item.price != 0:
            raise BusinessRuleError("Complimentary tickets are free.")
        if item.sales_start_at and item.sales_end_at and item.sales_end_at <= item.sales_start_at:
            raise BusinessRuleError("Ticket sales must end after they start.")
        item.currency = get_org(db).currency


def add_child[M: Base](
    db: Session,
    *,
    actor: User,
    event_id: uuid.UUID,
    model: type[M],
    data: dict[str, Any],
    meta: RequestMeta,
) -> M:
    event = get_event(db, event_id)
    if event.status == EventStatus.CANCELLED:
        raise BusinessRuleError("A cancelled event can't be edited.")
    item = model(**data, event_id=event.id)
    _check_child(db, event, item)
    db.add(item)
    db.flush()
    audit.record(
        db,
        action=f"events.{model.__tablename__}_added",
        summary=f"{event.title}: added {model.__name__.lower()} {getattr(item, 'name', None) or getattr(item, 'title', '')}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
    return item


def _get_child[M: Base](db: Session, model: type[M], event_id: uuid.UUID, item_id: uuid.UUID) -> M:
    item = db.get(model, item_id)
    if item is None or item.event_id != event_id:  # type: ignore[attr-defined]
        raise NotFoundError(f"{model.__name__} not found.")
    return item


def update_child[M: Base](
    db: Session,
    *,
    actor: User,
    event_id: uuid.UUID,
    model: type[M],
    item_id: uuid.UUID,
    changes: dict[str, Any],
    meta: RequestMeta,
) -> M:
    event = get_event(db, event_id)
    item = _get_child(db, model, event_id, item_id)
    if (
        isinstance(item, TicketType)
        and ("price" in changes or "audience" in changes)
        and places_taken(db, event_id, item.id)
    ):
        raise BusinessRuleError(
            "People have already registered with this ticket. Add a new ticket type instead "
            "of changing its price or audience (you can deactivate this one)."
        )
    new_capacity = changes.get("capacity")
    if (
        isinstance(item, TicketType)
        and new_capacity is not None
        and new_capacity < places_taken(db, event_id, item.id)
    ):
        raise BusinessRuleError("More places are already taken than that capacity.")
    for key, value in changes.items():
        setattr(item, key, value)
    _check_child(db, event, item)
    audit.record(
        db,
        action=f"events.{model.__tablename__}_updated",
        summary=f"{event.title}: updated {model.__name__.lower()}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
        changes={"fields": sorted(changes)},
    )
    return item


def delete_child[M: Base](
    db: Session,
    *,
    actor: User,
    event_id: uuid.UUID,
    model: type[M],
    item_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    event = get_event(db, event_id)
    item = _get_child(db, model, event_id, item_id)
    if isinstance(item, TicketType) and db.scalar(
        select(func.count()).select_from(Attendee).where(Attendee.ticket_type_id == item.id)
    ):
        raise BusinessRuleError("This ticket type has registrations. Deactivate it instead.")
    if isinstance(item, EventSession) and db.scalar(
        select(func.count()).select_from(CheckIn).where(CheckIn.session_id == item.id)
    ):
        raise BusinessRuleError(
            "Attendance has been taken for this session, so it can't be removed."
        )
    db.delete(item)
    audit.record(
        db,
        action=f"events.{model.__tablename__}_removed",
        summary=f"{event.title}: removed {model.__name__.lower()}",
        actor=actor,
        meta=meta,
        entity_type="event",
        entity_id=event.id,
    )
