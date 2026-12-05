"""Daily jobs: renewal, event and payment reminders, birthdays, certificates and CPD.

The background worker runs `run_daily_jobs` once a day after the configured hour
(Kampala time). Every job remembers what it sent (`sent_reminders`, or the
renewals module's own table), so running it again the same day sends nothing new.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import extract, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import local_time, utcnow
from app.core.config import Settings, get_settings
from app.core.email import EmailMessage
from app.core.request_meta import RequestMeta
from app.modules.billing.models import Invoice
from app.modules.cpd import service as cpd
from app.modules.cpd.certificate import format_hours
from app.modules.events.models import (
    Attendee,
    Event,
    EventStatus,
    Registration,
    RegistrationStatus,
)
from app.modules.events.tickets import _when, _where, ticket_url
from app.modules.membership.member_service import standing_rules
from app.modules.membership.models import Member
from app.modules.membership.status import MemberStatus, status_filter
from app.modules.messaging import templates
from app.modules.messaging.models import JobRun, SentReminder
from app.modules.messaging.outbox import OutboxEmailSender, enqueue_email, enqueue_sms
from app.modules.renewals import service as renewals
from app.modules.settings.service import get_org, local_today

logger = logging.getLogger(__name__)

SYSTEM_META = RequestMeta(user_agent="system:daily-jobs")


def _claim(db: Session, kind: str, subject_id: uuid.UUID, key: str) -> bool:
    """Record that this reminder is being sent. False if it was sent before."""
    inserted = db.execute(
        insert(SentReminder)
        .values(id=uuid.uuid4(), kind=kind, subject_id=subject_id, key=key, sent_at=utcnow())
        .on_conflict_do_nothing(index_elements=["kind", "subject_id", "key"])
        .returning(SentReminder.id)
    ).first()
    return inserted is not None


def _first_name(full_name: str) -> str:
    parts = full_name.split()
    return parts[0] if parts else full_name


# --- Event reminders -----------------------------------------------------------


def _due_reminder_day(schedule: list[int], days_until: int) -> int | None:
    """The reminder point most recently passed: the smallest scheduled day that is
    not less than the days left. None if no reminder is due yet."""
    candidates = [d for d in schedule if d >= days_until >= 0]
    return min(candidates) if candidates else None


def send_event_reminders(db: Session, *, today: date | None = None) -> int:
    org = get_org(db)
    schedule = sorted({d for d in org.event_reminder_days if d >= 0})
    if not schedule:
        return 0
    today = today or local_today()
    events = db.scalars(
        select(Event).where(
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.starts_at > utcnow(),
            Event.starts_at < utcnow() + timedelta(days=max(schedule) + 2),
        )
    ).all()
    sent = 0
    for event in events:
        days_until = (local_time(event.starts_at).date() - today).days
        due = _due_reminder_day(schedule, days_until)
        if due is None:
            continue
        rows = db.execute(
            select(Attendee, Registration)
            .join(Registration, Registration.id == Attendee.registration_id)
            .where(
                Attendee.event_id == event.id,
                Registration.status == RegistrationStatus.CONFIRMED,
            )
        ).all()
        values = {
            "org_name": org.short_name,
            "event_title": event.title,
            "event_dates": _when(event),
            "venue": "online" if _where(event) == "Online" else f"at {_where(event)}",
        }
        for attendee, registration in rows:
            email = attendee.email or registration.booker_email
            phone = attendee.phone or registration.booker_phone
            if not _claim(db, "event.reminder", attendee.id, str(due)):
                continue
            rendered = templates.render(
                db,
                "event.reminder",
                values
                | {
                    "first_name": _first_name(attendee.full_name),
                    "ticket_link": ticket_url(attendee.ticket_code),
                },
            )
            if not rendered.enabled:
                continue
            if email:
                enqueue_email(
                    db,
                    EmailMessage(
                        to=email,
                        subject=rendered.subject,
                        text=rendered.body,
                        category="event.reminder",
                    ),
                )
                sent += 1
            if rendered.sms:
                enqueue_sms(db, phone, rendered.sms, category="event.reminder")
    return sent


# --- Payment reminders for unpaid registrations --------------------------------


def send_payment_reminders(db: Session, *, today: date | None = None) -> int:
    org = get_org(db)
    every = org.event_payment_reminder_every_days
    if every <= 0:
        return 0
    today = today or local_today()
    cutoff = utcnow() - timedelta(days=every)
    last_sent = (
        select(func.max(SentReminder.sent_at))
        .where(
            SentReminder.kind == "event.payment",
            SentReminder.subject_id == Registration.id,
        )
        .scalar_subquery()
    )
    rows = db.execute(
        select(Registration, Event)
        .join(Event, Event.id == Registration.event_id)
        .where(
            Registration.status == RegistrationStatus.PENDING_PAYMENT,
            Registration.created_at <= cutoff,
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.starts_at > utcnow(),
            or_(last_sent.is_(None), last_sent <= cutoff + timedelta(hours=2)),
        )
    ).all()
    sent = 0
    for registration, event in rows:
        if not _claim(db, "event.payment", registration.id, today.isoformat()):
            continue
        invoice = db.get(Invoice, registration.invoice_id) if registration.invoice_id else None
        amount = invoice.balance if invoice is not None else registration.total
        if amount <= 0:
            continue
        details = (
            f"Invoice {invoice.number}. Please quote the invoice number when you pay."
            if invoice is not None
            else f"Please quote reference {registration.reference} when you pay."
        )
        if org.payment_instructions:
            details += f"\n\nHow to pay:\n{org.payment_instructions}"
        rendered = templates.render(
            db,
            "event.payment_reminder",
            {
                "org_name": org.short_name,
                "first_name": _first_name(registration.booker_name),
                "event_title": event.title,
                "event_dates": _when(event),
                "reference": registration.reference,
                "amount_due": f"{registration.currency} {amount:,.0f}",
                "payment_details": details,
            },
        )
        if not rendered.enabled:
            continue
        enqueue_email(
            db,
            EmailMessage(
                to=registration.booker_email,
                subject=rendered.subject,
                text=rendered.body,
                category="event.payment_reminder",
            ),
        )
        if rendered.sms:
            enqueue_sms(
                db, registration.booker_phone, rendered.sms, category="event.payment_reminder"
            )
        sent += 1
    return sent


# --- Birthdays -------------------------------------------------------------------


def send_birthday_greetings(db: Session, *, today: date | None = None) -> int:
    org = get_org(db)
    if not org.birthday_greetings:
        return 0
    today = today or local_today()
    days = [(today.month, today.day)]
    # 29 February birthdays are greeted on 28 February in other years.
    if (today.month, today.day) == (2, 28) and not _is_leap(today.year):
        days.append((2, 29))
    rules = standing_rules(db, today)
    living = or_(
        *(
            status_filter(s, rules)
            for s in MemberStatus
            if s not in {MemberStatus.RESIGNED, MemberStatus.DECEASED}
        )
    )
    members = db.scalars(
        select(Member).where(
            Member.date_of_birth.is_not(None),
            Member.email.is_not(None),
            or_(
                *(
                    (extract("month", Member.date_of_birth) == m)
                    & (extract("day", Member.date_of_birth) == d)
                    for m, d in days
                )
            ),
            living,
        )
    ).all()
    sent = 0
    for member in members:
        if not _claim(db, "member.birthday", member.id, str(today.year)):
            continue
        rendered = templates.render(
            db,
            "member.birthday",
            {
                "org_name": org.short_name,
                "first_name": member.first_name,
                "full_name": member.full_name,
            },
        )
        if not rendered.enabled:
            continue
        enqueue_email(
            db,
            EmailMessage(
                to=member.email or "",
                subject=rendered.subject,
                text=rendered.body,
                category="member.birthday",
            ),
        )
        if rendered.sms:
            enqueue_sms(db, member.phone, rendered.sms, category="member.birthday")
        sent += 1
    return sent


# --- CPD -------------------------------------------------------------------------------


def send_cpd_reminders(db: Session, *, today: date | None = None) -> int:
    org = get_org(db)
    today = today or local_today()
    if org.cpd_annual_target_hours <= 0 or not org.cpd_reminder_month:
        return 0
    if today.month < org.cpd_reminder_month:
        return 0
    portal = f"{get_settings().web_base_url.rstrip('/')}/portal/cpd"
    sent = 0
    for member, hours in cpd.behind_members(db, today.year):
        if not _claim(db, "cpd.behind", member.id, str(today.year)):
            continue
        remaining = Decimal(org.cpd_annual_target_hours) - hours
        rendered = templates.render(
            db,
            "cpd.behind",
            {
                "org_name": org.short_name,
                "first_name": member.first_name,
                "year": str(today.year),
                "hours": format_hours(hours),
                "target": str(org.cpd_annual_target_hours),
                "remaining": format_hours(remaining),
                "portal_link": portal,
            },
        )
        if not rendered.enabled:
            continue
        enqueue_email(
            db,
            EmailMessage(
                to=member.email or "",
                subject=rendered.subject,
                text=rendered.body,
                category="cpd.behind",
            ),
        )
        sent += 1
    return sent


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


# --- Running them ----------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    key: str
    name: str
    run: Callable[[Session, Settings, date], int]


def _renewals(db: Session, settings: Settings, today: date) -> int:
    due = renewals.send_reminders(
        db, settings=settings, sender=OutboxEmailSender(db), meta=SYSTEM_META, today=today
    )
    return len(due)


JOBS: tuple[Job, ...] = (
    Job("renewal_reminders", "Renewal reminders", _renewals),
    Job("event_reminders", "Event reminders", lambda db, _s, t: send_event_reminders(db, today=t)),
    Job(
        "payment_reminders",
        "Event payment reminders",
        lambda db, _s, t: send_payment_reminders(db, today=t),
    ),
    Job("birthdays", "Birthday greetings", lambda db, _s, t: send_birthday_greetings(db, today=t)),
    Job(
        "certificates",
        "Attendance certificates",
        lambda db, _s, t: cpd.issue_due(db, sender=OutboxEmailSender(db), today=t),
    ),
    Job("cpd_reminders", "CPD reminders", lambda db, _s, t: send_cpd_reminders(db, today=t)),
)


def _claim_run(db: Session, job: Job, day: date) -> uuid.UUID | None:
    claimed = db.execute(
        insert(JobRun)
        .values(id=uuid.uuid4(), job=job.key, run_date=day)
        .on_conflict_do_nothing(index_elements=["job", "run_date"])
        .returning(JobRun.id)
    ).first()
    return claimed[0] if claimed else None


def _finish(db: Session, run_id: uuid.UUID, result: str) -> None:
    run = db.get(JobRun, run_id)
    if run is not None:
        run.finished_at = utcnow()
        run.result = result


def run_daily_jobs(
    sessions: sessionmaker[Session],
    settings: Settings,
    *,
    today: date | None = None,
) -> dict[str, str]:
    """Run each job not yet run today (background worker). Each job has its own
    transaction, so one failing doesn't stop the others; a failed job is tried
    again on the next check.
    """
    results: dict[str, str] = {}
    for job in JOBS:
        try:
            with sessions() as db, db.begin():
                day = today or local_today()
                run_id = _claim_run(db, job, day)
                if run_id is None:
                    continue
                result = f"{job.run(db, settings, day)} sent"
                _finish(db, run_id, result)
                results[job.key] = result
        except Exception:
            logger.exception("Daily job %s failed", job.key)
            results[job.key] = "failed"
    return results


def run_jobs_now(db: Session, settings: Settings, *, today: date | None = None) -> dict[str, str]:
    """Run every job straight away in the caller's transaction ("Run now").
    Safe at any time: each reminder is still sent only once.
    """
    day = today or local_today()
    results: dict[str, str] = {}
    for job in JOBS:
        with db.begin_nested():
            run_id = _claim_run(db, job, day)
            result = f"{job.run(db, settings, day)} sent"
            if run_id is not None:
                _finish(db, run_id, result)
            results[job.key] = result
    return results


def jobs_due(db: Session, settings: Settings) -> bool:
    """True once the daily hour has passed and some job hasn't run today."""
    org = get_org(db)
    now = local_time(utcnow())
    if now.hour < org.daily_jobs_hour:
        return False
    done = db.scalar(select(func.count()).select_from(JobRun).where(JobRun.run_date == now.date()))
    return (done or 0) < len(JOBS)
