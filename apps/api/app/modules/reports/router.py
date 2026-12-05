"""Reports: shown on screen (JSON) or downloaded as Excel or PDF."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select

from app.core.errors import BusinessRuleError, PermissionDeniedError
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.applications.models import Application, ApplicationStatus
from app.modules.audit import service as audit
from app.modules.billing.models import Payment, PaymentStatus
from app.modules.events.models import Attendee, Event, EventStatus, RegistrationStatus
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.membership.models import Lifecycle, Member, MembershipPeriod, PeriodStatus
from app.modules.membership.status import GOOD_STANDING, LABELS, MemberStatus
from app.modules.reports import builders
from app.modules.reports.model import Period, Report, Value, add_months, month_period
from app.modules.reports.render import filename, to_pdf, to_xlsx
from app.modules.reports.schemas import (
    ColumnOut,
    FigureOut,
    FinanceOverview,
    MembersOverview,
    MonthAmount,
    Overview,
    ReportOut,
    SectionOut,
    StatusCountOut,
    UpcomingEvent,
)
from app.modules.settings.service import get_org, local_today

router = APIRouter(prefix="/reports", tags=["reports"])

Reader = Annotated[Principal, Depends(require(Permission.REPORTS_READ))]
Meta = Annotated[RequestMeta, Depends(get_request_meta)]
ReportKey = Literal["membership", "register", "finance", "events", "event", "monthly", "cpd"]
Format = Literal["json", "xlsx", "pdf"]

SCREEN_ROW_LIMIT = 500
MAX_DAYS = 3 * 366


def _cell(value: Value) -> str | int | None:
    if value is None or isinstance(value, str | int):
        return value
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    return value.isoformat()


def _row(row: dict[str, Value]) -> dict[str, str | int | None]:
    return {k: _cell(v) for k, v in row.items()}


def _json(report: Report) -> ReportOut:
    return ReportOut(
        key=report.key,
        title=report.title,
        period=report.period,
        figures=[
            FigureOut(label=f.label, value=_cell(f.value), kind=f.kind, note=f.note)
            for f in report.figures
        ],
        sections=[
            SectionOut(
                title=s.title,
                columns=[ColumnOut(key=c.key, label=c.label, kind=c.kind) for c in s.columns],
                rows=[_row(r) for r in s.rows[:SCREEN_ROW_LIMIT]],
                total=_row(s.total) if s.total else None,
                note=s.note,
                empty=s.empty,
                truncated=len(s.rows) > SCREEN_ROW_LIMIT,
            )
            for s in report.sections
        ],
        notes=report.notes,
    )


def _period(start: date | None, end: date | None, month: str | None) -> Period:
    if month:
        try:
            year, mon = (int(x) for x in month.split("-"))
            return month_period(year, mon)
        except ValueError as exc:
            raise BusinessRuleError("Month must look like 2026-11.") from exc
    today = local_today()
    if start is None and end is None:
        return month_period(today.year, today.month)
    start = start or (end or today).replace(day=1)
    end = end or today
    if end < start:
        raise BusinessRuleError("The end date is before the start date.")
    if (end - start).days > MAX_DAYS:
        raise BusinessRuleError("Choose a period of three years or less.")
    return Period(start, end)


@router.get("/overview", response_model=Overview)
def overview(db: DbSession, principal: Reader) -> Overview:
    """Figures for the staff dashboard."""
    today = local_today()
    this_month = month_period(today.year, today.month)
    statuses = builders.member_statuses(db)
    counts = dict.fromkeys(MemberStatus, 0)
    for _, s in statuses:
        counts[s] += 1
    joined = sum(
        1
        for m, _ in statuses
        if m.first_joined_on and this_month.start <= m.first_joined_on <= this_month.end
    )
    renewals = (
        db.scalar(
            select(func.count())
            .select_from(MembershipPeriod)
            .where(
                MembershipPeriod.status == PeriodStatus.PAID,
                MembershipPeriod.paid_on >= this_month.start,
                MembershipPeriod.paid_on <= this_month.end,
            )
        )
        or 0
    )
    due = (
        db.scalar(
            select(func.count())
            .select_from(Member)
            .where(
                Member.lifecycle == Lifecycle.MEMBER,
                Member.paid_through >= today,
                Member.paid_through <= today + timedelta(days=30),
            )
        )
        or 0
    )
    members = MembersOverview(
        on_register=sum(1 for m, _ in statuses if m.lifecycle == Lifecycle.MEMBER),
        good_standing=sum(counts[s] for s in GOOD_STANDING),
        not_good_standing=sum(counts[s] for s in builders.NOT_GOOD),
        joined_this_month=joined,
        renewals_this_month=renewals,
        due_next_30_days=due,
        by_status=[
            StatusCountOut(status=s, label=LABELS[s], count=counts[s])
            for s in MemberStatus
            if counts[s]
        ],
    )

    finance = None
    if principal.has(Permission.REPORTS_FINANCE):
        months = [
            month_period(d.year, d.month)
            for d in (add_months(this_month.start, -i) for i in range(5, -1, -1))
        ]
        income = builders.monthly_income(db, months)
        outstanding = builders.outstanding_invoices(db)
        pending = (
            db.scalar(
                select(func.count())
                .select_from(Payment)
                .where(Payment.status == PaymentStatus.PENDING)
            )
            or 0
        )
        finance = FinanceOverview(
            received_this_month=str(income[-1]),
            received_last_month=str(income[-2]),
            owed=str(sum((i.balance for i in outstanding), Decimal(0))),
            overdue=str(
                sum(
                    (i.balance for i in outstanding if i.due_date and i.due_date < today),
                    Decimal(0),
                )
            ),
            pending_confirmation=pending,
            income_by_month=[
                MonthAmount(month=f"{m.start:%Y-%m}", label=f"{m.start:%b}", amount=str(a))
                for m, a in zip(months, income, strict=True)
            ],
        )

    upcoming_rows = db.scalars(
        select(Event)
        .where(
            Event.status.in_([EventStatus.PUBLISHED, EventStatus.CLOSED]),
            Event.ends_at >= this_month.starts_at,
            Event.starts_at < Period(today, today + timedelta(days=90)).ends_before,
        )
        .order_by(Event.starts_at)
        .limit(5)
    ).all()
    ids = [e.id for e in upcoming_rows]
    attendee_counts = {
        (event_id, status): count
        for event_id, status, count in db.execute(
            select(Attendee.event_id, Attendee.status, func.count())
            .where(Attendee.event_id.in_(ids))
            .group_by(Attendee.event_id, Attendee.status)
        ).all()
    }
    upcoming = [
        UpcomingEvent(
            id=str(e.id),
            title=e.title,
            starts_at=e.starts_at,
            confirmed=attendee_counts.get((e.id, RegistrationStatus.CONFIRMED), 0),
            pending=attendee_counts.get((e.id, RegistrationStatus.PENDING_PAYMENT), 0),
            capacity=e.capacity,
        )
        for e in upcoming_rows
        if e.ends_at.date() >= today - timedelta(days=1)
    ]
    waiting = (
        db.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.status == ApplicationStatus.SUBMITTED)
        )
        or 0
    )
    return Overview(
        members=members, finance=finance, upcoming_events=upcoming, applications_waiting=waiting
    )


@router.get("/{key}", response_model=ReportOut)
def get_report(
    key: ReportKey,
    db: DbSession,
    principal: Reader,
    meta: Meta,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    month: str | None = None,
    event_id: uuid.UUID | None = None,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    format: Format = "json",
) -> ReportOut | Response:
    show_money = principal.has(Permission.REPORTS_FINANCE)
    if key == "finance" and not show_money:
        raise PermissionDeniedError("Finance reports need the finance reports permission.")
    if key in {"register", "cpd"} and not principal.has(Permission.MEMBERS_READ):
        raise PermissionDeniedError("This report needs access to member records.")

    if key == "register":
        report = builders.member_register(db)
    elif key == "cpd":
        report = builders.cpd_report(db, year or local_today().year)
    elif key == "event":
        if event_id is None:
            raise BusinessRuleError("Choose an event.")
        report = builders.event_pack(db, event_id, show_money=show_money)
    else:
        period = _period(start, end, month)
        if key == "membership":
            report = builders.membership_report(db, period)
        elif key == "finance":
            report = builders.finance_report(db, period)
        elif key == "events":
            report = builders.events_report(db, period, show_money=show_money)
        else:
            report = builders.monthly_pack(db, period, show_money=show_money)

    if format == "json":
        return _json(report)

    org = get_org(db)
    content = to_xlsx(report, org) if format == "xlsx" else to_pdf(report, org)
    audit.record(
        db,
        action="reports.downloaded",
        summary=f"Downloaded {report.title} ({report.period}) as {format.upper()}",
        actor=principal.user,
        meta=meta,
        entity_type="report",
        entity_id=key,
    )
    media = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if format == "xlsx"
        else "application/pdf"
    )
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{filename(report, format)}"',
            "Cache-Control": "no-store",
        },
    )
