"""Import members from a CSV (exports from IIA Global, the ERP, old spreadsheets).

Two steps, both from the same file and column mapping:

1. **Check** (dry run): every row is parsed and labelled create / update /
   unchanged / error, with warnings. Nothing is saved.
2. **Import**: the same plan is applied in one transaction. Rows with errors are
   skipped and listed in the saved report.

Existing members are matched by IIA Global ID, then by email, so importing an
updated file updates people instead of duplicating them. Non-empty cells
overwrite; empty cells never erase existing data.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import csv_import
from app.core.errors import BusinessRuleError
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.membership.member_service import (
    add_paid_period,
    compose_full_name,
    recompute_paid_through,
)
from app.modules.membership.models import (
    Lifecycle,
    Member,
    MemberImport,
    MembershipCategory,
    Organisation,
    PeriodSource,
)
from app.modules.settings.service import MembershipYear, get_org, membership_year_for

# Order matters for column guessing: more specific fields claim columns first.
FIELDS = (
    "national_id",
    "iia_global_id",
    "email",
    "first_name",
    "last_name",
    "job_title",
    "title",
    "full_name",
    "phone",
    "gender",
    "date_of_birth",
    "nationality",
    "district",
    "address",
    "employer",
    "sector",
    "category",
    "paid_through",
    "joined_on",
    "lifecycle",
    "notes",
)

LABELS = {
    "national_id": "National ID / passport",
    "iia_global_id": "IIA Global member ID",
    "email": "Email",
    "first_name": "First name",
    "last_name": "Last name / surname",
    "job_title": "Job title",
    "title": "Title (Mr, Dr…)",
    "full_name": "Full name (if no separate first/last)",
    "phone": "Phone",
    "gender": "Gender",
    "date_of_birth": "Date of birth",
    "nationality": "Nationality",
    "district": "District / city",
    "address": "Address",
    "employer": "Employer",
    "sector": "Sector",
    "category": "Membership category",
    "paid_through": "Paid until / expiry (date or year like 2025/26)",
    "joined_on": "Date joined",
    "lifecycle": "Status (resigned / deceased / suspended)",
    "notes": "Notes",
}

HINTS: dict[str, tuple[str, ...]] = {
    "national_id": ("national id", "nin", "passport", "id number"),
    "iia_global_id": (
        "iia global",
        "global id",
        "iia id",
        "member id",
        "membership no",
        "membership number",
        "member no",
        "member number",
        "customer id",
    ),
    "email": ("email", "e-mail", "mail"),
    "first_name": ("first name", "firstname", "given name", "forename"),
    "last_name": ("last name", "lastname", "surname", "family name"),
    "job_title": ("job title", "position", "designation", "job", "occupation"),
    "title": ("title", "salutation", "prefix"),
    "full_name": ("full name", "member name", "name of member", "names", "name"),
    "phone": ("phone", "mobile", "tel", "msisdn", "contact"),
    "gender": ("gender", "sex"),
    "date_of_birth": ("date of birth", "birth", "dob"),
    "nationality": ("nationality", "country"),
    "district": ("district", "city", "town"),
    "address": ("address", "location"),
    "employer": ("employer", "organisation", "organization", "company", "institution", "workplace"),
    "sector": ("sector", "industry"),
    "category": ("category", "membership type", "member type", "grade", "class", "type"),
    "paid_through": (
        "paid until",
        "paid through",
        "expiry",
        "expires",
        "valid until",
        "renewal",
        "last paid",
        "subscription",
    ),
    "joined_on": ("date joined", "joined", "join date", "admission", "member since", "registered"),
    "lifecycle": ("status",),
    "notes": ("notes", "remarks", "comment"),
}

_YEAR_LABEL = re.compile(r"^\s*(\d{4})\s*[/\-]\s*(\d{2}|\d{4})\s*$")
_PLAIN_YEAR = re.compile(r"^\s*(\d{4})\s*$")

_LIFECYCLE_WORDS = {
    "resigned": Lifecycle.RESIGNED,
    "resign": Lifecycle.RESIGNED,
    "withdrawn": Lifecycle.RESIGNED,
    "deceased": Lifecycle.DECEASED,
    "dead": Lifecycle.DECEASED,
    "late": Lifecycle.DECEASED,
    "suspended": Lifecycle.SUSPENDED,
}


def preview(content: bytes) -> csv_import.Preview:
    return csv_import.preview(content, FIELDS, HINTS)


@dataclass
class PlannedRow:
    row: int
    action: str  # create | update | unchanged | error
    name: str
    member_id: uuid.UUID | None = None
    values: dict[str, Any] = field(default_factory=dict)
    paid_year: MembershipYear | None = None
    lifecycle: Lifecycle | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)

    def report(self) -> dict[str, Any]:
        return {
            "row": self.row,
            "action": self.action,
            "name": self.name,
            "member_id": str(self.member_id) if self.member_id else None,
            "changed": self.changed,
            "paid_year": self.paid_year.label if self.paid_year else None,
            "errors": self.errors,
            "warnings": self.warnings,
        }


@dataclass
class ImportPlan:
    rows: list[PlannedRow]
    columns: dict[str, str | None]

    def count(self, action: str) -> int:
        return sum(1 for r in self.rows if r.action == action)

    def summary(self) -> dict[str, int]:
        return {
            "rows": len(self.rows),
            "create": self.count("create"),
            "update": self.count("update"),
            "unchanged": self.count("unchanged"),
            "error": self.count("error"),
            "warnings": sum(1 for r in self.rows if r.warnings),
        }


def _split_name(full: str) -> tuple[str | None, str, str | None]:
    """'Dr Jane Mary Nakato' -> ('Dr', 'Jane', 'Mary Nakato'): title, first name, the rest as surname.

    Ugandan names are often written surname-first; when a file has separate
    first/last columns, map those instead for accurate results.
    """
    titles = {"mr", "mrs", "ms", "miss", "dr", "prof", "eng", "rev", "hon", "cpa", "sir"}
    parts = full.replace(",", " ").split()
    title = None
    if parts and parts[0].lower().rstrip(".") in titles:
        title = parts.pop(0)
    if len(parts) == 1:
        return title, parts[0], None
    return title, parts[0], " ".join(parts[1:])


def _parse_paid_year(raw: str, start_month: int, warnings: list[str]) -> MembershipYear | None:
    if m := _YEAR_LABEL.match(raw):
        first = int(m.group(1))
        return membership_year_for(date(first, start_month, 1), start_month)
    if m := _PLAIN_YEAR.match(raw):
        first = int(m.group(1))
        year = membership_year_for(date(first, start_month, 1), start_month)
        warnings.append(f"Read {raw!r} as membership year {year.label}.")
        return year
    parsed = csv_import.parse_date(raw)
    if parsed is None:
        return None
    year = membership_year_for(parsed, start_month)
    if parsed != year.end:
        warnings.append(
            f"Paid-until date {parsed:%d %b %Y} is not a membership year end; "
            f"recorded as paid for {year.label}."
        )
    return year


def _normalise_gender(raw: str) -> str:
    low = raw.strip().lower()
    return {"m": "Male", "male": "Male", "f": "Female", "female": "Female"}.get(low, raw.strip())


Cell = Any  # callable: field name -> stripped cell text ("" when unmapped)


@dataclass
class _Context:
    start_month: int
    categories: dict[str, MembershipCategory]
    organisations: dict[str, Organisation]
    default_category_id: uuid.UUID | None
    seen_emails: dict[str, int] = field(default_factory=dict)
    seen_ids: dict[str, int] = field(default_factory=dict)


def _read_name(cell: Cell, values: dict[str, Any], errors: list[str]) -> None:
    if cell("first_name") and cell("last_name"):
        values["first_name"], values["last_name"] = cell("first_name"), cell("last_name")
        if cell("title"):
            values["title"] = cell("title")
    elif cell("full_name"):
        title, first, rest = _split_name(cell("full_name"))
        if rest is None:
            errors.append("Only one name given; a first and last name are needed.")
            return
        values["first_name"], values["last_name"] = first, rest
        if title or cell("title"):
            values["title"] = cell("title") or title
    else:
        errors.append("No name.")


def _read_identifiers(
    cell: Cell,
    number: int,
    ctx: _Context,
    values: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    if global_id := cell("iia_global_id"):
        values["iia_global_id"] = global_id
        if (first_row := ctx.seen_ids.setdefault(global_id.lower(), number)) != number:
            errors.append(f"IIA Global ID {global_id} also appears on row {first_row}.")
    if email := cell("email"):
        try:
            normalised = validate_email(email, check_deliverability=False).normalized
        except EmailNotValidError:
            warnings.append(f"Email {email!r} is not valid and was left out.")
            return
        values["email"] = normalised
        if (first_row := ctx.seen_emails.setdefault(normalised.lower(), number)) != number:
            errors.append(f"Email {normalised} also appears on row {first_row}.")


def _read_details(cell: Cell, ctx: _Context, values: dict[str, Any], warnings: list[str]) -> None:
    for f in (
        "phone",
        "nationality",
        "national_id",
        "district",
        "address",
        "sector",
        "job_title",
        "notes",
    ):
        if cell(f):
            values[f] = cell(f)
    if cell("gender"):
        values["gender"] = _normalise_gender(cell("gender"))
    for f, target in (("date_of_birth", "date_of_birth"), ("joined_on", "first_joined_on")):
        if cell(f):
            if parsed := csv_import.parse_date(cell(f)):
                values[target] = parsed
            else:
                warnings.append(f"Could not read {LABELS[f].lower()} {cell(f)!r}.")
    if employer := cell("employer"):
        values["employer_name"] = employer
        if org := ctx.organisations.get(employer.lower()):
            values["organisation_id"] = org.id


def _read_category(cell: Cell, ctx: _Context, values: dict[str, Any], errors: list[str]) -> None:
    if raw := cell("category"):
        if category := ctx.categories.get(raw.lower()):
            values["category_id"] = category.id
        else:
            errors.append(f"Unknown membership category {raw!r}.")
    elif ctx.default_category_id:
        values["category_id"] = ctx.default_category_id


def _read_lifecycle(cell: Cell) -> Lifecycle | None:
    word = cell("lifecycle").lower()
    if not word:
        return None
    return next((lc for key, lc in _LIFECYCLE_WORDS.items() if key in word), None)


def _find_existing(db: Session, values: dict[str, Any], errors: list[str]) -> Member | None:
    existing = None
    if global_id := values.get("iia_global_id"):
        existing = db.scalar(select(Member).where(Member.iia_global_id == global_id))
    if email := values.get("email"):
        by_email = db.scalar(select(Member).where(Member.email == email))
        if existing and by_email and by_email.id != existing.id:
            errors.append(
                f"IIA Global ID matches {existing.full_name} but the email belongs to {by_email.full_name}."
            )
        existing = existing or by_email
    return existing


def _plan_row(db: Session, number: int, cell: Cell, ctx: _Context) -> PlannedRow:
    values: dict[str, Any] = {}
    errors: list[str] = []
    warnings: list[str] = []
    _read_name(cell, values, errors)
    _read_identifiers(cell, number, ctx, values, errors, warnings)
    _read_details(cell, ctx, values, warnings)
    _read_category(cell, ctx, values, errors)
    paid_year = None
    if cell("paid_through"):
        paid_year = _parse_paid_year(cell("paid_through"), ctx.start_month, warnings)
        if paid_year is None:
            errors.append(f"Could not read paid-until value {cell('paid_through')!r}.")
    lifecycle = _read_lifecycle(cell)
    existing = _find_existing(db, values, errors)

    plan = PlannedRow(
        row=number,
        action="error" if errors else "create",
        name=" ".join(filter(None, [values.get("first_name"), values.get("last_name")]))
        or "(no name)",
        member_id=existing.id if existing else None,
        values=values,
        paid_year=paid_year,
        lifecycle=lifecycle,
        errors=errors,
        warnings=warnings,
    )
    if errors:
        return plan
    if existing:
        plan.changed = [k for k, v in values.items() if getattr(existing, k) != v]
        if lifecycle and lifecycle != existing.lifecycle:
            plan.changed.append("lifecycle")
        if paid_year and (existing.paid_through is None or existing.paid_through < paid_year.end):
            plan.changed.append("paid_year")
        plan.action = "update" if plan.changed else "unchanged"
    elif "category_id" not in values:
        plan.warnings.append("No membership category; set one before billing.")
    return plan


def build_plan(
    db: Session,
    content: bytes,
    mapping: dict[str, Any],
    *,
    default_category_id: uuid.UUID | None = None,
) -> ImportPlan:
    headers, rows = csv_import.read_csv(content)
    columns = csv_import.validate_mapping(headers, mapping, FIELDS, (), LABELS)
    if not columns["full_name"] and not (columns["first_name"] and columns["last_name"]):
        raise BusinessRuleError(
            "Choose a Full name column, or both First name and Last name columns."
        )
    categories = list(db.scalars(select(MembershipCategory)))
    ctx = _Context(
        start_month=get_org(db).membership_year_start_month,
        categories={c.code.lower(): c for c in categories}
        | {c.name.lower(): c for c in categories},
        organisations={o.name.lower(): o for o in db.scalars(select(Organisation))},
        default_category_id=default_category_id,
    )
    planned = []
    for number, row in enumerate(rows, start=2):  # row 1 is the header

        def cell(f: str, _row: dict[str, str] = row) -> str:
            column = columns[f]
            return (_row.get(column) or "").strip() if column else ""

        planned.append(_plan_row(db, number, cell, ctx))
    return ImportPlan(rows=planned, columns=columns)


def commit_plan(
    db: Session, *, actor: User, plan: ImportPlan, filename: str, meta: RequestMeta
) -> MemberImport:
    for row in plan.rows:
        if row.action in ("error", "unchanged"):
            continue
        if row.action == "create":
            member = Member(**row.values, source="import", created_by_id=actor.id)
            member.full_name = compose_full_name(member)
            db.add(member)
            db.flush()
            row.member_id = member.id
        else:
            found = db.get(Member, row.member_id)
            assert found is not None  # noqa: S101 - matched while planning
            member = found
            for key, value in row.values.items():
                setattr(member, key, value)
            member.full_name = compose_full_name(member)
        if row.lifecycle and row.lifecycle != member.lifecycle:
            member.lifecycle = row.lifecycle
            member.lifecycle_reason = "Imported"
        if row.paid_year:
            add_paid_period(
                db,
                member=member,
                year=row.paid_year,
                source=PeriodSource.IMPORT,
                actor=actor,
                notes=f"Imported from {filename}",
            )
        else:
            recompute_paid_through(db, member)

    summary = plan.summary()
    batch = MemberImport(
        filename=filename[:255],
        column_mapping=plan.columns,
        row_count=summary["rows"],
        created_count=summary["create"],
        updated_count=summary["update"],
        skipped_count=summary["error"],
        report=[r.report() for r in plan.rows],
        imported_by_id=actor.id,
    )
    db.add(batch)
    db.flush()
    audit.record(
        db,
        action="membership.members_imported",
        summary=(
            f"Imported {filename}: {summary['create']} new, {summary['update']} updated, "
            f"{summary['error']} skipped with errors"
        ),
        actor=actor,
        meta=meta,
        entity_type="member_import",
        entity_id=batch.id,
    )
    return batch


def member_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Member)) or 0
