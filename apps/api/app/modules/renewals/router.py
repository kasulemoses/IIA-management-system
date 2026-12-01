"""/renewals: bill a membership year in bulk and send renewal reminders (staff)."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.email import EmailSender, get_email_sender
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.identity.deps import AppSettings, DbSession, require
from app.modules.identity.principal import Principal
from app.modules.renewals import service
from app.modules.renewals.schemas import (
    BulkIn,
    BulkPreview,
    BulkResultOut,
    DueReminderOut,
    RemindersSent,
    RenewalOverview,
    YearRef,
)
from app.modules.settings.service import MembershipYear, get_org, local_today

router = APIRouter(prefix="/renewals", tags=["renewals"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Reader = Annotated[Principal, Depends(require(Permission.MEMBERS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.MEMBERS_MANAGE))]
Biller = Annotated[
    Principal, Depends(require(Permission.MEMBERS_MANAGE, Permission.BILLING_INVOICES_MANAGE))
]


def _ref(year: MembershipYear) -> YearRef:
    return YearRef(label=year.label, start=year.start, end=year.end)


def _due_out(items: list[service.DueReminder]) -> list[DueReminderOut]:
    return [
        DueReminderOut(
            member_id=r.member.id,
            member_name=r.member.full_name,
            email=r.member.email,
            paid_through=r.member.paid_through,
            when=service.describe(r),
        )
        for r in items
    ]


@router.get("/overview", response_model=RenewalOverview)
def overview(
    db: DbSession, _: Reader, year_start: Annotated[date | None, Query()] = None
) -> RenewalOverview:
    current = service.year_containing(db, local_today())
    year = service.year_containing(db, year_start) if year_start else current
    counts = service.year_overview(db, year)
    return RenewalOverview(
        year=_ref(year),
        next_year=_ref(service.year_containing(db, current.end + timedelta(days=1))),
        reminder_days=get_org(db).renewal_reminder_days or [],
        reminders_due_today=len(service.due_reminders(db)),
        **counts,
    )


@router.post("/preview", response_model=BulkPreview)
def preview(body: BulkIn, db: DbSession, _: Biller) -> BulkPreview:
    year = service.year_containing(db, body.year_start)
    plan = service.plan_bulk(db, year=year, statuses=set(body.statuses))
    return BulkPreview(
        year=_ref(year),
        to_bill=len(plan.to_bill),
        by_status=plan.by_status,
        already_billed=plan.already_billed,
        no_category=plan.no_category,
        other_status=plan.other_status,
        sample=[m.full_name for m in plan.to_bill[:10]],
    )


@router.post("/bill", response_model=BulkResultOut)
def bill(
    body: BulkIn, db: DbSession, principal: Biller, sender: Sender, meta: Meta
) -> BulkResultOut:
    result = service.bill_bulk(
        db,
        year=service.year_containing(db, body.year_start),
        statuses=set(body.statuses),
        limit=body.limit,
        actor=principal.user,
        sender=sender,
        meta=meta,
    )
    return BulkResultOut.model_validate(result, from_attributes=True)


@router.get("/reminders", response_model=list[DueReminderOut])
def reminders_due(db: DbSession, _: Reader) -> list[DueReminderOut]:
    return _due_out(service.due_reminders(db))


@router.post("/reminders/send", response_model=RemindersSent)
def send_reminders(
    db: DbSession, principal: Manager, settings: AppSettings, sender: Sender, meta: Meta
) -> RemindersSent:
    sent = service.send_reminders(
        db, settings=settings, sender=sender, meta=meta, actor=principal.user
    )
    return RemindersSent(sent=len(sent), reminders=_due_out(sent))
