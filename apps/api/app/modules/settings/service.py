"""Organisation settings, document numbering and the membership year."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.clock import local_time, utcnow
from app.core.request_meta import RequestMeta
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.settings.models import DocumentSequence, OrganisationSettings


def get_org(db: Session) -> OrganisationSettings:
    org = db.get(OrganisationSettings, 1)
    if org is None:  # seeded by migration 0003; recreate defaults if someone deleted it
        org = OrganisationSettings(
            id=1, legal_name="Institute of Internal Auditors Uganda", short_name="IIA Uganda"
        )
        db.add(org)
        db.flush()
    return org


def update_org(
    db: Session, *, actor: User, changes: dict[str, Any], meta: RequestMeta
) -> OrganisationSettings:
    org = get_org(db)
    before = {k: getattr(org, k) for k in changes}
    for key, value in changes.items():
        setattr(org, key, value)
    diff = audit.diff(before, changes)
    if diff:
        audit.record(
            db,
            action="settings.updated",
            summary="Updated organisation settings: " + ", ".join(sorted(diff)),
            actor=actor,
            meta=meta,
            entity_type="settings",
            entity_id="organisation",
            changes=diff,
        )
    return org


def local_today() -> date:
    return local_time(utcnow()).date()


def next_number(db: Session, *, key: str, prefix: str, on: date | None = None) -> str:
    """Allocate the next number, e.g. INV-2026-000042.

    Numbering restarts each calendar year. The sequence row is locked until the
    transaction ends, so concurrent requests queue rather than duplicate.
    """
    year = (on or local_today()).year
    db.execute(
        insert(DocumentSequence)
        .values(key=key, year=year, next_value=1)
        .on_conflict_do_nothing(index_elements=["key", "year"])
    )
    seq = db.scalar(
        select(DocumentSequence)
        .where(DocumentSequence.key == key, DocumentSequence.year == year)
        .with_for_update()
    )
    assert seq is not None  # noqa: S101 - inserted above
    value = seq.next_value
    seq.next_value = value + 1
    return f"{prefix}-{year}-{value:06d}"


@dataclass(frozen=True)
class MembershipYear:
    start: date
    end: date

    @property
    def label(self) -> str:
        if self.start.year == self.end.year:
            return str(self.start.year)
        return f"{self.start.year}/{str(self.end.year)[-2:]}"


def membership_year_for(on: date, start_month: int) -> MembershipYear:
    """The membership year containing `on` (e.g. June 2026 - May 2027 → '2026/27')."""
    start_year = on.year if on.month >= start_month else on.year - 1
    start = date(start_year, start_month, 1)
    end = date(start_year + 1, start_month, 1) - timedelta(days=1)
    return MembershipYear(start=start, end=end)
