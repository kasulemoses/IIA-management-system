"""Renewals: billing the membership year in bulk, reminders, and member self-renewal.

The membership year runs June to May (configurable). A member's next year is the
one after their paid-up date, or the current year if they are behind. Billing
uses `member_service.create_membership_invoice`, which adds the reactivation fee
on its own when a membership has lapsed for longer than the configured years.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.email import EmailMessage, EmailSender
from app.core.errors import AppError, BusinessRuleError, ConflictError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.billing.invoice_service import OPEN_STATUSES
from app.modules.billing.models import Invoice
from app.modules.identity.models import User
from app.modules.membership import member_service
from app.modules.membership.models import (
    Lifecycle,
    Member,
    MembershipPeriod,
    PeriodStatus,
)
from app.modules.membership.status import LABELS, MemberStatus, derive
from app.modules.messaging import templates
from app.modules.messaging.outbox import enqueue_sms
from app.modules.messaging.templates import Rendered
from app.modules.renewals.models import RenewalReminder
from app.modules.settings.service import (
    MembershipYear,
    get_org,
    local_today,
    membership_year_for,
)

# A reminder is still sent if the scheduled day was missed by up to this many days
# (e.g. the job didn't run over a weekend), but older ones are skipped, not sent late.
REMINDER_WINDOW_DAYS = 6
DEFAULT_BULK_STATUSES = (MemberStatus.ACTIVE, MemberStatus.GRACE, MemberStatus.EXPIRED)


def year_containing(db: Session, on: date) -> MembershipYear:
    return membership_year_for(on, get_org(db).membership_year_start_month)


def next_year_for(db: Session, member: Member, today: date | None = None) -> MembershipYear:
    """The year this member should pay for next."""
    year = year_containing(db, today or local_today())
    if member.paid_through and member.paid_through >= year.end:
        return year_containing(db, year.end + timedelta(days=1))
    return year


def _period(db: Session, member_id: uuid.UUID, year: MembershipYear) -> MembershipPeriod | None:
    return db.scalar(
        select(MembershipPeriod).where(
            MembershipPeriod.member_id == member_id,
            MembershipPeriod.year_start == year.start,
            MembershipPeriod.status != PeriodStatus.CANCELLED,
        )
    )


def open_invoice_for(db: Session, member_id: uuid.UUID, year: MembershipYear) -> Invoice | None:
    period = _period(db, member_id, year)
    if period is None or period.invoice_id is None:
        return None
    invoice = db.get(Invoice, period.invoice_id)
    return invoice if invoice is not None and invoice.status in OPEN_STATUSES else None


# --- Bulk billing --------------------------------------------------------------------


@dataclass
class BulkPlan:
    year: MembershipYear
    to_bill: list[Member]
    already_billed: int = 0
    no_category: int = 0
    other_status: int = 0
    by_status: dict[str, int] = field(default_factory=dict)


def plan_bulk(db: Session, *, year: MembershipYear, statuses: set[MemberStatus]) -> BulkPlan:
    rules = member_service.standing_rules(db)
    billed = set(
        db.scalars(
            select(MembershipPeriod.member_id).where(
                MembershipPeriod.year_start == year.start,
                MembershipPeriod.status != PeriodStatus.CANCELLED,
            )
        )
    )
    plan = BulkPlan(year=year, to_bill=[])
    members = db.scalars(
        select(Member).where(Member.lifecycle == Lifecycle.MEMBER).order_by(Member.full_name)
    )
    for member in members:
        status = derive(member.lifecycle, member.paid_through, rules)
        if member.id in billed or (member.paid_through and member.paid_through >= year.end):
            plan.already_billed += 1
        elif status not in statuses:
            plan.other_status += 1
        elif member.category_id is None:
            plan.no_category += 1
        else:
            plan.to_bill.append(member)
            plan.by_status[status.value] = plan.by_status.get(status.value, 0) + 1
    return plan


@dataclass
class BulkResult:
    billed: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    remaining: int = 0


def bill_bulk(
    db: Session,
    *,
    year: MembershipYear,
    statuses: set[MemberStatus],
    limit: int,
    actor: User,
    sender: EmailSender,
    meta: RequestMeta,
) -> BulkResult:
    """Bill up to `limit` members; run again for the rest (keeps each request short)."""
    plan = plan_bulk(db, year=year, statuses=statuses)
    result = BulkResult(remaining=max(0, len(plan.to_bill) - limit))
    for member in plan.to_bill[:limit]:
        try:
            with db.begin_nested():
                billed = member_service.create_membership_invoice(
                    db,
                    actor=actor,
                    request=member_service.MembershipInvoiceRequest(
                        member_id=member.id, year_start=year.start
                    ),
                    sender=sender,
                    meta=meta,
                )
            result.billed.append(
                {
                    "member_id": member.id,
                    "member_name": member.full_name,
                    "invoice_number": billed.invoice.number,
                    "total": billed.invoice.total,
                    "notes": billed.notes,
                }
            )
        except AppError as exc:
            result.failed.append(
                {"member_id": member.id, "member_name": member.full_name, "reason": exc.message}
            )
    audit.record(
        db,
        action="renewals.bulk_billed",
        summary=f"Billed {len(result.billed)} member(s) for {year.label}"
        + (f"; {len(result.failed)} could not be billed" if result.failed else ""),
        actor=actor,
        meta=meta,
        entity_type="membership_year",
        entity_id=year.label,
        changes={"statuses": sorted(s.value for s in statuses), "remaining": result.remaining},
    )
    return result


def year_overview(db: Session, year: MembershipYear) -> dict[str, int]:
    periods = list(
        db.scalars(
            select(MembershipPeriod).where(
                MembershipPeriod.year_start == year.start,
                MembershipPeriod.status != PeriodStatus.CANCELLED,
            )
        )
    )
    plan = plan_bulk(db, year=year, statuses=set(DEFAULT_BULK_STATUSES))
    return {
        "members": db.scalar(
            select(func.count()).select_from(Member).where(Member.lifecycle == Lifecycle.MEMBER)
        )
        or 0,
        "paid": sum(1 for p in periods if p.status == PeriodStatus.PAID),
        "invoiced_unpaid": sum(1 for p in periods if p.status == PeriodStatus.PENDING),
        "not_billed": len(plan.to_bill),
        "no_category": plan.no_category,
    }


# --- Member self-renewal ----------------------------------------------------------------


def renew_self(
    db: Session, member: Member, *, user: User, sender: EmailSender, meta: RequestMeta
) -> Invoice:
    """The member's invoice for their next year: the open one, or a new one."""
    if member.lifecycle != Lifecycle.MEMBER:
        raise BusinessRuleError(
            f"Your membership is {member.lifecycle}. Contact the secretariat to reinstate it."
        )
    year = next_year_for(db, member)
    current = year_containing(db, local_today())
    if year.start > current.end:
        following = year_containing(db, current.end + timedelta(days=1))
        if year.start > following.end:
            raise ConflictError(
                f"You are paid up to {_long(member.paid_through or year.start)}. "
                "Renewal opens for the following year later."
            )
    existing = open_invoice_for(db, member.id, year)
    if existing is not None:
        return existing
    if _period(db, member.id, year) is not None:
        raise ConflictError(f"Your {year.label} subscription is already paid.")
    return member_service.create_membership_invoice(
        db,
        actor=user,
        request=member_service.MembershipInvoiceRequest(member_id=member.id),
        sender=sender,
        meta=meta,
    ).invoice


# --- Reminders ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DueReminder:
    member: Member
    days_before: int
    scheduled_for: date


def due_reminders(db: Session, today: date | None = None) -> list[DueReminder]:
    today = today or local_today()
    org = get_org(db)
    offsets = sorted(set(org.renewal_reminder_days or []), reverse=True)
    if not offsets:
        return []
    earliest = today - timedelta(days=max(0, -min(offsets)) + REMINDER_WINDOW_DAYS)
    latest = today + timedelta(days=max(0, *offsets))
    members = list(
        db.scalars(
            select(Member).where(
                Member.lifecycle == Lifecycle.MEMBER,
                Member.email.is_not(None),
                Member.paid_through.is_not(None),
                Member.paid_through >= earliest,
                Member.paid_through <= latest,
            )
        )
    )
    if not members:
        return []
    sent = {
        (r.member_id, r.paid_through, r.days_before)
        for r in db.scalars(
            select(RenewalReminder).where(RenewalReminder.member_id.in_([m.id for m in members]))
        )
    }
    due: list[DueReminder] = []
    for member in members:
        assert member.paid_through is not None  # noqa: S101 - filtered above
        # The most recent scheduled reminder that has come round, if it is not too old.
        candidates = [
            (member.paid_through - timedelta(days=d), d)
            for d in offsets
            if member.paid_through - timedelta(days=d) <= today
        ]
        if not candidates:
            continue
        scheduled, days = max(candidates)
        if (today - scheduled).days > REMINDER_WINDOW_DAYS:
            continue
        if (member.id, member.paid_through, days) in sent:
            continue
        due.append(DueReminder(member=member, days_before=days, scheduled_for=scheduled))
    return sorted(due, key=lambda d: d.member.full_name)


def _long(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _reminder_message(db: Session, reminder: DueReminder, settings: Settings) -> Rendered:
    member = reminder.member
    assert member.paid_through is not None  # noqa: S101
    org = get_org(db)
    year = year_containing(db, member.paid_through + timedelta(days=1))
    invoice = open_invoice_for(db, member.id, year)
    portal = f"{settings.web_base_url.rstrip('/')}/portal"
    grace_end = member.paid_through + timedelta(days=org.grace_period_days)
    days = reminder.days_before
    key = "renewal.before" if days > 0 else "renewal.due_today" if days == 0 else "renewal.after"
    if invoice is not None:
        how = (
            f"Your invoice {invoice.number} for {year.label} has a balance of "
            f"{invoice.currency} {invoice.balance:,.0f}. Please quote the invoice number when you pay."
        )
    else:
        how = f"Renew in the member portal, where your invoice is created straight away: {portal}"
    if org.payment_instructions:
        how += f"\n\nHow to pay:\n{org.payment_instructions}"
    return templates.render(
        db,
        key,
        {
            "org_name": org.short_name,
            "first_name": member.first_name,
            "full_name": member.full_name,
            "paid_through": _long(member.paid_through),
            "membership_year": year.label,
            "grace_ends": _long(grace_end),
            "payment_details": how,
            "portal_link": portal,
        },
    )


def send_reminders(
    db: Session,
    *,
    settings: Settings,
    sender: EmailSender,
    meta: RequestMeta,
    actor: User | None = None,
    today: date | None = None,
    dry_run: bool = False,
) -> list[DueReminder]:
    due = due_reminders(db, today)
    if dry_run or not due:
        return due
    for reminder in due:
        assert reminder.member.paid_through is not None  # noqa: S101
        rendered = _reminder_message(db, reminder, settings)
        if rendered.enabled:
            if reminder.member.email:
                sender.send(
                    EmailMessage(
                        to=reminder.member.email,
                        subject=rendered.subject,
                        text=rendered.body,
                        category="renewal.reminder",
                    )
                )
            if rendered.sms:
                enqueue_sms(db, reminder.member.phone, rendered.sms, category="renewal.reminder")
        db.add(
            RenewalReminder(
                member_id=reminder.member.id,
                paid_through=reminder.member.paid_through,
                days_before=reminder.days_before,
            )
        )
    audit.record(
        db,
        action="renewals.reminders_sent",
        summary=f"Sent {len(due)} renewal reminder(s)",
        actor=actor,
        actor_label=None if actor else "system:reminders",
        meta=meta,
        entity_type="renewals",
        changes={"members": [r.member.full_name for r in due][:50]},
    )
    return due


def describe(reminder: DueReminder) -> str:
    days = reminder.days_before
    if days > 0:
        return f"{days} days before expiry"
    if days == 0:
        return "on the expiry day"
    return f"{-days} days after expiry"


def status_label(db: Session, member: Member) -> str:
    return LABELS[member_service.member_status(db, member)]
