"""The reports: membership, member register, finance, events, one event, monthly pack."""

import statistics
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.errors import NotFoundError
from app.modules.applications.models import Application, ApplicationStatus
from app.modules.billing.models import (
    CatalogItem,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    ItemKind,
    Payment,
    PaymentAllocation,
    PaymentStatus,
    Receipt,
)
from app.modules.billing.pdf import METHOD_LABELS
from app.modules.cpd.models import CpdRecord, CpdSource, CpdStatus
from app.modules.events.models import (
    Attendee,
    CheckIn,
    CheckInResult,
    Event,
    EventStatus,
    Registration,
    RegistrationStatus,
    TicketType,
)
from app.modules.membership.member_service import standing_rules
from app.modules.membership.models import (
    Lifecycle,
    Member,
    MembershipCategory,
    MembershipPeriod,
    PeriodStatus,
)
from app.modules.membership.status import GOOD_STANDING, LABELS, MemberStatus, derive
from app.modules.reports.model import Column, Figure, Kind, Period, Report, Section, Value
from app.modules.settings.service import get_org, local_today

ZERO = Decimal(0)

KIND_LABELS: dict[str, str] = {
    ItemKind.MEMBERSHIP_JOINING: "Joining fees",
    ItemKind.MEMBERSHIP_SUBSCRIPTION: "Annual subscriptions",
    ItemKind.MEMBERSHIP_REACTIVATION: "Reactivation fees",
    ItemKind.EVENT: "Events",
    ItemKind.TRAINING: "Training",
    ItemKind.LETTER: "Letters of good standing",
    ItemKind.DONATION: "Donations",
    ItemKind.SPONSORSHIP: "Sponsorship",
    ItemKind.ADVERTISING: "Advertising",
    ItemKind.OTHER: "Other",
}

NOT_GOOD = (MemberStatus.EXPIRED, MemberStatus.LAPSED, MemberStatus.NEVER_PAID)


def _pct(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


# --- Membership ------------------------------------------------------------------------


def _categories(db: Session) -> dict[uuid.UUID, str]:
    return {c.id: c.name for c in db.scalars(select(MembershipCategory))}


def member_statuses(db: Session) -> list[tuple[Member, MemberStatus]]:
    rules = standing_rules(db)
    members = db.scalars(select(Member).order_by(Member.last_name, Member.first_name)).all()
    return [(m, derive(m.lifecycle, m.paid_through, rules)) for m in members]


def membership_sections(db: Session, period: Period) -> tuple[list[Figure], list[Section]]:
    rules = standing_rules(db)
    categories = _categories(db)
    people = member_statuses(db)
    by_status = Counter(status for _, status in people)
    on_register = sum(1 for m, _ in people if m.lifecycle == Lifecycle.MEMBER)
    good = sum(by_status[s] for s in GOOD_STANDING)

    joined = [
        m
        for m, _ in people
        if m.first_joined_on and period.start <= m.first_joined_on <= period.end
    ]
    renewals = db.execute(
        select(MembershipPeriod, Member)
        .join(Member, Member.id == MembershipPeriod.member_id)
        .where(
            MembershipPeriod.status == PeriodStatus.PAID,
            MembershipPeriod.paid_on >= period.start,
            MembershipPeriod.paid_on <= period.end,
        )
        .order_by(MembershipPeriod.paid_on, Member.last_name)
    ).all()
    # Grace ended inside the period: paid_through + grace days falls in it.
    grace = timedelta(days=rules.grace_period_days)
    left = [
        (m, s)
        for m, s in people
        if m.lifecycle == Lifecycle.MEMBER
        and m.paid_through is not None
        and period.start <= m.paid_through + grace + timedelta(days=1) <= period.end
        and s not in GOOD_STANDING
    ]

    figures = [
        Figure("Members on the register", on_register),
        Figure("In good standing", good, note=f"{_pct(good, on_register) or 0}% of the register"),
        Figure("Not in good standing", sum(by_status[s] for s in NOT_GOOD)),
        Figure("Joined in this period", len(joined)),
        Figure("Renewals paid in this period", len(renewals)),
        Figure("Left good standing in this period", len(left)),
    ]

    status_rows: list[dict[str, Value]] = [
        {"status": LABELS[s], "count": by_status[s], "share": _pct(by_status[s], len(people))}
        for s in MemberStatus
        if by_status[s]
    ]
    per_category: dict[str, Counter[str]] = defaultdict(Counter)
    for m, s in people:
        name = categories.get(m.category_id, "No category") if m.category_id else "No category"
        group = "good" if s in GOOD_STANDING else "not_good" if s in NOT_GOOD else "other"
        per_category[name][group] += 1
    category_rows: list[dict[str, Value]] = [
        {
            "category": name,
            "good": c["good"],
            "not_good": c["not_good"],
            "other": c["other"],
            "total": c.total(),
        }
        for name, c in sorted(per_category.items())
    ]
    sections = [
        Section(
            "Members by status",
            [
                Column("status", "Status"),
                Column("count", "Members", Kind.NUMBER),
                Column("share", "Share", Kind.PERCENT),
            ],
            status_rows,
            total={"status": "Total", "count": len(people)},
            note="Standing today, worked out from each member's paid-up date.",
            empty="No members yet.",
        ),
        Section(
            "Members by category",
            [
                Column("category", "Category"),
                Column("good", "In good standing", Kind.NUMBER),
                Column("not_good", "Not in good standing", Kind.NUMBER),
                Column("other", "Suspended / resigned / deceased", Kind.NUMBER),
                Column("total", "Total", Kind.NUMBER),
            ],
            category_rows,
            empty="No members yet.",
        ),
        Section(
            "Joined in this period",
            [
                Column("name", "Name"),
                Column("iia_id", "IIA Global ID"),
                Column("category", "Category"),
                Column("joined", "Joined", Kind.DATE),
                Column("email", "Email"),
            ],
            [
                {
                    "name": m.full_name,
                    "iia_id": m.iia_global_id,
                    "category": categories.get(m.category_id) if m.category_id else None,
                    "joined": m.first_joined_on,
                    "email": m.email,
                }
                for m in sorted(joined, key=lambda m: (m.first_joined_on or date.min, m.full_name))
            ],
        ),
        Section(
            "Renewals paid in this period",
            [
                Column("name", "Name"),
                Column("iia_id", "IIA Global ID"),
                Column("year", "Membership year"),
                Column("paid_on", "Paid on", Kind.DATE),
            ],
            [
                {
                    "name": m.full_name,
                    "iia_id": m.iia_global_id,
                    "year": f"{p.year_start:%b %Y} \u2013 {p.year_end:%b %Y}",
                    "paid_on": p.paid_on,
                }
                for p, m in renewals
            ],
        ),
        Section(
            "Left good standing in this period",
            [
                Column("name", "Name"),
                Column("paid_through", "Paid up to", Kind.DATE),
                Column("status", "Status now"),
                Column("email", "Email"),
                Column("phone", "Phone"),
            ],
            [
                {
                    "name": m.full_name,
                    "paid_through": m.paid_through,
                    "status": LABELS[s],
                    "email": m.email,
                    "phone": m.phone,
                }
                for m, s in left
            ],
            note="Their grace period ended in this period without a renewal. Worth a call.",
        ),
    ]
    return figures, sections


def membership_report(db: Session, period: Period) -> Report:
    figures, sections = membership_sections(db, period)
    return Report("membership", "Membership report", period.label, figures, sections)


def member_register(db: Session) -> Report:
    categories = _categories(db)
    rows: list[dict[str, Value]] = [
        {
            "name": m.full_name,
            "iia_id": m.iia_global_id,
            "category": categories.get(m.category_id) if m.category_id else None,
            "status": LABELS[s],
            "paid_through": m.paid_through,
            "joined": m.first_joined_on,
            "email": m.email,
            "phone": m.phone,
            "employer": m.employer_name,
            "district": m.district,
        }
        for m, s in member_statuses(db)
    ]
    return Report(
        "register",
        "Member register",
        f"As at {local_today():%-d %b %Y}",
        [Figure("Members", len(rows))],
        [
            Section(
                "Members",
                [
                    Column("name", "Name"),
                    Column("iia_id", "IIA Global ID"),
                    Column("category", "Category"),
                    Column("status", "Status"),
                    Column("paid_through", "Paid up to", Kind.DATE),
                    Column("joined", "Joined", Kind.DATE),
                    Column("email", "Email"),
                    Column("phone", "Phone"),
                    Column("employer", "Employer"),
                    Column("district", "District"),
                ],
                rows,
                empty="No members yet.",
            )
        ],
        ["Contains personal details. Keep downloaded copies safe and delete them when done."],
    )


# --- Finance ---------------------------------------------------------------------------


def _confirmed_payments(db: Session, period: Period) -> list[Payment]:
    return list(
        db.scalars(
            select(Payment)
            .where(
                Payment.status == PaymentStatus.CONFIRMED,
                Payment.received_on >= period.start,
                Payment.received_on <= period.end,
            )
            .order_by(Payment.received_on, Payment.created_at)
        )
    )


def income_by_type(db: Session, payments: list[Payment]) -> dict[str, Decimal]:
    """Split each payment over what it paid for, by the kind of each invoice line.

    A payment allocated to an invoice is shared across that invoice's lines in
    proportion to their totals. Money not yet allocated is shown on its own.
    """
    if not payments:
        return {}
    ids = [p.id for p in payments]
    allocations = db.scalars(
        select(PaymentAllocation).where(PaymentAllocation.payment_id.in_(ids))
    ).all()
    allocated: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for a in allocations:
        allocated[a.payment_id] += a.amount
    invoice_ids = {a.invoice_id for a in allocations}
    invoices = {i.id: i for i in db.scalars(select(Invoice).where(Invoice.id.in_(invoice_ids)))}
    lines: dict[uuid.UUID, list[tuple[Decimal, str]]] = defaultdict(list)
    for line, kind in db.execute(
        select(InvoiceLine, CatalogItem.kind)
        .outerjoin(CatalogItem, CatalogItem.id == InvoiceLine.catalog_item_id)
        .where(InvoiceLine.invoice_id.in_(invoice_ids))
    ).all():
        invoice = invoices[line.invoice_id]
        fallback = ItemKind.EVENT if invoice.source == "event_registration" else ItemKind.OTHER
        lines[line.invoice_id].append((line.line_total, kind or fallback))

    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for a in allocations:
        parts = lines.get(a.invoice_id) or [(Decimal(1), ItemKind.OTHER)]
        whole = sum((amount for amount, _ in parts), ZERO)
        remaining = a.amount
        for i, (amount, kind) in enumerate(parts):
            share = (
                remaining
                if i == len(parts) - 1
                else (a.amount * amount / whole).quantize(Decimal("0.01"))
                if whole
                else ZERO
            )
            totals[KIND_LABELS.get(kind, kind)] += share
            remaining -= share
    unallocated = sum((p.amount - allocated[p.id] for p in payments), ZERO)
    if unallocated:
        totals["Not yet matched to an invoice"] += unallocated
    return dict(sorted(totals.items(), key=lambda kv: -kv[1]))


def outstanding_invoices(db: Session) -> list[Invoice]:
    return list(
        db.scalars(
            select(Invoice)
            .where(Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID]))
            .order_by(Invoice.due_date, Invoice.number)
        )
    )


AGE_BANDS = (
    "Not yet due",
    "1\u201330 days overdue",
    "31\u201360 days",
    "61\u201390 days",
    "Over 90 days",
)


def _age_band(invoice: Invoice, today: date) -> str:
    if invoice.due_date is None or invoice.due_date >= today:
        return AGE_BANDS[0]
    days = (today - invoice.due_date).days
    if days <= 30:
        return AGE_BANDS[1]
    if days <= 60:
        return AGE_BANDS[2]
    if days <= 90:
        return AGE_BANDS[3]
    return AGE_BANDS[4]


def finance_sections(db: Session, period: Period) -> tuple[list[Figure], list[Section]]:
    today = local_today()
    payments = _confirmed_payments(db, period)
    received = sum((p.amount for p in payments), ZERO)
    by_type = income_by_type(db, payments)
    by_method: dict[str, list[Decimal]] = defaultdict(list)
    for p in payments:
        by_method[METHOD_LABELS.get(p.method, p.method)].append(p.amount)
    receipts = {
        r.payment_id: r.number
        for r in db.scalars(select(Receipt).where(Receipt.payment_id.in_([p.id for p in payments])))
    }
    issued = list(
        db.scalars(
            select(Invoice)
            .where(
                Invoice.status != InvoiceStatus.VOID,
                Invoice.status != InvoiceStatus.DRAFT,
                Invoice.issue_date >= period.start,
                Invoice.issue_date <= period.end,
            )
            .order_by(Invoice.issue_date, Invoice.number)
        )
    )
    outstanding = outstanding_invoices(db)
    owed = sum((i.balance for i in outstanding), ZERO)
    overdue = sum((i.balance for i in outstanding if i.due_date and i.due_date < today), ZERO)
    pending = db.execute(
        select(func.count(), func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.status == PaymentStatus.PENDING
        )
    ).one()
    ages: dict[str, list[Decimal]] = {band: [] for band in AGE_BANDS}
    for i in outstanding:
        ages[_age_band(i, today)].append(i.balance)

    figures = [
        Figure("Money received", received, Kind.MONEY, note=f"{len(payments)} confirmed payments"),
        Figure(
            "Invoiced",
            sum((i.total for i in issued), ZERO),
            Kind.MONEY,
            note=f"{len(issued)} invoices issued",
        ),
        Figure("Owed to us now", owed, Kind.MONEY, note=f"{len(outstanding)} unpaid invoices"),
        Figure("Of which overdue", overdue, Kind.MONEY),
        Figure(
            "Payments waiting for Finance to confirm",
            Decimal(pending[1]),
            Kind.MONEY,
            note=f"{pending[0]} payments (not counted above)",
        ),
    ]
    money_total = Column("amount", "Amount (UGX)", Kind.MONEY)
    sections = [
        Section(
            "Income by type",
            [Column("type", "Type"), money_total, Column("share", "Share", Kind.PERCENT)],
            [
                {
                    "type": k,
                    "amount": v,
                    "share": round(100 * v / received) if received else None,
                }
                for k, v in by_type.items()
            ],
            total={"type": "Total received", "amount": received} if payments else None,
            note="Confirmed payments by date received, split by what they paid for.",
        ),
        Section(
            "Payments by method",
            [Column("method", "Method"), Column("count", "Payments", Kind.NUMBER), money_total],
            [
                {"method": m, "count": len(v), "amount": sum(v, ZERO)}
                for m, v in sorted(by_method.items(), key=lambda kv: -sum(kv[1], ZERO))
            ],
            total={"method": "Total", "count": len(payments), "amount": received}
            if payments
            else None,
        ),
        Section(
            "Outstanding invoices by age",
            [Column("band", "Age"), Column("count", "Invoices", Kind.NUMBER), money_total],
            [{"band": band, "count": len(v), "amount": sum(v, ZERO)} for band, v in ages.items()],
            total={"band": "Total owed", "count": len(outstanding), "amount": owed},
            note=f"As at {today:%-d %b %Y}, counted from each invoice's due date.",
        ),
        Section(
            "Payments received",
            [
                Column("received_on", "Received", Kind.DATE),
                Column("receipt", "Receipt"),
                Column("payer", "Payer"),
                Column("method", "Method"),
                Column("reference", "Reference"),
                money_total,
            ],
            [
                {
                    "received_on": p.received_on,
                    "receipt": receipts.get(p.id),
                    "payer": p.payer_name,
                    "method": METHOD_LABELS.get(p.method, p.method),
                    "reference": p.external_reference,
                    "amount": p.amount,
                }
                for p in payments
            ],
            total={"payer": "Total", "amount": received} if payments else None,
        ),
        Section(
            "Invoices issued",
            [
                Column("issued", "Issued", Kind.DATE),
                Column("number", "Invoice"),
                Column("customer", "Customer"),
                Column("total", "Total", Kind.MONEY),
                Column("paid", "Paid", Kind.MONEY),
                Column("balance", "Balance", Kind.MONEY),
                Column("status", "Status"),
            ],
            [
                {
                    "issued": i.issue_date,
                    "number": i.number,
                    "customer": i.customer_name,
                    "total": i.total,
                    "paid": i.amount_paid,
                    "balance": i.balance,
                    "status": i.status.replace("_", " ").capitalize(),
                }
                for i in issued
            ],
            total={
                "customer": "Total",
                "total": sum((i.total for i in issued), ZERO),
                "paid": sum((i.amount_paid for i in issued), ZERO),
                "balance": sum((i.balance for i in issued), ZERO),
            }
            if issued
            else None,
        ),
        Section(
            "Unpaid invoices",
            [
                Column("number", "Invoice"),
                Column("customer", "Customer"),
                Column("email", "Email"),
                Column("due", "Due", Kind.DATE),
                Column("age", "Age"),
                Column("balance", "Balance", Kind.MONEY),
            ],
            [
                {
                    "number": i.number,
                    "customer": i.customer_name,
                    "email": i.customer_email,
                    "due": i.due_date,
                    "age": _age_band(i, today),
                    "balance": i.balance,
                }
                for i in outstanding
            ],
            total={"customer": "Total", "balance": owed} if outstanding else None,
            note="Everything still owed today, whatever the period.",
            empty="Nothing is owed.",
        ),
    ]
    return figures, sections


def finance_report(db: Session, period: Period) -> Report:
    figures, sections = finance_sections(db, period)
    return Report("finance", "Finance report", period.label, figures, sections)


def monthly_income(db: Session, months: list[Period]) -> list[Decimal]:
    out = []
    for m in months:
        total = db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.status == PaymentStatus.CONFIRMED,
                Payment.received_on >= m.start,
                Payment.received_on <= m.end,
            )
        )
        out.append(Decimal(total or 0))
    return out


# --- Events ----------------------------------------------------------------------------


def _checked_in(db: Session, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Distinct attendees with an accepted, not undone, check-in, per event."""
    if not event_ids:
        return {}
    rows = db.execute(
        select(CheckIn.event_id, func.count(func.distinct(CheckIn.attendee_id)))
        .where(
            CheckIn.event_id.in_(event_ids),
            CheckIn.result == CheckInResult.ACCEPTED,
            CheckIn.undone_at.is_(None),
            CheckIn.attendee_id.is_not(None),
        )
        .group_by(CheckIn.event_id)
    ).all()
    return dict(rows)


def events_sections(
    db: Session, period: Period, *, show_money: bool
) -> tuple[list[Figure], list[Section]]:
    events = list(
        db.scalars(
            select(Event)
            .where(
                Event.status != EventStatus.DRAFT,
                Event.starts_at >= period.starts_at,
                Event.starts_at < period.ends_before,
            )
            .order_by(Event.starts_at)
        )
    )
    ids = [e.id for e in events]
    attendee_counts: dict[tuple[uuid.UUID, str], int] = {
        (event_id, status): count
        for event_id, status, count in db.execute(
            select(Attendee.event_id, Attendee.status, func.count())
            .where(Attendee.event_id.in_(ids))
            .group_by(Attendee.event_id, Attendee.status)
        ).all()
    }
    money: dict[uuid.UUID, tuple[Decimal, Decimal]] = {
        event_id: (Decimal(expected or 0), Decimal(paid or 0))
        for event_id, expected, paid in db.execute(
            select(
                Registration.event_id,
                func.sum(Registration.total),
                func.sum(func.coalesce(Invoice.amount_paid, 0)),
            )
            .outerjoin(Invoice, Invoice.id == Registration.invoice_id)
            .where(
                Registration.event_id.in_(ids),
                Registration.status != RegistrationStatus.CANCELLED,
            )
            .group_by(Registration.event_id)
        ).all()
    }
    checked = _checked_in(db, ids)
    rows: list[dict[str, Value]] = []
    total_confirmed = total_pending = total_checked = 0
    for e in events:
        confirmed = attendee_counts.get((e.id, RegistrationStatus.CONFIRMED), 0)
        pending = attendee_counts.get((e.id, RegistrationStatus.PENDING_PAYMENT), 0)
        total_confirmed += confirmed
        total_pending += pending
        total_checked += checked.get(e.id, 0)
        row: dict[str, Value] = {
            "event": e.title,
            "date": local_time(e.starts_at).date(),
            "status": "Cancelled"
            if e.status == EventStatus.CANCELLED
            else "Held"
            if e.ends_at < utcnow()
            else "Upcoming",
            "confirmed": confirmed,
            "pending": pending,
            "checked_in": checked.get(e.id, 0),
            "turnout": _pct(checked.get(e.id, 0), confirmed),
        }
        if show_money:
            row["expected"], row["paid"] = money.get(e.id, (ZERO, ZERO))
        rows.append(row)
    columns = [
        Column("event", "Event"),
        Column("date", "Date", Kind.DATE),
        Column("status", "Status"),
        Column("confirmed", "Confirmed attendees", Kind.NUMBER),
        Column("pending", "Awaiting payment", Kind.NUMBER),
        Column("checked_in", "Checked in", Kind.NUMBER),
        Column("turnout", "Turnout", Kind.PERCENT),
    ]
    if show_money:
        columns += [
            Column("expected", "Booked value", Kind.MONEY),
            Column("paid", "Paid", Kind.MONEY),
        ]
    figures = [
        Figure("Events", len(events)),
        Figure("Confirmed attendees", total_confirmed),
        Figure(
            "Checked in",
            total_checked,
            note=f"{_pct(total_checked, total_confirmed) or 0}% turnout",
        ),
    ]
    if show_money:
        figures.append(
            Figure(
                "Paid for events in this period",
                sum((v[1] for v in money.values()), ZERO),
                Kind.MONEY,
            )
        )
    total: dict[str, Value] = {
        "event": "Total",
        "confirmed": total_confirmed,
        "pending": total_pending,
        "checked_in": total_checked,
        "turnout": _pct(total_checked, total_confirmed),
    }
    if show_money:
        total["expected"] = sum((v[0] for v in money.values()), ZERO)
        total["paid"] = sum((v[1] for v in money.values()), ZERO)
    sections = [
        Section(
            "Events",
            columns,
            rows,
            total=total if rows else None,
            note="Events starting in this period. Turnout is checked in ÷ confirmed.",
            empty="No events in this period.",
        )
    ]
    return figures, sections


def events_report(db: Session, period: Period, *, show_money: bool) -> Report:
    figures, sections = events_sections(db, period, show_money=show_money)
    return Report("events", "Events report", period.label, figures, sections)


def event_pack(db: Session, event_id: uuid.UUID, *, show_money: bool) -> Report:
    event = db.get(Event, event_id)
    if event is None:
        raise NotFoundError("Event not found.")
    tickets = {
        t.id: t for t in db.scalars(select(TicketType).where(TicketType.event_id == event.id))
    }
    attendees = db.execute(
        select(Attendee, Registration)
        .join(Registration, Registration.id == Attendee.registration_id)
        .where(Attendee.event_id == event.id)
        .order_by(Attendee.full_name)
    ).all()
    first_scan: dict[uuid.UUID | None, datetime] = dict(
        db.execute(
            select(CheckIn.attendee_id, func.min(CheckIn.scanned_at))
            .where(
                CheckIn.event_id == event.id,
                CheckIn.result == CheckInResult.ACCEPTED,
                CheckIn.undone_at.is_(None),
            )
            .group_by(CheckIn.attendee_id)
        ).all()
    )
    by_day = db.execute(
        select(CheckIn.day, func.count(func.distinct(CheckIn.attendee_id)))
        .where(
            CheckIn.event_id == event.id,
            CheckIn.result == CheckInResult.ACCEPTED,
            CheckIn.undone_at.is_(None),
        )
        .group_by(CheckIn.day)
        .order_by(CheckIn.day)
    ).all()
    status_count = Counter(a.status for a, _ in attendees)
    confirmed = status_count[RegistrationStatus.CONFIRMED]
    checked = sum(
        1 for a, _ in attendees if a.id in first_scan and a.status == RegistrationStatus.CONFIRMED
    )

    per_ticket: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    value: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for a, _ in attendees:
        per_ticket[a.ticket_type_id][a.status] += 1
        if a.status != RegistrationStatus.CANCELLED:
            value[a.ticket_type_id] += a.unit_price

    registrations = {r.id: r for _, r in attendees}
    unpaid = [r for r in registrations.values() if r.status == RegistrationStatus.PENDING_PAYMENT]
    invoices = {
        i.id: i
        for i in db.scalars(
            select(Invoice).where(
                Invoice.id.in_([r.invoice_id for r in registrations.values() if r.invoice_id])
            )
        )
    }
    received = sum(
        (
            i.amount_paid
            for r in registrations.values()
            if r.status != RegistrationStatus.CANCELLED and (i := invoices.get(r.invoice_id))  # type: ignore[arg-type]
        ),
        ZERO,
    )

    figures = [
        Figure(
            "Confirmed attendees",
            confirmed,
            note=f"capacity {event.capacity}" if event.capacity else None,
        ),
        Figure("Awaiting payment", status_count[RegistrationStatus.PENDING_PAYMENT]),
        Figure("Checked in", checked, note=f"{_pct(checked, confirmed) or 0}% turnout"),
        Figure("Did not attend", confirmed - checked if event.ends_at < utcnow() else None),
        Figure("Cancelled", status_count[RegistrationStatus.CANCELLED]),
    ]
    if show_money:
        figures += [
            Figure("Booked value", sum(value.values(), ZERO), Kind.MONEY),
            Figure("Received", received, Kind.MONEY),
        ]

    ticket_columns = [
        Column("ticket", "Ticket"),
        Column("audience", "For"),
        Column("price", "Price", Kind.MONEY),
        Column("confirmed", "Confirmed", Kind.NUMBER),
        Column("pending", "Awaiting payment", Kind.NUMBER),
    ]
    if show_money:
        ticket_columns.append(Column("value", "Booked value", Kind.MONEY))
    ticket_rows: list[dict[str, Value]] = []
    for t in sorted(tickets.values(), key=lambda t: t.position):
        row: dict[str, Value] = {
            "ticket": t.name,
            "audience": t.audience.replace("_", " ").capitalize(),
            "price": t.price,
            "confirmed": per_ticket[t.id][RegistrationStatus.CONFIRMED],
            "pending": per_ticket[t.id][RegistrationStatus.PENDING_PAYMENT],
        }
        if show_money:
            row["value"] = value[t.id]
        ticket_rows.append(row)

    status_labels = {
        RegistrationStatus.CONFIRMED: "Confirmed",
        RegistrationStatus.PENDING_PAYMENT: "Awaiting payment",
        RegistrationStatus.CANCELLED: "Cancelled",
    }
    sections = [
        Section("Tickets", ticket_columns, ticket_rows, empty="No ticket types."),
        Section(
            "Attendance by day",
            [Column("day", "Day", Kind.DATE), Column("count", "Checked in", Kind.NUMBER)],
            [{"day": d, "count": c} for d, c in by_day],
            empty="Nobody has been checked in yet.",
        ),
        Section(
            "Attendees",
            [
                Column("name", "Name"),
                Column("organisation", "Organisation"),
                Column("ticket", "Ticket"),
                Column("code", "Ticket code"),
                Column("member", "Member"),
                Column("status", "Status"),
                Column("checked_in", "Checked in"),
                Column("email", "Email"),
                Column("phone", "Phone"),
            ],
            [
                {
                    "name": a.full_name,
                    "organisation": a.organisation,
                    "ticket": tickets[a.ticket_type_id].name
                    if a.ticket_type_id in tickets
                    else None,
                    "code": a.ticket_code,
                    "member": "Yes" if a.member_id else "",
                    "status": status_labels.get(RegistrationStatus(a.status), a.status),
                    "checked_in": local_time(first_scan[a.id]).strftime("%d %b %H:%M")
                    if a.id in first_scan
                    else "",
                    "email": a.email or r.booker_email,
                    "phone": a.phone or r.booker_phone,
                }
                for a, r in attendees
            ],
            empty="No registrations yet.",
        ),
        Section(
            "Bookings awaiting payment",
            [
                Column("reference", "Booking"),
                Column("booker", "Booked by"),
                Column("email", "Email"),
                Column("phone", "Phone"),
                Column("invoice", "Invoice"),
                Column("balance", "Balance", Kind.MONEY),
            ],
            [
                {
                    "reference": r.reference,
                    "booker": r.booker_name,
                    "email": r.booker_email,
                    "phone": r.booker_phone,
                    "invoice": inv.number if (inv := invoices.get(r.invoice_id)) else None,  # type: ignore[arg-type]
                    "balance": inv.balance if inv else r.total,
                }
                for r in sorted(unpaid, key=lambda r: r.reference)
            ],
            empty="Every booking is paid.",
        ),
    ]
    when = local_time(event.starts_at)
    return Report(
        "event",
        f"Event report: {event.title}",
        f"{when:%-d %b %Y}" + (f", {event.venue_name}" if event.venue_name else ""),
        figures,
        sections,
    )


# --- Applications ----------------------------------------------------------------------


def applications_section(db: Session, period: Period) -> tuple[list[Figure], Section]:
    in_period = and_(
        Application.decided_at >= period.starts_at, Application.decided_at < period.ends_before
    )
    submitted = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(
                Application.first_submitted_at >= period.starts_at,
                Application.first_submitted_at < period.ends_before,
            )
        )
        or 0
    )
    decided = db.execute(
        select(Application.status, Application.first_submitted_at, Application.decided_at).where(
            in_period
        )
    ).all()
    counts = Counter(status for status, _, _ in decided)
    days = [
        (d - s).days
        for status, s, d in decided
        if s and d and status in (ApplicationStatus.APPROVED, ApplicationStatus.REJECTED)
    ]
    waiting = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.status == ApplicationStatus.SUBMITTED)
        )
        or 0
    )
    figures = [
        Figure("Applications received", submitted),
        Figure("Approved", counts[ApplicationStatus.APPROVED]),
        Figure("Waiting for review now", waiting),
    ]
    section = Section(
        "Applications",
        [Column("measure", "Measure"), Column("value", "Value", Kind.NUMBER)],
        [
            {"measure": "Received (first submitted)", "value": submitted},
            {"measure": "Approved", "value": counts[ApplicationStatus.APPROVED]},
            {"measure": "Rejected", "value": counts[ApplicationStatus.REJECTED]},
            {
                "measure": "Median days from submission to decision",
                "value": round(statistics.median(days)) if days else None,
            },
            {"measure": "Waiting for review today", "value": waiting},
        ],
    )
    return figures, section


# --- Monthly pack ----------------------------------------------------------------------


def monthly_pack(db: Session, period: Period, *, show_money: bool) -> Report:
    member_figures, member_sections = membership_sections(db, period)
    app_figures, app_section = applications_section(db, period)
    event_figures, event_sections = events_sections(db, period, show_money=show_money)
    figures = [*member_figures[:5], app_figures[0], app_figures[1], *event_figures[:3]]
    sections = [*member_sections[:2], app_section, *event_sections]
    if show_money:
        finance_figures, finance = finance_sections(db, period)
        figures = finance_figures[:4] + figures
        sections += [
            s
            for s in finance
            if s.title in {"Income by type", "Payments by method", "Outstanding invoices by age"}
        ]
    return Report("monthly", "Monthly report", period.label, figures, sections)


# --- CPD -------------------------------------------------------------------------------


def cpd_report(db: Session, year: int) -> Report:
    """CPD hours of every member in good standing for one calendar year."""
    target = get_org(db).cpd_annual_target_hours
    categories = _categories(db)
    hours: dict[tuple[uuid.UUID, bool], Decimal] = defaultdict(Decimal)
    for member_id, source, total in db.execute(
        select(CpdRecord.member_id, CpdRecord.source, func.sum(CpdRecord.hours))
        .where(
            CpdRecord.status == CpdStatus.APPROVED,
            func.extract("year", CpdRecord.activity_date) == year,
        )
        .group_by(CpdRecord.member_id, CpdRecord.source)
    ):
        hours[(member_id, source == CpdSource.EVENT)] += Decimal(total)
    pending = db.scalar(
        select(func.count()).where(
            CpdRecord.status == CpdStatus.PENDING,
            func.extract("year", CpdRecord.activity_date) == year,
        )
    )
    rows: list[dict[str, Value]] = []
    met = 0
    for m, status in member_statuses(db):
        if status not in GOOD_STANDING:
            continue
        events, other = hours[(m.id, True)], hours[(m.id, False)]
        total = events + other
        if target:
            done = total >= target
            met += done
            state = "Met" if done else f"{target - total:g} to go"
        else:
            state = "No target set"
        rows.append(
            {
                "name": m.full_name,
                "iia_id": m.iia_global_id,
                "category": categories.get(m.category_id) if m.category_id else None,
                "events": events,
                "other": other,
                "total": total,
                "state": state,
            }
        )
    rows.sort(key=lambda r: (Decimal(str(r["total"])), str(r["name"])))
    all_hours = sum((Decimal(str(r["total"])) for r in rows), Decimal(0))
    figures = [
        Figure("Members in good standing", len(rows)),
        Figure("Yearly target (hours)", target or "Not set"),
        Figure("Met the target", met if target else "—"),
        Figure("Approved CPD hours", all_hours),
        Figure("Submissions waiting for review", pending or 0),
    ]
    notes = (
        []
        if target
        else ["No yearly CPD target is set yet. Set one under Settings to track who is behind."]
    )
    return Report(
        "cpd",
        "CPD compliance",
        str(year),
        figures,
        [
            Section(
                "Members in good standing",
                [
                    Column("name", "Name"),
                    Column("iia_id", "IIA Global ID"),
                    Column("category", "Category"),
                    Column("events", "IIA events (hours)", Kind.NUMBER),
                    Column("other", "Other CPD (hours)", Kind.NUMBER),
                    Column("total", "Total hours", Kind.NUMBER),
                    Column("state", "Against target"),
                ],
                rows,
                note="Fewest hours first. Only approved hours count.",
                empty="No members in good standing.",
            )
        ],
        notes,
    )
