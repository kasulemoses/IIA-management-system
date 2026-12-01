"""/members, /organisations and member imports."""

import csv
import io
import json
import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.core import csv_import
from app.core.email import EmailSender, get_email_sender
from app.core.errors import BusinessRuleError, NotFoundError
from app.core.pagination import Page, PageParams, get_page_params, paginate
from app.core.permissions import Permission
from app.core.request_meta import RequestMeta, get_request_meta
from app.modules.approvals.presenters import present_approvals
from app.modules.billing.models import Invoice
from app.modules.billing.presenters import invoice_summaries
from app.modules.billing.schemas import ApprovalPending
from app.modules.identity.deps import DbSession, require
from app.modules.identity.principal import Principal
from app.modules.membership import import_service, member_service
from app.modules.membership.models import (
    Member,
    MemberImport,
    MembershipCategory,
    MembershipPeriod,
    Organisation,
)
from app.modules.membership.schemas import (
    BillYear,
    BillYearResult,
    CategoryRef,
    ImportCheckOut,
    ImportPreviewOut,
    LifecycleChange,
    MemberCreate,
    MemberImportOut,
    MemberOut,
    MemberSummary,
    MemberUpdate,
    OrganisationIn,
    OrganisationOut,
    OrganisationRef,
    OrganisationUpdate,
    PeriodOut,
    RecordPeriod,
    StatusCount,
)
from app.modules.membership.status import LABELS, MemberStatus, derive
from app.modules.portal import accounts
from app.modules.portal.service import pending_change
from app.modules.settings.service import get_org, membership_year_for

router = APIRouter(tags=["members"])

Meta = Annotated[RequestMeta, Depends(get_request_meta)]
Sender = Annotated[EmailSender, Depends(get_email_sender)]
Pages = Annotated[PageParams, Depends(get_page_params)]
Reader = Annotated[Principal, Depends(require(Permission.MEMBERS_READ))]
Manager = Annotated[Principal, Depends(require(Permission.MEMBERS_MANAGE))]
Biller = Annotated[
    Principal, Depends(require(Permission.MEMBERS_READ, Permission.BILLING_INVOICES_MANAGE))
]


# --- Presenters ------------------------------------------------------------------


def _categories(db: DbSession, members: Sequence[Member]) -> dict[uuid.UUID, CategoryRef]:
    ids = {m.category_id for m in members if m.category_id}
    if not ids:
        return {}
    return {
        c.id: CategoryRef(id=c.id, code=c.code, name=c.name)
        for c in db.scalars(select(MembershipCategory).where(MembershipCategory.id.in_(ids)))
    }


def _summaries(db: DbSession, members: Sequence[Member]) -> list[MemberSummary]:
    rules = member_service.standing_rules(db)
    cats = _categories(db, members)
    out = []
    for m in members:
        st = derive(m.lifecycle, m.paid_through, rules)
        out.append(
            MemberSummary(
                id=m.id,
                full_name=m.full_name,
                iia_global_id=m.iia_global_id,
                email=m.email,
                phone=m.phone,
                employer=m.employer_name,
                category=cats.get(m.category_id) if m.category_id else None,
                status=st,
                status_label=LABELS[st],
                paid_through=m.paid_through,
            )
        )
    return out


def _periods(db: DbSession, periods: Sequence[MembershipPeriod]) -> list[PeriodOut]:
    start_month = get_org(db).membership_year_start_month
    invoice_ids = {p.invoice_id for p in periods if p.invoice_id}
    numbers = (
        dict(
            db.execute(select(Invoice.id, Invoice.number).where(Invoice.id.in_(invoice_ids))).all()
        )
        if invoice_ids
        else {}
    )
    return [
        PeriodOut(
            id=p.id,
            year_start=p.year_start,
            year_end=p.year_end,
            label=membership_year_for(p.year_start, start_month).label,
            status=p.status,
            source=p.source,
            invoice_id=p.invoice_id,
            invoice_number=numbers.get(p.invoice_id) if p.invoice_id else None,
            paid_on=p.paid_on,
            notes=p.notes,
        )
        for p in periods
    ]


def _detail(db: DbSession, member: Member) -> MemberOut:
    summary = _summaries(db, [member])[0]
    org = db.get(Organisation, member.organisation_id) if member.organisation_id else None
    login = accounts.login_for(db, member)
    pending = pending_change(db, member.id)
    invoices = list(
        db.scalars(
            select(Invoice)
            .where(Invoice.member_id == member.id)
            .order_by(Invoice.created_at.desc())
        )
    )
    return MemberOut(
        **summary.model_dump(),
        first_name=member.first_name,
        last_name=member.last_name,
        title=member.title,
        other_names=member.other_names,
        alt_phone=member.alt_phone,
        gender=member.gender,
        date_of_birth=member.date_of_birth,
        nationality=member.nationality,
        national_id=member.national_id,
        address=member.address,
        district=member.district,
        organisation=OrganisationRef(id=org.id, name=org.name) if org else None,
        employer_name=member.employer_name,
        job_title=member.job_title,
        sector=member.sector,
        lifecycle=member.lifecycle,
        lifecycle_reason=member.lifecycle_reason,
        first_joined_on=member.first_joined_on,
        newsletter_opt_in=member.newsletter_opt_in,
        source=member.source,
        notes=member.notes,
        created_at=member.created_at,
        periods=_periods(db, member_service.list_periods(db, member.id)),
        invoices=invoice_summaries(invoices),
        portal_access=accounts.access_state(login),
        portal_last_login_at=login.last_login_at if login else None,
        pending_profile_change_id=pending.id if pending else None,
    )


def _org_out(org: Organisation, count: int = 0) -> OrganisationOut:
    out = OrganisationOut.model_validate(org)
    out.member_count = count
    return out


# --- Members -------------------------------------------------------------------


@router.get("/members", response_model=Page[MemberSummary])
def list_members(
    db: DbSession,
    _: Reader,
    params: Pages,
    q: str | None = None,
    status: MemberStatus | None = None,
    category_id: uuid.UUID | None = None,
    organisation_id: uuid.UUID | None = None,
) -> Page[MemberSummary]:
    filters = member_service.MemberFilters(
        q=q, status=status, category_id=category_id, organisation_id=organisation_id
    )
    rows, total = paginate(db, member_service.query_members(db, filters), params)
    return Page(
        items=_summaries(db, rows), total=total, page=params.page, page_size=params.page_size
    )


@router.get("/members/status-counts", response_model=list[StatusCount])
def member_status_counts(db: DbSession, _: Reader) -> list[StatusCount]:
    counts = member_service.status_counts(db)
    return [StatusCount(status=s, label=LABELS[s], count=counts[s]) for s in MemberStatus]


@router.get("/members/export.csv", response_class=StreamingResponse)
def export_members(
    db: DbSession,
    _: Reader,
    q: str | None = None,
    status: MemberStatus | None = None,
    category_id: uuid.UUID | None = None,
) -> StreamingResponse:
    filters = member_service.MemberFilters(q=q, status=status, category_id=category_id)
    members = list(db.scalars(member_service.query_members(db, filters)))
    summaries = {s.id: s for s in _summaries(db, members)}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "IIA Global ID",
            "Title",
            "First name",
            "Last name",
            "Email",
            "Phone",
            "Employer",
            "Job title",
            "Category",
            "Status",
            "Paid through",
            "Date joined",
            "District",
        ]
    )
    for m in members:
        s = summaries[m.id]
        writer.writerow(
            [
                m.iia_global_id or "",
                m.title or "",
                m.first_name,
                m.last_name,
                m.email or "",
                m.phone or "",
                m.employer_name or "",
                m.job_title or "",
                s.category.name if s.category else "",
                s.status_label,
                m.paid_through.isoformat() if m.paid_through else "",
                m.first_joined_on.isoformat() if m.first_joined_on else "",
                m.district or "",
            ]
        )
    return StreamingResponse(
        iter(["﻿" + buffer.getvalue()]),  # BOM so Excel opens UTF-8 correctly
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="iia-members.csv"'},
    )


@router.post("/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def create_member(body: MemberCreate, db: DbSession, principal: Manager, meta: Meta) -> MemberOut:
    member = member_service.create_member(
        db, actor=principal.user, data=body.model_dump(exclude_none=True), meta=meta
    )
    return _detail(db, member)


@router.get("/members/{member_id}", response_model=MemberOut)
def get_member(member_id: uuid.UUID, db: DbSession, _: Reader) -> MemberOut:
    return _detail(db, member_service.get_member(db, member_id))


@router.patch("/members/{member_id}", response_model=MemberOut)
def update_member(
    member_id: uuid.UUID, body: MemberUpdate, db: DbSession, principal: Manager, meta: Meta
) -> MemberOut:
    member = member_service.update_member(
        db,
        actor=principal.user,
        member_id=member_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return _detail(db, member)


@router.post("/members/{member_id}/lifecycle", response_model=MemberOut)
def change_lifecycle(
    member_id: uuid.UUID, body: LifecycleChange, db: DbSession, principal: Manager, meta: Meta
) -> MemberOut:
    member = member_service.change_lifecycle(
        db,
        actor=principal.user,
        member_id=member_id,
        lifecycle=body.lifecycle,
        reason=body.reason,
        meta=meta,
    )
    return _detail(db, member)


@router.post(
    "/members/{member_id}/bill", response_model=BillYearResult, status_code=status.HTTP_201_CREATED
)
def bill_membership_year(
    member_id: uuid.UUID,
    body: BillYear,
    db: DbSession,
    principal: Biller,
    sender: Sender,
    meta: Meta,
) -> BillYearResult:
    result = member_service.create_membership_invoice(
        db,
        actor=principal.user,
        request=member_service.MembershipInvoiceRequest(
            member_id=member_id,
            year_start=body.year_start,
            bill_organisation=body.bill_organisation,
            include_joining_fee=body.include_joining_fee,
            issue=body.issue,
        ),
        sender=sender,
        meta=meta,
    )
    return BillYearResult(
        invoice=invoice_summaries([result.invoice])[0],
        period=_periods(db, [result.period])[0],
        notes=result.notes,
    )


@router.post(
    "/members/{member_id}/periods",
    response_model=ApprovalPending,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_record_period(
    member_id: uuid.UUID, body: RecordPeriod, db: DbSession, principal: Manager, meta: Meta
) -> ApprovalPending:
    request = member_service.request_record_period(
        db,
        actor=principal,
        member_id=member_id,
        year_start=body.year_start,
        reason=body.reason,
        meta=meta,
    )
    return ApprovalPending(approval=present_approvals(db, [request])[0])


# --- Organisations ---------------------------------------------------------------


@router.get("/organisations", response_model=Page[OrganisationOut])
def list_organisations(
    db: DbSession, _: Reader, params: Pages, q: str | None = None
) -> Page[OrganisationOut]:
    rows, total = paginate(db, member_service.query_organisations(q), params)
    counts = member_service.organisation_member_counts(db, [o.id for o in rows])
    return Page(
        items=[_org_out(o, counts.get(o.id, 0)) for o in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
    )


@router.post("/organisations", response_model=OrganisationOut, status_code=status.HTTP_201_CREATED)
def create_organisation(
    body: OrganisationIn, db: DbSession, principal: Manager, meta: Meta
) -> OrganisationOut:
    org = member_service.create_organisation(
        db, actor=principal.user, data=body.model_dump(), meta=meta
    )
    return _org_out(org)


@router.get("/organisations/{organisation_id}", response_model=OrganisationOut)
def get_organisation(organisation_id: uuid.UUID, db: DbSession, _: Reader) -> OrganisationOut:
    org = member_service.get_organisation(db, organisation_id)
    return _org_out(org, member_service.organisation_member_counts(db, [org.id]).get(org.id, 0))


@router.patch("/organisations/{organisation_id}", response_model=OrganisationOut)
def update_organisation(
    organisation_id: uuid.UUID,
    body: OrganisationUpdate,
    db: DbSession,
    principal: Manager,
    meta: Meta,
) -> OrganisationOut:
    org = member_service.update_organisation(
        db,
        actor=principal.user,
        organisation_id=organisation_id,
        changes=body.model_dump(exclude_unset=True),
        meta=meta,
    )
    return _org_out(org, member_service.organisation_member_counts(db, [org.id]).get(org.id, 0))


# --- Imports -------------------------------------------------------------------


async def _read_upload(file: UploadFile) -> bytes:
    content = await file.read(csv_import.MAX_FILE_BYTES + 1)
    if not content:
        raise BusinessRuleError("The file is empty.")
    return content


def _parse_mapping(raw: str) -> dict[str, str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise BusinessRuleError("The column mapping is not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise BusinessRuleError("The column mapping must be an object.")
    return parsed


@router.post("/member-imports/preview", response_model=ImportPreviewOut)
async def preview_import(_: Manager, file: Annotated[UploadFile, File()]) -> ImportPreviewOut:
    result = import_service.preview(await _read_upload(file))
    return ImportPreviewOut(
        headers=result.headers,
        sample=result.sample,
        suggested_mapping=result.suggested_mapping,
        labels=import_service.LABELS,
        row_count=result.row_count,
    )


@router.post("/member-imports/check", response_model=ImportCheckOut)
async def check_import(
    db: DbSession,
    _: Manager,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
    default_category_id: Annotated[uuid.UUID | None, Form()] = None,
) -> ImportCheckOut:
    plan = import_service.build_plan(
        db,
        await _read_upload(file),
        _parse_mapping(mapping),
        default_category_id=default_category_id,
    )
    return ImportCheckOut(summary=plan.summary(), rows=[r.report() for r in plan.rows])


@router.post("/member-imports", response_model=MemberImportOut, status_code=status.HTTP_201_CREATED)
async def run_import(
    db: DbSession,
    principal: Manager,
    meta: Meta,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
    default_category_id: Annotated[uuid.UUID | None, Form()] = None,
) -> MemberImportOut:
    plan = import_service.build_plan(
        db,
        await _read_upload(file),
        _parse_mapping(mapping),
        default_category_id=default_category_id,
    )
    batch = import_service.commit_plan(
        db, actor=principal.user, plan=plan, filename=file.filename or "members.csv", meta=meta
    )
    return MemberImportOut.model_validate(batch)


@router.get("/member-imports", response_model=list[MemberImportOut])
def list_imports(db: DbSession, _: Manager) -> list[MemberImportOut]:
    batches = db.scalars(select(MemberImport).order_by(MemberImport.imported_at.desc()).limit(20))
    out = []
    for b in batches:
        item = MemberImportOut.model_validate(b)
        item.report = None  # the full report is fetched per import
        out.append(item)
    return out


@router.get("/member-imports/{import_id}", response_model=MemberImportOut)
def get_import(import_id: uuid.UUID, db: DbSession, _: Manager) -> MemberImportOut:
    batch = db.get(MemberImport, import_id)
    if batch is None:
        raise NotFoundError("Import not found.")
    return MemberImportOut.model_validate(batch)
