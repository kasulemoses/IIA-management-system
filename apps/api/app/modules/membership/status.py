"""Membership standing, derived from lifecycle + the last paid day + today's date.

Nothing here is stored, so standing is never out of date: a member moves from
Active to Grace to Not in good standing to Lapsed simply because time passes.

    paid_through >= today                         -> active
    within `grace_period_days` after paid_through -> grace (still in good standing)
    later, but less than N years after            -> expired (not in good standing)
    more than N years after                       -> lapsed (must pay reactivation fee)
    never paid                                    -> never_paid
    suspended / resigned / deceased               -> as set by staff
"""

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy import ColumnElement, and_, true

from app.modules.membership.models import Lifecycle, Member


class MemberStatus(StrEnum):
    ACTIVE = "active"
    GRACE = "grace"
    EXPIRED = "expired"
    LAPSED = "lapsed"
    NEVER_PAID = "never_paid"
    SUSPENDED = "suspended"
    RESIGNED = "resigned"
    DECEASED = "deceased"


GOOD_STANDING = frozenset({MemberStatus.ACTIVE, MemberStatus.GRACE})

LABELS: dict[MemberStatus, str] = {
    MemberStatus.ACTIVE: "Active",
    MemberStatus.GRACE: "Grace period",
    MemberStatus.EXPIRED: "Not in good standing",
    MemberStatus.LAPSED: "Lapsed (reactivation due)",
    MemberStatus.NEVER_PAID: "Not yet paid",
    MemberStatus.SUSPENDED: "Suspended",
    MemberStatus.RESIGNED: "Resigned",
    MemberStatus.DECEASED: "Deceased",
}


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February
        return day.replace(year=day.year - years, day=28)


@dataclass(frozen=True)
class StandingRules:
    today: date
    grace_period_days: int
    reactivation_after_years: int

    @property
    def grace_cutoff(self) -> date:
        """Paid through on or after this date -> still within grace."""
        return self.today - timedelta(days=self.grace_period_days)

    @property
    def lapse_cutoff(self) -> date:
        """Paid through before this date -> lapsed."""
        return _years_before(self.today, self.reactivation_after_years)


def derive(lifecycle: str, paid_through: date | None, rules: StandingRules) -> MemberStatus:
    if lifecycle != Lifecycle.MEMBER:
        return MemberStatus(lifecycle)
    if paid_through is None:
        return MemberStatus.NEVER_PAID
    if paid_through >= rules.today:
        return MemberStatus.ACTIVE
    if paid_through >= rules.grace_cutoff:
        return MemberStatus.GRACE
    if paid_through >= rules.lapse_cutoff:
        return MemberStatus.EXPIRED
    return MemberStatus.LAPSED


def status_filter(status: MemberStatus, rules: StandingRules) -> ColumnElement[bool]:
    """SQL condition matching `derive` (for list filters and counts)."""
    is_member = Member.lifecycle == Lifecycle.MEMBER
    pt = Member.paid_through
    conditions: dict[MemberStatus, ColumnElement[bool]] = {
        MemberStatus.ACTIVE: and_(is_member, pt >= rules.today),
        MemberStatus.GRACE: and_(is_member, pt < rules.today, pt >= rules.grace_cutoff),
        MemberStatus.EXPIRED: and_(is_member, pt < rules.grace_cutoff, pt >= rules.lapse_cutoff),
        MemberStatus.LAPSED: and_(is_member, pt < rules.lapse_cutoff),
        MemberStatus.NEVER_PAID: and_(is_member, pt.is_(None)),
    }
    if status in conditions:
        return conditions[status]
    if status in (MemberStatus.SUSPENDED, MemberStatus.RESIGNED, MemberStatus.DECEASED):
        return Member.lifecycle == status.value
    return true()
