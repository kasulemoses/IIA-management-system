"""Members, organisations, membership periods and membership invoices."""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.email import EmailSender
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.request_meta import RequestMeta
from app.modules.approvals import service as approvals
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit import service as audit
from app.modules.billing import hooks, invoice_service
from app.modules.billing.models import CatalogItem, Invoice, InvoiceStatus
from app.modules.identity.models import User
from app.modules.identity.principal import Principal
from app.modules.membership.models import (
    Lifecycle,
    Member,
    MembershipCategory,
    MembershipPeriod,
    Organisation,
    PeriodSource,
    PeriodStatus,
)
from app.modules.membership.status import MemberStatus, StandingRules, derive, status_filter
from app.modules.settings.service import MembershipYear, get_org, local_today, membership_year_for

RECORD_PERIOD = "membership.record_period"

# Fields staff may edit directly (all changes are audited).
EDITABLE_FIELDS = (
    "iia_global_id",
    "title",
    "first_name",
    "last_name",
    "other_names",
    "email",
    "phone",
    "alt_phone",
    "gender",
    "date_of_birth",
    "nationality",
    "national_id",
    "address",
    "district",
    "organisation_id",
    "employer_name",
    "job_title",
    "sector",
    "category_id",
    "first_joined_on",
    "newsletter_opt_in",
    "notes",
)


def standing_rules(db: Session, today: date | None = None) -> StandingRules:
    org = get_org(db)
    return StandingRules(
        today=today or local_today(),
        grace_period_days=org.grace_period_days,
        reactivation_after_years=org.reactivation_after_years,
    )


def member_status(db: Session, member: Member) -> MemberStatus:
    return derive(member.lifecycle, member.paid_through, standing_rules(db))


def compose_full_name(member: Member) -> str:
    parts = [member.title, member.first_name, member.other_names, member.last_name]
    return " ".join(p.strip() for p in parts if p and p.strip())


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


# --- Organisations -------------------------------------------------------------


def get_organisation(db: Session, organisation_id: uuid.UUID) -> Organisation:
    org = db.get(Organisation, organisation_id)
    if org is None:
        raise NotFoundError("Organisation not found.")
    return org


def find_or_create_organisation(db: Session, name: str) -> Organisation:
    clean = " ".join(name.split())
    org = db.scalar(select(Organisation).where(Organisation.name == clean))
    if org is None:
        org = Organisation(name=clean)
        db.add(org)
        db.flush()
    return org


def create_organisation(
    db: Session, *, actor: User, data: dict[str, Any], meta: RequestMeta
) -> Organisation:
    name = " ".join(str(data["name"]).split())
    if db.scalar(select(Organisation.id).where(Organisation.name == name)):
        raise ConflictError(f"An organisation called {name} already exists.")
    org = Organisation(**{k: _clean(v) for k, v in data.items()} | {"name": name})
    db.add(org)
    db.flush()
    audit.record(
        db,
        action="membership.organisation_created",
        summary=f"Added organisation {org.name}",
        actor=actor,
        meta=meta,
        entity_type="organisation",
        entity_id=org.id,
    )
    return org


def update_organisation(
    db: Session,
    *,
    actor: User,
    organisation_id: uuid.UUID,
    changes: dict[str, Any],
    meta: RequestMeta,
) -> Organisation:
    org = get_organisation(db, organisation_id)
    changes = {k: _clean(v) for k, v in changes.items()}
    if "name" in changes:
        if not changes["name"]:
            raise BusinessRuleError("The organisation needs a name.")
        changes["name"] = " ".join(changes["name"].split())
        clash = db.scalar(
            select(Organisation.id).where(
                Organisation.name == changes["name"], Organisation.id != org.id
            )
        )
        if clash:
            raise ConflictError(f"An organisation called {changes['name']} already exists.")
    before = {k: getattr(org, k) for k in changes}
    for key, value in changes.items():
        setattr(org, key, value)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="membership.organisation_updated",
            summary=f"Updated organisation {org.name}",
            actor=actor,
            meta=meta,
            entity_type="organisation",
            entity_id=org.id,
            changes=diff,
        )
    return org


def query_organisations(q: str | None) -> Select[Organisation]:
    stmt = select(Organisation).order_by(Organisation.name)
    if q:
        stmt = stmt.where(Organisation.name.ilike(f"%{q.strip()}%"))
    return stmt


def organisation_member_counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    rows = db.execute(
        select(Member.organisation_id, func.count())
        .where(Member.organisation_id.in_(ids))
        .group_by(Member.organisation_id)
    )
    return {org_id: count for org_id, count in rows if org_id}


# --- Members -------------------------------------------------------------------


def get_member(db: Session, member_id: uuid.UUID, *, lock: bool = False) -> Member:
    stmt = select(Member).where(Member.id == member_id)
    if lock:
        stmt = stmt.with_for_update()
    member = db.scalar(stmt)
    if member is None:
        raise NotFoundError("Member not found.")
    return member


def _check_unique(db: Session, member: Member) -> None:
    if member.email:
        clash = db.scalar(
            select(Member).where(Member.email == member.email, Member.id != member.id)
        )
        if clash:
            raise ConflictError(
                f"{member.email} already belongs to {clash.full_name}.",
                details={"member_id": str(clash.id)},
            )
    if member.iia_global_id:
        clash = db.scalar(
            select(Member).where(
                Member.iia_global_id == member.iia_global_id, Member.id != member.id
            )
        )
        if clash:
            raise ConflictError(
                f"IIA Global ID {member.iia_global_id} already belongs to {clash.full_name}.",
                details={"member_id": str(clash.id)},
            )


def _sync_login(db: Session, member: Member) -> None:
    """A member's portal login uses the member record's email and name."""
    user = db.get(User, member.user_id) if member.user_id else None
    if user is None:
        return
    if not member.email:
        raise BusinessRuleError(
            "This member signs in to the portal with their email, so it can't be removed."
        )
    if user.email.lower() != member.email.lower():
        if db.scalar(select(User.id).where(User.email == member.email, User.id != user.id)):
            raise ConflictError(f"{member.email} is already used by another login.")
        user.email = member.email
    user.full_name = member.full_name


def _check_references(db: Session, member: Member) -> None:
    if member.category_id and db.get(MembershipCategory, member.category_id) is None:
        raise BusinessRuleError("That membership category does not exist.")
    if member.organisation_id and db.get(Organisation, member.organisation_id) is None:
        raise BusinessRuleError("That organisation does not exist.")


def create_member(
    db: Session,
    *,
    actor: User | None,
    data: dict[str, Any],
    meta: RequestMeta,
    source: str = "manual",
) -> Member:
    values = {k: _clean(v) for k, v in data.items() if k in EDITABLE_FIELDS}
    if not values.get("first_name") or not values.get("last_name"):
        raise BusinessRuleError("First and last name are required.")
    member = Member(**values, source=source, created_by_id=actor.id if actor else None)
    member.full_name = compose_full_name(member)
    _check_references(db, member)
    _check_unique(db, member)
    db.add(member)
    db.flush()
    audit.record(
        db,
        action="membership.member_created",
        summary=f"Added member {member.full_name}",
        actor=actor,
        actor_label=None if actor else "system",
        meta=meta,
        entity_type="member",
        entity_id=member.id,
    )
    return member


def update_member(
    db: Session, *, actor: User, member_id: uuid.UUID, changes: dict[str, Any], meta: RequestMeta
) -> Member:
    member = get_member(db, member_id, lock=True)
    changes = {k: _clean(v) for k, v in changes.items() if k in EDITABLE_FIELDS}
    for required in ("first_name", "last_name"):
        if required in changes and not changes[required]:
            raise BusinessRuleError("First and last name are required.")
    before = {k: getattr(member, k) for k in changes}
    for key, value in changes.items():
        setattr(member, key, value)
    member.full_name = compose_full_name(member)
    _check_references(db, member)
    _check_unique(db, member)
    _sync_login(db, member)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="membership.member_updated",
            summary=f"Updated {member.full_name}: " + ", ".join(sorted(diff)),
            actor=actor,
            meta=meta,
            entity_type="member",
            entity_id=member.id,
            changes={
                k: {
                    "from": str(v["from"]) if v["from"] is not None else None,
                    "to": str(v["to"]) if v["to"] is not None else None,
                }
                for k, v in diff.items()
            },
        )
    return member


def change_lifecycle(
    db: Session,
    *,
    actor: User,
    member_id: uuid.UUID,
    lifecycle: Lifecycle,
    reason: str,
    meta: RequestMeta,
) -> Member:
    member = get_member(db, member_id, lock=True)
    if member.lifecycle == lifecycle:
        raise BusinessRuleError(f"{member.full_name} is already {lifecycle.value}.")
    previous = member.lifecycle
    member.lifecycle = lifecycle
    member.lifecycle_reason = reason
    member.lifecycle_changed_at = utcnow()
    audit.record(
        db,
        action="membership.lifecycle_changed",
        summary=f"{member.full_name}: {previous} -> {lifecycle.value}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
        changes={"from": previous, "to": lifecycle.value, "reason": reason},
    )
    return member


@dataclass(frozen=True)
class MemberFilters:
    q: str | None = None
    status: MemberStatus | None = None
    category_id: uuid.UUID | None = None
    organisation_id: uuid.UUID | None = None


def query_members(db: Session, filters: MemberFilters) -> Select[Member]:
    stmt = select(Member)
    if filters.q:
        q = filters.q.strip()
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Member.full_name.ilike(like),
                Member.email.ilike(like),
                Member.iia_global_id.ilike(like),
                Member.phone.ilike(like),
                Member.employer_name.ilike(like),
                func.similarity(Member.full_name, q) > 0.3,
            )
        )
        stmt = stmt.order_by(func.similarity(Member.full_name, q).desc(), Member.full_name)
    else:
        stmt = stmt.order_by(Member.last_name, Member.first_name)
    if filters.status:
        stmt = stmt.where(status_filter(filters.status, standing_rules(db)))
    if filters.category_id:
        stmt = stmt.where(Member.category_id == filters.category_id)
    if filters.organisation_id:
        stmt = stmt.where(Member.organisation_id == filters.organisation_id)
    return stmt


def status_counts(db: Session) -> dict[MemberStatus, int]:
    rules = standing_rules(db)
    return {
        status: db.scalar(
            select(func.count()).select_from(Member).where(status_filter(status, rules))
        )
        or 0
        for status in MemberStatus
    }


# --- Periods ---------------------------------------------------------------------


def list_periods(db: Session, member_id: uuid.UUID) -> list[MembershipPeriod]:
    return list(
        db.scalars(
            select(MembershipPeriod)
            .where(MembershipPeriod.member_id == member_id)
            .order_by(MembershipPeriod.year_start.desc(), MembershipPeriod.created_at.desc())
        )
    )


def recompute_paid_through(db: Session, member: Member) -> None:
    db.flush()
    member.paid_through = db.scalar(
        select(func.max(MembershipPeriod.year_end)).where(
            MembershipPeriod.member_id == member.id, MembershipPeriod.status == PeriodStatus.PAID
        )
    )
    if member.paid_through and member.first_joined_on is None:
        member.first_joined_on = db.scalar(
            select(func.min(MembershipPeriod.year_start)).where(
                MembershipPeriod.member_id == member.id,
                MembershipPeriod.status == PeriodStatus.PAID,
            )
        )


def _year(db: Session, on: date) -> MembershipYear:
    return membership_year_for(on, get_org(db).membership_year_start_month)


def _existing_period(
    db: Session, member_id: uuid.UUID, year_start: date
) -> MembershipPeriod | None:
    return db.scalar(
        select(MembershipPeriod).where(
            MembershipPeriod.member_id == member_id,
            MembershipPeriod.year_start == year_start,
            MembershipPeriod.status != PeriodStatus.CANCELLED,
        )
    )


def add_paid_period(
    db: Session,
    *,
    member: Member,
    year: MembershipYear,
    source: PeriodSource,
    actor: User | None,
    paid_on: date | None = None,
    notes: str | None = None,
) -> MembershipPeriod | None:
    """Record a year as paid (import / approved manual entry). Returns None if already paid."""
    existing = _existing_period(db, member.id, year.start)
    if existing and existing.status == PeriodStatus.PAID:
        return None
    if existing:  # pending invoice for that year: keep the invoice, mark the year paid
        existing.status = PeriodStatus.PAID
        existing.paid_on = paid_on
        period = existing
    else:
        period = MembershipPeriod(
            member_id=member.id,
            category_id=member.category_id,
            year_start=year.start,
            year_end=year.end,
            status=PeriodStatus.PAID,
            source=source,
            paid_on=paid_on,
            notes=notes,
            created_by_id=actor.id if actor else None,
        )
        db.add(period)
    recompute_paid_through(db, member)
    return period


# --- Membership invoices ----------------------------------------------------------


@dataclass(frozen=True)
class MembershipInvoiceRequest:
    member_id: uuid.UUID
    year_start: date | None = None
    bill_organisation: bool = False
    include_joining_fee: bool | None = None  # None = automatic (first-time members)
    issue: bool = True


@dataclass
class MembershipInvoiceResult:
    invoice: Invoice
    period: MembershipPeriod
    notes: list[str] = field(default_factory=list)


def _next_year(db: Session, year: MembershipYear) -> MembershipYear:
    return _year(db, year.end + timedelta(days=1))


def _item(
    db: Session, item_id: uuid.UUID | None, label: str, category: MembershipCategory
) -> CatalogItem:
    item = db.get(CatalogItem, item_id) if item_id else None
    if item is None or not item.is_active:
        raise BusinessRuleError(
            f"The {category.name} category has no active {label}. Set it in Fees & categories."
        )
    return item


def create_membership_invoice(
    db: Session,
    *,
    actor: User,
    request: MembershipInvoiceRequest,
    sender: EmailSender,
    meta: RequestMeta,
) -> MembershipInvoiceResult:
    member = get_member(db, request.member_id, lock=True)
    if member.lifecycle != Lifecycle.MEMBER:
        raise BusinessRuleError(
            f"{member.full_name} is {member.lifecycle}. Reinstate them before billing a membership year."
        )
    if member.category_id is None:
        raise BusinessRuleError(f"Choose a membership category for {member.full_name} first.")
    category = db.get(MembershipCategory, member.category_id)
    assert category is not None  # noqa: S101 - FK

    if request.year_start:
        year = _year(db, request.year_start)
    else:
        year = _year(db, local_today())
        if member.paid_through and member.paid_through >= year.end:
            year = _next_year(db, year)
    if _existing_period(db, member.id, year.start):
        raise ConflictError(
            f"{member.full_name} already has an invoice or payment for {year.label}."
        )

    status = member_status(db, member)
    notes: list[str] = []
    lines = [
        invoice_service.LineInput(
            catalog_item_id=_item(db, category.annual_fee_item_id, "annual fee", category).id,
            description=f"{category.name} membership subscription {year.label}",
            quantity=Decimal(1),
            unit_price=None,
        )
    ]
    include_joining = (
        request.include_joining_fee
        if request.include_joining_fee is not None
        else status == MemberStatus.NEVER_PAID and member.source != "import"
    )
    if include_joining:
        joining = _item(db, category.joining_fee_item_id, "joining fee", category)
        lines.insert(0, invoice_service.LineInput(joining.id, None, Decimal(1), None))
        notes.append("Joining fee added (first membership).")
    if status == MemberStatus.LAPSED:
        reactivation = _item(db, category.reactivation_fee_item_id, "reactivation fee", category)
        lines.append(invoice_service.LineInput(reactivation.id, None, Decimal(1), None))
        notes.append(
            "Reactivation fee added: membership lapsed for more than "
            f"{get_org(db).reactivation_after_years} years."
        )

    if request.bill_organisation:
        if member.organisation_id is None:
            raise BusinessRuleError(f"{member.full_name} is not linked to an organisation.")
        org = get_organisation(db, member.organisation_id)
        customer = invoice_service.InvoiceInput(
            customer_name=org.name,
            customer_email=org.email,
            customer_phone=org.phone,
            customer_address=org.address,
            customer_tin=org.tin,
            customer_reference=f"For {member.full_name}"
            + (f" ({member.iia_global_id})" if member.iia_global_id else ""),
            notes=None,
            lines=lines,
        )
    else:
        customer = invoice_service.InvoiceInput(
            customer_name=member.full_name,
            customer_email=member.email,
            customer_phone=member.phone,
            customer_address=member.address,
            customer_tin=None,
            customer_reference=member.iia_global_id,
            notes=None,
            lines=lines,
        )

    period = MembershipPeriod(
        member_id=member.id,
        category_id=category.id,
        year_start=year.start,
        year_end=year.end,
        status=PeriodStatus.PENDING,
        source=PeriodSource.INVOICE,
        created_by_id=actor.id,
    )
    db.add(period)
    db.flush()
    invoice = invoice_service.create_draft(
        db, actor=actor, data=customer, meta=meta, source="membership", source_ref=str(period.id)
    )
    invoice.member_id = member.id
    invoice.organisation_id = member.organisation_id if request.bill_organisation else None
    period.invoice_id = invoice.id
    if request.issue:
        invoice_service.issue(db, actor=actor, invoice_id=invoice.id, sender=sender, meta=meta)
    audit.record(
        db,
        action="membership.year_billed",
        summary=f"Billed {member.full_name} for membership {year.label}",
        actor=actor,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
        changes={"invoice_id": str(invoice.id), "year": year.label, "notes": notes},
    )
    return MembershipInvoiceResult(invoice=invoice, period=period, notes=notes)


@hooks.on_invoice_status_change
def _sync_periods_with_invoice(db: Session, invoice: Invoice, _sender: object = None) -> None:
    """Invoice paid -> year paid; payment reversed -> back to pending; void -> cancelled."""
    periods = list(
        db.scalars(select(MembershipPeriod).where(MembershipPeriod.invoice_id == invoice.id))
    )
    for period in periods:
        if invoice.status == InvoiceStatus.PAID:
            period.status = PeriodStatus.PAID
            period.paid_on = local_today()
        elif invoice.status == InvoiceStatus.VOID:
            period.status = PeriodStatus.CANCELLED
        elif period.status == PeriodStatus.PAID:
            period.status = PeriodStatus.PENDING
            period.paid_on = None
        member = db.get(Member, period.member_id)
        if member is not None:
            recompute_paid_through(db, member)


# --- Recording a past paid year (maker-checker) -----------------------------------


def request_record_period(
    db: Session,
    *,
    actor: Principal,
    member_id: uuid.UUID,
    year_start: date,
    reason: str,
    meta: RequestMeta,
) -> ApprovalRequest:
    """For years paid outside this system (e.g. recorded in the ERP). Needs a second person."""
    member = get_member(db, member_id)
    year = _year(db, year_start)
    if _existing_period(db, member.id, year.start):
        raise ConflictError(f"{member.full_name} already has a record for {year.label}.")
    return approvals.create_request(
        db,
        action=RECORD_PERIOD,
        summary=f"Record membership {year.label} as paid for {member.full_name}",
        payload={
            "member_id": str(member.id),
            "year_start": year.start.isoformat(),
            "reason": reason,
        },
        requested_by=actor.user,
        meta=meta,
        entity_type="member",
        entity_id=str(member.id),
        note=reason,
    )


def _execute_record_period(
    db: Session, request: ApprovalRequest, decider: Principal, meta: RequestMeta
) -> dict[str, Any]:
    member = get_member(db, uuid.UUID(request.payload["member_id"]), lock=True)
    year = _year(db, date.fromisoformat(request.payload["year_start"]))
    if _existing_period(db, member.id, year.start):
        raise ConflictError(f"{member.full_name} already has a record for {year.label}.")
    requester = db.get(User, request.requested_by_id)
    period = add_paid_period(
        db,
        member=member,
        year=year,
        source=PeriodSource.MANUAL,
        actor=requester,
        notes=request.payload.get("reason"),
    )
    assert period is not None  # noqa: S101
    audit.record(
        db,
        action="membership.period_recorded",
        summary=f"Recorded membership {year.label} as paid for {member.full_name}",
        actor=decider.user,
        meta=meta,
        entity_type="member",
        entity_id=member.id,
        changes={"approval_request_id": str(request.id), "reason": request.payload.get("reason")},
    )
    return {"period_id": str(period.id)}


approvals.register_handler(RECORD_PERIOD, _execute_record_period)
